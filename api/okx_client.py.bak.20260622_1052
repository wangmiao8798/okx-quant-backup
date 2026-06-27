"""OKX V5 API 客户端封装

基于 okx SDK 的 REST API 函数封装
支持行情查询、账户管理、下单交易等操作
"""

from typing import Dict, List, Any, Optional, Callable

from utils.logger import get_logger
from utils.helpers import safe_float
import threading
import time

class OKXClient:
    # --- Cache for shared account data (multi-strategy optimization) ---
    _balance_cache = 0.0
    _balance_cache_time = 0.0
    CACHE_TTL = 3  # seconds

    def get_cached_equity(self) -> float:
        now = time.time()
        if now - self._balance_cache_time < self.CACHE_TTL:
            return self._balance_cache
        try:
            eq = self.get_total_equity()
            self._balance_cache = eq
            self._balance_cache_time = now
            return eq
        except:
            return self._balance_cache

    def get_cached_balance(self, ccy="USDT") -> float:
        now = time.time()
        if now - self._balance_cache_time < self.CACHE_TTL:
            return self._balance_cache
        try:
            bal = self.get_balance(ccy)
            self._balance_cache = bal
            self._balance_cache_time = now
            return bal
        except:
            return self._balance_cache

    """OKX API 客户端封装"""

    def __init__(self, credentials: dict, flag: str = '0'):
        self.log = get_logger("api.okx")
        self.flag = flag

        from okx.Account import AccountAPI
        from okx.Trade import TradeAPI
        from okx.MarketData import MarketAPI
        from okx.PublicData import PublicAPI
        self._account = AccountAPI(
            credentials["api_key"], credentials["api_secret"],
            credentials["passphrase"], flag=flag
        )
        self._trade = TradeAPI(
            credentials["api_key"], credentials["api_secret"],
            credentials["passphrase"], flag=flag
        )
        self._market = MarketAPI(credentials["api_key"], credentials["api_secret"], credentials["passphrase"], flag=flag)
        self._public = PublicAPI(credentials["api_key"], credentials["api_secret"], credentials["passphrase"], flag=flag)

        self._lock = threading.Lock()
        # Rate limiter
        self._call_times = []
        self._retries = 3
        self._retry_delay = 1

    # ---------- 行情查询 ----------

    def get_ticker(self, symbol: str) -> Dict[str, Any]:
        resp = self._call(self._market.get_ticker, instId=symbol)
        d = (resp.get("data") or [{}])[0]
        return {
            "symbol": symbol,
            "last": safe_float(d.get("last")),
            "bid": safe_float(d.get("bid")),
            "ask": safe_float(d.get("ask")),
            "high24h": safe_float(d.get("high24h")),
            "low24h": safe_float(d.get("low24h")),
            "vol24h": safe_float(d.get("vol24h")),
        }

    def get_candles(self, symbol: str, bar: str = "5m", limit: int = 200) -> List[Dict]:
        resp = self._call(
            self._market.get_candlesticks,
            instId=symbol, bar=bar, limit=str(limit)
        )
        candles = []
        for item in resp.get("data", []):
            candles.append({
                "ts": int(item[0]), "open": safe_float(item[1]),
                "high": safe_float(item[2]), "low": safe_float(item[3]),
                "close": safe_float(item[4]), "vol": safe_float(item[5]),
            })
        return candles

    def get_spot_info(self, symbol: str) -> Dict:
        resp = self._call(self._public.get_instruments, instType="SPOT", instId=symbol)
        d = (resp.get("data") or [{}])[0]
        return {
            "minSz": safe_float(d.get("minSz", 0.00001)),
            "lotSz": safe_float(d.get("lotSz", 0.00001)),
            "tickSz": safe_float(d.get("tickSz", 0.01)),
        }

    def get_futures_info(self, symbol: str) -> Dict:
        resp = self._call(self._public.get_instruments, instType="SWAP", instId=symbol)
        d = (resp.get("data") or [{}])[0]
        return {
            "minSz": safe_float(d.get("minSz", 0.001)),
            "lotSz": safe_float(d.get("lotSz", 0.001)),
            "tickSz": safe_float(d.get("tickSz", 0.1)),
            "ctVal": safe_float(d.get("ctVal", 0.1)),
        }

    # ---------- 交易 ----------

    def get_balance(self, ccy: str = "USDT") -> float:
        resp = self._call(self._account.get_account_balance)
        for item in resp.get("data", []):
            for detail in item.get("details", []):
                if detail.get("ccy") == ccy:
                    return safe_float(detail.get("availBal", 0))
        return 0.0

    def get_total_equity(self) -> float:
        """获取账户总权益（含现货+合约浮盈浮亏）"""
        try:
            resp = self._call(self._account.get_account_balance)
            for item in resp.get("data", []):
                eq = item.get("totalEq", "0")
                if eq:
                    return float(eq)
            return 0.0
        except Exception as e:
            self.log.warning(f"获取总权益失败: {e}")
            return 0.0

    def get_positions(self, symbol: str = "") -> List[Dict]:
        params = {"instId": symbol} if symbol else {}
        resp = self._call(self._account.get_positions, **params)
        return resp.get("data", [])

    def get_position_risk(self, symbol: str) -> Dict[str, float]:
        positions = self.get_positions(symbol)
        risk = {"long_sz": 0.0, "short_sz": 0.0,
                "long_liq": 0.0, "short_liq": 0.0,
                "margin": 0.0, "notional": 0.0, "upl": 0.0}
        for pos in positions:
            side = pos.get("posSide", "")
            sz = safe_float(pos.get("pos", 0))
            risk["notional"] += safe_float(pos.get("notionalUsd", 0))
            risk["margin"] += safe_float(pos.get("margin", 0))
            risk["upl"] += safe_float(pos.get("upl", 0))
            if side == "long":
                risk["long_sz"] = sz
                risk["long_liq"] = safe_float(pos.get("liqPx", 0))
            elif side == "short":
                risk["short_sz"] = sz
                risk["short_liq"] = safe_float(pos.get("liqPx", 0))
        return risk

    # ---------- 交易 ----------

    def place_order(self, symbol: str, side: str, sz: str,
                    ord_type: str = "market", px: str = None,
                    margin_mode: str = "cross",
                    pos_side: str = "", reduce_only: bool = False,
                    tgt_ccy: str = "") -> Dict:
        params = {
            "instId": symbol, "tdMode": margin_mode,
            "side": side, "ordType": ord_type, "sz": str(sz),
        }
        if ord_type == "limit" and px is not None and str(px) != "":
            params["px"] = str(px)
        if pos_side and str(pos_side) != "":
            params["posSide"] = pos_side
        if reduce_only:
            params["reduceOnly"] = "true"
        if tgt_ccy and str(tgt_ccy) != "":
            params["tgtCcy"] = tgt_ccy

        self.log.info("下单 %s %s sz=%s type=%s%s" % (symbol, side, sz, ord_type, (" px="+str(px)) if px else ""))
        resp = self._call(self._trade.place_order, **params)
        data = resp.get("data") or [{}]
        result = data[0] if data else {}
        if result.get("ordId"):
            self.log.info("成交 ordId=" + result["ordId"])
        else:
            self.log.warning("下单可能失败: code=%s msg=%s" % (resp.get("code"), resp.get("msg")))
        return result
    def close_all(self, symbol: str, margin_mode: str = "cross"):
        self.log.info(f"全平 {symbol}")
        self._call(self._trade.close_positions, instId=symbol, mgnMode=margin_mode)

    def set_leverage(self, symbol: str, lever: int, mgn_mode: str = "cross"):
        self.log.info(f"设置杠杆 {symbol} {lever}x")
        self._call(self._account.set_leverage,
                    instId=symbol, lever=str(lever), mgnMode=mgn_mode)

    # ---------- 内部 ----------

    def get_funding_rate(self, symbol: str) -> float:
        resp = self._call(self._public.get_funding_rate, instId=symbol)
        data = resp.get("data", [])
        if data: return float(data[0].get("fundingRate", 0))
        return 0.0

    def get_next_funding_time(self, symbol: str) -> int:
        resp = self._call(self._public.get_funding_rate, instId=symbol)
        data = resp.get("data", [])
        if data: return int(data[0].get("fundingTime", 0))
        return 0

    def _call(self, func: Callable, *args, **kwargs) -> dict:
        last_err = None
        kwargs = {k: v for k, v in kwargs.items() if v is not None and v != ""}
        for attempt in range(1, self._retries + 1):
            try:
                with self._lock:
                    resp = func(*args, **kwargs)
                code = resp.get("code", "-1")
                if code != "0":
                    self.log.warning("API?? [%s]: %s" % (code, resp.get("msg","")))
                return resp
            except Exception as e:
                last_err = e
                self.log.warning("API retry #%d: %s" % (attempt, e))
                if attempt < self._retries:
                    time.sleep(self._retry_delay * attempt)
        raise last_err or RuntimeError("API call failed")

    def get_order_list(self, instId: str = "", state: str = "live") -> list:
        try:
            result = self._call(self._trade.get_order_list, instId=instId, state=state)
            return result.get("data", [])
        except Exception as e:
            return []
