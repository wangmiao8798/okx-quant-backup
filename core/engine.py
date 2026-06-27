"""
主引擎：协调 MOCA、策略、风控、API 各模块
"""

import os
import sys
import time
import json
import threading
import signal
from typing import Dict, Optional

import yaml

from utils.logger import init_logger, get_logger
from utils.notifier import Notifier
from utils.ai_trader import AITraderClient
from utils.ws_client import WSClientManager
from utils.database import Database
from utils.recorder import PnLRecorder
from core.moca_engine import MOCAEngine, MarketState
from risk.risk_manager import RiskManager
from strategies.spot_grid import SpotGridStrategy
from utils.helpers import safe_float
from strategies.futures_hedge import FuturesHedgeStrategy


class MainEngine:
    """量化交易主引擎"""

    def __init__(self, config_path: str = "config/config.yaml",
                 api_keys: Optional[Dict[str, str]] = None,
                 extra_configs: Optional[list] = None):
        self._running = False
        self._paused = False
        self._config_path = config_path
        self._api_keys = api_keys
        self._tf_cache = {}
        self._db_run_id = None
        self._hb_tick = 0
        self._config_mtime = 0.0
        self._extra_configs = extra_configs or []
        self._extra_configs = extra_configs or []

        # 加载配置
        self.config = self._load_config(config_path)
        self.log = None

    def _load_config(self, path: str) -> dict:
        """加载YAML配置文件"""
        if not os.path.exists(path):
            print(f"[错误] 配置文件不存在: {path}")
            sys.exit(1)
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)

    def start(self):
        """启动引擎"""
        self._running = True

        # 1. 初始化日志
        init_logger(self.config)
        self.log = get_logger("engine")
        self.log.info("=" * 50)
        self.log.info("OKX 量化交易系统 启动中...")
        self.log.info("=" * 50)

        # 2. 初始化 MOCA
        self.log.info("[MOCA] 初始化自适应引擎...")
        self.moca = MOCAEngine(self.config)

        # 3. 初始化盈亏记录
        self.log.info("[Recorder] 初始化记录系统...")
        self.recorder = PnLRecorder(self.config)

        # 4. 初始化 API 客户端（如果提供了密钥）
        self.client = None
        if self._api_keys:
            try:
                from api.okx_client import OKXClient
                flag = self.config.get("exchange", {}).get("okx", {}).get("flag", "1")
                self.client = OKXClient(self._api_keys, flag=flag)
                self.log.info(f"[API] 客户端初始化完成 (flag={flag})")
            except Exception as e:
                self.log.warning(f"[API] 客户端初始化失败: {e}")
                self.log.warning("[API] 将在模拟模式下运行")


        # AI-Trader 客户端（策略信号同步）
        self.ai_trader = None
        try:
            self.ai_trader = AITraderClient()
            if self.ai_trader.ready:
                self.log.info('[AI-Trader] 客户端已就绪')
                val = self.ai_trader.get_portfolio_value()
                self.log.info(f'[AI-Trader] 组合价值: {val:.2f} USD')
            else:
                self.log.info('[AI-Trader] 未配置，跳过')
        except Exception as e:
            self.log.warning(f'[AI-Trader] 初始化失败: {e}')
            self.ai_trader = None
        # 5. 初始化风控
        self.log.info("[Risk] 初始化风控...")
        self.risk = RiskManager(self.config, client=self.client)

        # 6. 初始化通知
        self.notifier = Notifier(self.config)

        # 7. 初始化数据库
        self.db = Database("data/trading.db")
        self._snapshot_tick = 0
        if self._api_keys:
            self.notifier.send(f"🤖 系统启动 | 模式: 实盘")
        # 记录初始净值
        if self.client:
            try:
                eq = self.client.get_total_equity()
                self.risk.total_loss.set_initial_equity(eq)
                self.log.info(f"[风控] 初始权益: {eq:.2f} USD")
            except:
                pass

        # 写PID文件（供状态检查）
        try:
            with open("data/run.pid", "w") as pf:
                pf.write(str(os.getpid()))
        except:
            pass
        # WS行情 - subscribe all symbols
        ws_symbols = set()
        if self.config.get("global", {}).get("enable_futures", True):
            sym = self.config.get("futures", {}).get("symbol", "")
            if sym: ws_symbols.add(sym)
        for _cfg in self._extra_configs:
            try:
                with open(_cfg) as _f:
                    _sc = yaml.safe_load(_f)
                _sym = _sc.get("futures", {}).get("symbol", "")
                if _sym: ws_symbols.add(_sym)
            except: pass
        self.ws_manager = WSClientManager()
        for sym in sorted(ws_symbols):
            self.ws_manager.subscribe(sym)
            self.log.info(f"[WS] Subscribe: {sym}")
        try:
            sym = self.config.get("futures", {}).get("symbol", "")
            self._db_run_id = self.db.start_run("futures_hedge", sym, os.getpid())
            self.log.info(f"[DB] 运行记录创建 id={self._db_run_id}")
        except Exception as e:
            self.log.warning(f"[DB] 创建运行记录失败: {e}")

        # 8. 初始化策略
        self._init_strategies()

        # 9. 启动主循环
        self.log.info("[Engine] 主循环启动")
        self._main_loop()

    def _init_strategies(self):
        self.strategies = {}
        if self.config.get("global",{}).get("enable_spot",True):
            try:
                spot = SpotGridStrategy(self.config,self.client)
                spot._notifier=self.notifier;spot._db=self.db;spot.restore_state();spot.start()
                self.strategies["spot"]=spot
                self.log.info("[strategy] spot loaded")
            except Exception as e: self.log.error(f"[strategy] spot fail: {e}")
        if self.config.get("global",{}).get("enable_futures",True):
            sym=self.config.get("futures",{}).get("symbol","")
            if sym:
                try:
                    fut=FuturesHedgeStrategy(self.config,self.client)
                    fut._symbol=sym;fut._notifier=self.notifier;fut._db=self.db;fut.start()
                    self.strategies["futures"]=fut
                    self.log.info(f"[strategy] hedge {sym} loaded")
                except Exception as e: self.log.error(f"[strategy] hedge fail: {e}")
        for _cfg in self._extra_configs:
            try:
                with open(_cfg) as _f: _sc=yaml.safe_load(_f)
                _sym=_sc.get("futures",{}).get("symbol","")
                if not _sym: continue
                _nm=_sym.split("-")[0].lower()
                _fut=FuturesHedgeStrategy(_sc,self.client)
                _fut._symbol=_sym;_fut._notifier=self.notifier;_fut._db=self.db;_fut.start()
                self.strategies["futures_"+_nm]=_fut
                self.log.info(f"[strategy] multi {_sym} loaded")
            except Exception as e: self.log.error(f"[Multi] {_cfg}: {e}")
    def start_strategy(self,name):
        if name in self.strategies:
            try: self.strategies[name].start();self.log.info(f"[strategy] {name} started")
            except Exception as e: self.log.error(f"[strategy] {name} fail: {e}")
        else: self.log.warning(f"[strategy] {name} unknown")
    def stop_strategy(self,name):
        if name in self.strategies:
            try: self.strategies[name].stop();self.log.info(f"[strategy] {name} stopped")
            except Exception as e: self.log.error(f"[strategy] {name} fail: {e}")
        else: self.log.warning(f"[strategy] {name} unknown")
    def _get_current_price(self) -> float:
        sym = self.config.get("futures", {}).get("symbol", "BTC-USDT-SWAP")
        try:
            if hasattr(self, "ws_manager") and self.ws_manager:
                return self.ws_manager.get_price(sym)
        except: pass
        try:
            if self.client:
                t = self.client.get_ticker(sym)
                if t: return t.get("last", 0.0)
        except: pass
        return 0.0

    def stop(self):
        self.log.info("[Engine] stopping engine...")
        self._running = False
        for _nm, _s in list(getattr(self,"strategies",{}).items()):
            try: _s.stop()
            except: pass
        try:
            if self._db_run_id: self.db.stop_run(self._db_run_id)
        except: pass
        try: self.ws_manager.stop_all()
        except: pass
        self.log.info("[Engine] engine stopped")

    def get_status(self) -> dict:
        return {"running": getattr(self,"_running",False), "strategy_count": len(getattr(self,"strategies",{}))}

    def _main_loop(self):
        interval=self.config.get("global",{}).get("tick_interval",3)
        while self._running:
            cs=time.time()
            if os.path.exists("data/strategies_cmd.json"):
                try:
                    _cmds=json.load(open("data/strategies_cmd.json"))
                    if isinstance(_cmds,list):
                        for _c in _cmds:
                            if _c.get("action")=="start":self.start_strategy(_c.get("name",""))
                            elif _c.get("action")=="stop":self.stop_strategy(_c.get("name",""))
                    os.remove("data/strategies_cmd.json")
                except Exception as _e: self.log.warning(f"[CMD] {_e}")
            if not self._paused:
                try: price=self._get_current_price()
                except: price=0
                if price>0:
                    for _nm,_s in list(self.strategies.items()):
                        if getattr(_s,"is_running",True):
                            try: _s.on_tick({"symbol":"","last":price,"bid":price,"ask":price})
                            except Exception as e: self.log.error(f"[strategy] {_nm} err: {e}")
            time.sleep(max(0.1,interval-(time.time()-cs)))
        self.log.info("[Engine] main loop ended")

    def _get_current_price(self) -> float:
        try:
            sym = self.config.get("futures", {}).get("symbol", "BTC-USDT-SWAP")
            if hasattr(self, "ws_manager") and self.ws_manager:
                return self.ws_manager.get_price(sym)
        except:
            pass
        try:
            if self.client:
                ticker = self.client.get_ticker(sym)
                return ticker.get("last", 0.0)
        except:
            pass
        return 0.0
