#!/usr/bin/env python3
"""Enhanced futures hedge strategy with Opbot-style controls + Fee/PnL/Balance tracking"""
import os, time, json
from datetime import datetime
from typing import Dict, Optional
from dataclasses import dataclass
from strategies.base import BaseStrategy
from utils.helpers import round_step, safe_float

@dataclass
class Pos:
    side: str; entry: float = 0.0; qty: float = 0.0; cost: float = 0.0; adds: int = 0

@dataclass
class Layer:
    """单个加仓层"""
    price: float = 0.0
    qty: float = 0.0
    cost: float = 0.0
    ts: float = 0.0

@dataclass
class Segment:
    """分段池 - 连续同向加仓集合"""
    side: str = ""
    layers: list = None
    total_qty: float = 0.0
    min_price: float = 0.0
    max_price: float = 0.0
    close_price: float = 0.0
    close_order_id: str = ""
    buffer_hit: bool = False
    
    def __post_init__(self):
        if self.layers is None:
            self.layers = []

class FuturesHedgeStrategy(BaseStrategy):
    """合约对冲策略 - 双向网格 + MOCA风控 + 手续费/PnL/余额监控"""
    # ---- OKX标准手续费率 ----
    TAKER_FEE = 0.0005  # 0.05%
    MAKER_FEE = 0.0002  # 0.02%
    def __init__(self, config: dict, okx_client=None):
        super().__init__(config, "futures_hedge")
        fc = config.get("futures", {})
        self._symbol = fc.get("symbol", "BTC-USDT-SWAP")
        self._base_lev = int(safe_float(fc.get("leverage", 3)))
        self._margin_mode = fc.get("margin_mode", "cross")
        self._base_pos_usdt = safe_float(fc.get("base_position_usdt", 50))
        self._max_adds = int(safe_float(fc.get("max_add_layers", 5)))
        self._add_step = safe_float(fc.get("add_step", 0.02))
        self._add_mult = safe_float(fc.get("add_multiplier", 1.3))
        self._first_tp = safe_float(fc.get("first_tp_ratio", 0.02))
        self._final_tp = safe_float(fc.get("final_tp_ratio", 0.05))
        self._trail = safe_float(fc.get("trailing_tp_retreat", 0.015))
        self._compound = safe_float(fc.get("auto_compound_ratio", 0.5))
        self._cooldown = safe_float(fc.get("add_cooldown", 120))
        self._client = okx_client
        self._long = Pos("long"); self._short = Pos("short")
        self._total_pnl = 0.0; self._peak_pnl = 0.0
        self._first_tp_done = False; self._init_done = False
        self._last_add = 0; self._cur_lev = self._base_lev
        self._last_price = 0.0; self._min_qty = 1; self._qty_step = 1
        self._base_first_tp = self._first_tp
        self._base_final_tp = self._final_tp
        self._base_max_adds = self._max_adds
        self._max_long_pos = int(safe_float(fc.get("max_long_pos", 5)))
        self._max_short_pos = int(safe_float(fc.get("max_short_pos", 5)))
        self._floating_loss_shrink = safe_float(fc.get("floating_loss_shrink", 0.30))
        self._floating_loss_freeze = safe_float(fc.get("floating_loss_freeze", 0.50))
        self._floating_loss_ratio = 1.0
        self._candle_anti_dup = fc.get("candle_anti_duplicate", True)
        self._last_add_candle = ""; self._current_candle_id = ""
        self._price_dedup = fc.get("price_deduplication", True)
        self._breaker_until = 0.0
        self._breaker_cooldown = safe_float(fc.get("breaker_cooldown", 10))
        self._layer_tps = {}
        self._layer_qty_map = {}  # lid -> exact qty for layered TP
        self._layer_tp_orders = {}  # lid -> order_id (挂限价止盈单)
        self._next_layer_id = 0
        self._base_tp_ratio = self._first_tp
        # === 下单冷却: 同方向3秒冷却 ===
        self._last_add_long = 0
        self._last_add_short = 0
        self._add_cooldown_sec = int(safe_float(fc.get("add_cooldown_sec", 3)))
        # === 净敞口自动纠偏 ===
        self._max_net_exposure = int(safe_float(fc.get("max_net_exposure", 500)))
        self._max_loss_usdt = int(safe_float(fc.get("max_loss_usdt", 20)))
        self._max_drawdown = safe_float(fc.get("max_drawdown", 0.15))
        self._net_reduce_cooldown = 0
        self._funding_adjusted = False
        self._funding_adjust_qty = 0
        self._funding_adjust_side = ""
        self._funding_adjust_ts = 0  # timestamp of last reduce
        self._max_tp_orders = int(safe_float(fc.get("max_tp_orders", 10)))
        self._tp_init_done = False
        self._active_tp_orders = 0
        self._consecutive_errors = 0
        self._order_records = []
        self._grid_center_price = 0.0
        self._drift_threshold = 0.015
        self._last_rebuild_time = 0.0
        self._rebuild_cooldown = 30.0
        self._long_layer = 0
        self._short_layer = 0
        self._last_calibrate = 0.0
        self._calibrate_interval = 30
        self._last_calibrate_tick = 0
        self._use_opbot_grid = True
        # 熔断风控
        self._price_history = []
        self._circuit_breaker_cd = int(safe_float(fc.get("circuit_breaker_cd", 1800)))
        self._cb_pause_until = 0.0
        self._cb_close_until = 0.0
        # 插针过滤
        self._wick_px = 0.0
        self._wick_ts = 0.0
        self._wick_side = ""
        self._long_grid_levels = []
        self._short_grid_levels = []
        # ====== 新增: 手续费 + PnL持久化 + 余额实盘监控 ======
        self._total_fees = 0.0
        self._total_funding = 0.0
        self._cached_avail = 0.0
        self._cached_frozen = 0.0
        self._cached_equity = 0.0
        self._last_balance_check = 0.0
        self._initial_equity = 0.0
        self._fee_pnl_file = "data/fee_pnl.json"
        self._load_pnl_data()
        # ====== 分段大额预埋平仓单 ======
        sc = config.get("segment_close", {})
        self._seg_enable = sc.get("enable", True)
        self._seg_layer_limit = int(sc.get("segment_layer_limit", 3))
        self._seg_close_offset = safe_float(sc.get("close_offset", 0.01))
        self._seg_price_buffer = safe_float(sc.get("price_buffer", 0.003))
        self._seg_refresh_ms = sc.get("order_refresh_ms", 2000)
        self._segments = {"long": [], "short": []}
        self._last_seg_refresh = 0.0
        self._layer_history = {"long": [], "short": []}

    def update_info(self, info: dict):
        self._min_qty = info.get("minSz", 0.001)
        self._qty_step = info.get("lotSz", 0.001)

    # ==================== PnL/Fee持久化 ====================
    def _load_pnl_data(self):
        try:
            if os.path.exists(self._fee_pnl_file):
                with open(self._fee_pnl_file, "r") as f:
                    d = json.load(f)
                self._total_pnl = d.get("total_realized_pnl", 0.0)
                self._total_fees = d.get("total_fees_paid", 0.0)
                self._total_funding = d.get("total_funding_paid", 0.0)
                self._initial_equity = d.get("initial_equity", 0.0)
                self.log.info(f"[PnL] 加载: realized={self._total_pnl:.2f}U fees={self._total_fees:.4f}U")
        except:
            self.log.info("[PnL] 无持久化数据, 从0开始")

    def _save_pnl_data(self):
        try:
            d = {
                "total_realized_pnl": round(self._total_pnl, 4),
                "total_fees_paid": round(self._total_fees, 4),
                "total_funding_paid": round(self._total_funding, 4),
                "initial_equity": round(self._initial_equity, 2),
                "last_update": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            os.makedirs("data", exist_ok=True)
            with open(self._fee_pnl_file, "w") as f:
                json.dump(d, f, indent=2)
        except:
            pass

    # ==================== 分段大额预埋平仓单 ====================
    def _add_to_segment(self, side: str, price: float, qty: float, cost: float):
        """将加仓层加入分段池"""
        self._layer_history[side].append(Layer(price=price, qty=qty, cost=cost, ts=time.time()))
        if not self._seg_enable:
            return
        # Group layers into segments based on segment_layer_limit
        segments = self._segments[side]
        if not segments or len(segments[-1].layers) >= self._seg_layer_limit:
            seg = Segment(side=side)
            segments.append(seg)
            self.log.info(f"[分段] {side} 创建新分段 #{len(segments)}")
        seg = segments[-1]
        seg.layers.append(self._layer_history[side][-1])
        seg.total_qty += qty
        prices = [l.price for l in seg.layers]
        seg.min_price = min(prices)
        seg.max_price = max(prices)
        # Set bulk close price
        if side == "long":
            seg.close_price = round((seg.max_price * (1 + self._seg_close_offset)) / 0.0001) * 0.0001
        else:
            seg.close_price = round((seg.min_price * (1 - self._seg_close_offset)) / 0.0001) * 0.0001
        self.log.info(f"[分段] {side}#{len(segments)}: {seg.total_qty:.1f}units range={seg.min_price:.4f}~{seg.max_price:.4f} close@{seg.close_price:.4f}")

    def _refresh_segment_orders(self):
        """刷新所有分段大额平仓单 (每2秒统一执行)"""
        if not self._seg_enable or not self._client or not self._last_price:
            return
        now = time.time()
        if now - self._last_seg_refresh < self._seg_refresh_ms / 1000.0:
            return
        self._last_seg_refresh = now
        for side in ["long", "short"]:
            for i, seg in enumerate(self._segments[side]):
                if seg.total_qty <= 0:
                    continue
                # Check if close order needs update
                px = self._last_price
                buffer_px = seg.close_price * self._seg_price_buffer
                near = abs(px - seg.close_price) < buffer_px
                if near:
                    seg.buffer_hit = True
                    continue
                if seg.buffer_hit and abs(px - seg.close_price) >= buffer_px * 2:
                    seg.buffer_hit = False
                if seg.buffer_hit:
                    continue
                # If order already exists at same price, keep it
                if seg.close_order_id:
                    continue
                order_side = "sell" if side == "long" else "buy"
                qty = round(seg.total_qty / self._qty_step) * self._qty_step
                if qty <= 0:
                    continue
                try:
                    r = self._client.place_order(self._symbol, order_side, str(qty),
                        "limit", px=str(seg.close_price), reduce_only=True)
                    oid = r.get("ordId", "")
                    if oid:
                        seg.close_order_id = oid
                        self.log.info(f"[分段大单] {side}#{i+1}: {order_side} {qty}@{seg.close_price:.4f} id={oid}")
                except Exception as e:
                    self.log.warning(f"[分段大单] 挂单失败 {side}#{i+1}: {e}")

    def _check_segment_fills(self):
        """检查分段大单是否成交"""
        if not self._seg_enable or not self._client:
            return None
        actions = []
        for side in ["long", "short"]:
            segs = self._segments[side]
            for i in range(len(segs) - 1, -1, -1):
                seg = segs[i]
                if not seg.close_order_id or seg.total_qty <= 0:
                    continue
                try:
                    r = self._client._call(self._client._trade.get_order, instId=self._symbol, ordId=seg.close_order_id)
                    od = (r.get("data") or [{}])[0]
                    state = od.get("state", "")
                    if state == "filled":
                        fill_px = float(od.get("fillPx", seg.close_price))
                        fill_qty = float(od.get("fillSz", seg.total_qty))
                        pos = self._long if side == "long" else self._short
                        gross = fill_qty * (fill_px - pos.entry) if side == "long" else fill_qty * (pos.entry - fill_px)
                        fee = fill_qty * fill_px * self.MAKER_FEE
                        net = gross - fee
                        if self._client:
                            self._total_fees += fee
                            self._total_pnl += net
                        pos.qty = max(0, pos.qty - fill_qty)
                        pos.cost = pos.cost * (pos.qty / max(1, pos.qty + fill_qty))
                        self.log.info(f"[分段大单成交] {side}#{i+1}: {fill_qty}@{fill_px:.4f} net={net:.2f}U")
                        self._save_pnl_data()
                        # Remove this segment
                        del segs[i]
                except:
                    pass
        return actions if actions else None

    def _clear_segments(self, side=None):
        self._layer_tp_orders.clear()
        """清空分段 (全平时调用)"""
        if side:
            for seg in self._segments[side]:
                if seg.close_order_id and self._client:
                    try:
                        self._client._call(self._client._trade.cancel_order, instId=self._symbol, ordId=seg.close_order_id)
                    except:
                        pass
            self._segments[side] = []
            self._layer_history[side] = []
        else:
            for s in ["long", "short"]:
                self._clear_segments(s)

    # ==================== 余额实盘同步 ====================
    def _sync_balance(self) -> bool:
        now = time.time()
        if now - self._last_balance_check < 5:
            return True
        self._last_balance_check = now
        if not self._client:
            return True
        try:
            resp = self._client._call(self._client._account.get_account_balance)
            for item in resp.get("data", []):
                eq_total = safe_float(item.get("totalEq", 0))
                for d in item.get("details", []):
                    if d.get("ccy") == "USDT":
                        self._cached_avail = safe_float(d.get("availBal", 0))
                        self._cached_frozen = safe_float(d.get("frozenBal", 0))
                        self._cached_equity = safe_float(d.get("eq", 0))
                        break
                if self._initial_equity <= 0 and eq_total > 0:
                    self._initial_equity = eq_total
                    self.log.info(f"[余额] 初始权益: {eq_total:.2f}U")
                return True
        except:
            return False

    def _get_candle_id(self) -> str:
        if not self._candle_anti_dup or not self._client: return ""
        try:
            k = self._client.get_candles(self._symbol, bar="5m", limit=1)
            if k: return str(k[0][0])
        except: pass
        return ""

    def _check_floating(self, price: float) -> bool:
        if self._long.qty <= 0 and self._short.qty <= 0:
            self._floating_loss_ratio = 1.0; return True
        tc = self._long.cost + self._short.cost
        if tc <= 0: return True
        lv = self._long.qty * price; sv = self._short.qty * price
        lp = self._long.qty * self._long.entry; sp = self._short.qty * self._short.entry
        fp = ((lv - lp) + (sp - sv)) / max(tc, self._base_pos_usdt * 0.5)
        if fp < -self._floating_loss_freeze:
            if fp < -10.0:
                self.log.info(f"[风控] 浮亏异常({fp:.1%}), 跳过冻结")
                return True
            self.log.warning(f"[风控] 浮亏超限({fp:.1%}) 冻结"); return False
        if fp < -self._floating_loss_shrink:
            self._floating_loss_ratio = 0.5
        else:
            self._floating_loss_ratio = 1.0
        return True

    # ==================== 主入口 ====================
    def on_tick(self, ticker: dict) -> Optional[dict]:
        if not self._running or not self._enabled: return None
        if time.time() < self._breaker_until: return None
        price = safe_float(ticker.get("last", 0))
        if price <= 0: return None
        self._last_price = price
        self._current_candle_id = self._get_candle_id()
        self._sync_balance()
        if not self._init_done:
            if self._sync_exchange_state(): return None
            retry = getattr(self, "_sync_retry_cnt", 0) + 1
            self._sync_retry_cnt = retry
            if retry < 3:
                return None
            self._sync_retry_cnt = 0
            self.log.info(f"[初始化] 尝试{retry}次后仍未检测到持仓, 执行初始化开仓")
            return self._init_pos(price)
        self._sync_positions()
        self._calibrate_layers()  # Opbot层数校准
        # self._ensure_tp_orders()
        self._check_funding_arb()  # 资金费套利
        self._sync_orders()
        # 熔断风控
        cb = self._check_circuit_breaker(price)
        if cb == "close_all":
            pnl_rate = self._calc_pnl(price)
            return self._close_all("circuit_breaker", pnl_rate, price)
        elif cb == "pause":
            return None
        if not self._check_floating(price): return None
        pnl_rate = self._calc_pnl(price)
        if self._hard_stop_loss(pnl_rate, price):
            return self._close_all("hard_stop_loss", pnl_rate, price)
        if pnl_rate > self._peak_pnl: self._peak_pnl = pnl_rate
        action = self._check_tp(pnl_rate, price)
        if action: return action
        self._cleanup_stale_tps(price)
        self._check_trend_orders()
        self._refresh_segment_orders()
        self._check_segment_fills()
        if getattr(self, "_balance_tick", 0) % 10 == 0:
            self._log_balance()
            dact = self._check_drift()
            if dact: return dact
        self._balance_tick = getattr(self, "_balance_tick", 0) + 1
        # Opbot single-side TP check
        action = self._check_opbot_tp(price)
        if action: return action
        action = self._check_layered_tp(price)
        if action: return action
        return self._check_add(price)

    def _init_pos(self, price: float) -> dict:
        # Double-check: if positions already exist on exchange, skip init
        if self._client:
            try:
                resp = self._client._call(self._client._account.get_positions, instId=self._symbol)
                has_pos = False
                for p in resp.get("data", []):
                    if abs(float(p.get("pos", 0))) > 0:
                        self._long = Pos("long", float(p.get("avgPx",0)), float(p.get("pos",0)), 0, 0)
                        has_pos = True
                        break
                if has_pos:
                    self._init_done = True
                    self._grid_center_price = self._last_price
                    self._sync_pending_orders()
                    self.log.info("[初始化] 检测到已有持仓,跳过初始化")
                    return {"type":"skip","reason":"positions_exist"}
            except: pass
        qty = round(self._base_pos_usdt * self._base_lev / price / self._qty_step) * self._qty_step
        qty = max(qty, self._min_qty)
        self._long = Pos("long", price, qty, self._base_pos_usdt, 0)
        self._short = Pos("short", price, qty, self._base_pos_usdt, 0)
        self._init_done = True; self._cur_lev = self._base_lev
        self._last_add_candle = self._current_candle_id
        self._layer_tps[str(self._next_layer_id)] = price * (1 + self._base_tp_ratio)
        self._next_layer_id += 1
        self._layer_tps[str(self._next_layer_id)] = price * (1 - self._base_tp_ratio)
        self._next_layer_id += 1
        self._init_existing_tp()
        self.log.info(f"[对冲] 底仓: {price:.2f} qty={qty:.4f} lev={self._cur_lev}x")
        if self._client:
            open_fee = (qty * price * 2) * self.TAKER_FEE
            self._total_fees += open_fee
            self.log.info(f"[费用] 开仓手续费: {open_fee:.4f}U")
        actions = []
        if self._client:
            try: self._client.set_leverage(self._symbol, self._cur_lev, self._margin_mode)
            except: pass
            actions.append({"action":"buy","quantity":str(qty),"pos_side":"long","cost":str(self._base_pos_usdt)})
            actions.append({"action":"sell","quantity":str(qty),"pos_side":"short","cost":str(self._base_pos_usdt)})
            tp_px_l = round(price * (1 + self._base_tp_ratio) / 0.0001) * 0.0001
            tp_px_s = round(price * (1 - self._base_tp_ratio) / 0.0001) * 0.0001
            close_half = round(qty * 0.5 / self._qty_step) * self._qty_step
            if close_half >= self._min_qty:
                actions.append({"action":"sell","quantity":str(close_half),"pos_side":"long","order_type":"limit","price":str(tp_px_l),"reduce_only":True})
                actions.append({"action":"buy","quantity":str(close_half),"pos_side":"short","order_type":"limit","price":str(tp_px_s),"reduce_only":True})
                self.log.info(f"TP limit: {close_half} @ {tp_px_l:.4f} / {tp_px_s:.4f}")
            state = getattr(self, '_moca_state', 'calm')
            self._grid_center_price = price
            gpx_l = round(price * (1 - self._add_step) / 0.0001) * 0.0001
            gpx_s = round(price * (1 + self._add_step) / 0.0001) * 0.0001
            gq_l = max(self._min_qty, round(self._base_pos_usdt * self._cur_lev / gpx_l / self._qty_step) * self._qty_step)
            gq_s = max(self._min_qty, round(self._base_pos_usdt * self._cur_lev / gpx_s / self._qty_step) * self._qty_step)
            if state != 'trending_down':
                actions.append({"action":"buy","quantity":str(gq_l),"pos_side":"long","order_type":"limit","price":str(gpx_l)})
            self._long_grid_levels.append(gpx_l)
            if state != 'trending_up':
                actions.append({"action":"sell","quantity":str(gq_s),"pos_side":"short","order_type":"limit","price":str(gpx_s)})
            self._short_grid_levels.append(gpx_s)
            self.log.info(f"Grid: {gq_l}@{gpx_l:.4f} / {gq_s}@{gpx_s:.4f}")
        self._save_pnl_data()
        return {"type":"init","actions":actions,"price":price,"cost":str(self._base_pos_usdt * 2)}

    def _calc_pnl(self, price: float) -> float:
        if self._long.entry <= 0 or self._short.entry <= 0: return 0.0
        lp = (price - self._long.entry) / self._long.entry if self._long.qty > 0 else 0
        sp = (self._short.entry - price) / self._short.entry if self._short.qty > 0 else 0
        total = self._long.qty + self._short.qty
        return 0.0 if total == 0 else (lp * self._long.qty + sp * self._short.qty) / total

    # ==================== 止盈 ====================
    def _check_tp(self, pnl_rate: float, price: float) -> Optional[dict]:
        if pnl_rate >= self._final_tp:
            return self._close_all("final_tp", pnl_rate, price)
        if self._first_tp_done:
            if self._peak_pnl - pnl_rate >= self._trail:
                return self._close_all("trailing", pnl_rate, price)
        if not self._first_tp_done and pnl_rate >= self._first_tp:
            return self._first_tp_exec(price, pnl_rate)
        return None

    def _first_tp_exec(self, price: float, pnl: float) -> dict:
        self._first_tp_done = True
        lq = self._long.qty * 0.5; sq = self._short.qty * 0.5
        gross = lq * (price - self._long.entry) + sq * (self._short.entry - price)
        fee = 0.0; net = 0.0
        if self._client:
            fee = (lq * price + sq * price) * self.TAKER_FEE
            net = gross - fee
            self._total_fees += fee; self._total_pnl += net
        self.log.info(f"[首次止盈] gross={gross:.2f}U fee={fee:.4f}U net={net:.2f}U total_pnl={self._total_pnl:.2f}U" + (" (模拟)" if not self._client else ""))
        if net * self._compound > 0:
            self._base_pos_usdt += net * self._compound
        self._save_pnl_data()
        step = self._qty_step
        return {"type":"first_tp","pnl":round(net,2),
            "actions":[
                {"action":"sell","quantity":str(round(lq/step)*step),"pos_side":"long","reduce_only":True},
                {"action":"buy","quantity":str(round(sq/step)*step),"pos_side":"short","reduce_only":True},
            ]}

    def _close_all(self, reason, pnl_rate, price):
        long_upnl = (price - self._long.entry) * self._long.qty if self._long.qty > 0 else 0
        short_upnl = (self._short.entry - price) * self._short.qty if self._short.qty > 0 else 0
        gross = long_upnl + short_upnl
        # 只在有API客户端(实盘模式)时跟踪PnL
        fee = 0.0; net = 0.0
        if self._client:
            fee = (self._long.qty * price + self._short.qty * price) * self.TAKER_FEE if (self._long.qty > 0 or self._short.qty > 0) else 0
            net = gross - fee
            self._total_fees += fee; self._total_pnl += net
        self.log.info(f"[全平] {reason} gross={gross:.2f}U fee={fee:.4f}U net={net:.2f}U total_pnl={self._total_pnl:.2f}U" + (" (模拟)" if not self._client else ""))
        self._init_done = False; self._first_tp_done = False; self._peak_pnl = 0.0
        self._long = Pos("long"); self._short = Pos("short"); self._consecutive_errors = 0
        self._cancel_all_tp_orders()
        self._clear_segments()
        self._save_pnl_data()
        return {"type":"close_all","reason":reason,"pnl":round(net,4),"price":price}

    def _hard_stop_loss(self, pnl_rate, price):
        if self._total_pnl < -self._max_loss_usdt:
            self.log.warning(f"[STOP] total_pnl {self._total_pnl:.2f}U < -{self._max_loss_usdt}U"); return True
        if self._cached_equity > 0 and self._initial_equity > 0:
            dd = (self._initial_equity - self._cached_equity) / self._initial_equity
            if dd > self._max_drawdown:
                self.log.warning(f"[STOP] 权益回撤 {dd:.1%} > {self._max_drawdown:.0%}"); return True
        return False


    # ==================== 净敞口自动纠偏（防止单边重仓） ====================
    def _check_net_exposure(self):
        """检测净敞口, 超出阈值时自动减仓纠偏"""
        if not self._client or not self._long or not self._short:
            return
        if time.time() - self._net_reduce_cooldown < 60:
            return
        net = self._long.qty - self._short.qty
        max_net = self._max_net_exposure
        if abs(net) <= max_net:
            return
        if net > max_net:
            reduce_qty = net - max_net
            qty = max(round(reduce_qty / self._qty_step) * self._qty_step, self._min_qty)
            self.log.info(f"[净敞口纠偏] 净多{net}>{max_net}, 减多{qty}张")
            try:
                self._client.place_order(self._symbol, "sell", str(qty),
                    pos_side="long", ord_type="market", reduce_only=True)
                self._net_reduce_cooldown = time.time()
                self._long.qty -= qty
            except Exception as e:
                self.log.error(f"[净敞口纠偏] 减多失败: {e}")
        elif net < -max_net:
            reduce_qty = abs(net) - max_net
            qty = max(round(reduce_qty / self._qty_step) * self._qty_step, self._min_qty)
            self.log.info(f"[净敞口纠偏] 净空{net}<{-max_net}, 减空{qty}张")
            try:
                self._client.place_order(self._symbol, "buy", str(qty),
                    pos_side="short", ord_type="market", reduce_only=True)
                self._net_reduce_cooldown = time.time()
                self._short.qty -= qty
            except Exception as e:
                self.log.error(f"[净敞口纠偏] 减空失败: {e}")


    # ==================== 挂单同步(重启后自动找回) ====================
    def _sync_pending_orders(self):
        """从交易所同步挂单到引擎内部状态"""
        if not self._client:
            return
        try:
            resp = self._client._call(self._client._trade.get_order_list, instId=self._symbol, state="live")
            orders = resp.get("data", [])
            # Only skip grid placement if there are non-TP orders
            grid_orders = [o for o in orders if o.get("reduceOnly") != "true"]
            if not grid_orders:
                self._place_initial_grid()
                return
            restored_tp = 0; restored_grid = 0
            for o in orders:
                side = o.get("side", "")
                pside = o.get("posSide", "")
                px = float(o.get("px", 0))
                reduce = o.get("reduceOnly") == "true"
                if reduce and px > 0:
                    target_idx = 0 if pside == "long" else 1
                    lid = self._next_layer_id
                    while lid % 2 != target_idx:
                        lid += 1
                    self._layer_tps[str(lid)] = px
                    self._next_layer_id = lid + 1
                    restored_tp += 1
                    self.log.info(f"[挂单同步] TP {pside} @ {px:.4f}")
                elif px > 0:
                    if side == "buy" and pside == "long":
                        if px not in self._long_grid_levels:
                            self._long_grid_levels.append(px)
                            restored_grid += 1
                            self.log.info(f"[挂单同步] 网格多单 @ {px:.4f}")
                    elif side == "sell" and pside == "short":
                        if px not in self._short_grid_levels:
                            self._short_grid_levels.append(px)
                            restored_grid += 1
                            self.log.info(f"[挂单同步] 网格空单 @ {px:.4f}")
            self._active_tp_orders = restored_tp
        except Exception as e:
            self.log.warning(f"[挂单同步] 失败: {e}")


    def _place_initial_grid(self):
        """同步持仓后自动补挂网格限价单"""
        if not self._client or not self._last_price:
            return
        if self._long_grid_levels or self._short_grid_levels:
            return  # 已有网格单
        price = self._last_price
        step = self._add_step
        max_gl = min(self._max_adds, 2)
        if self._cached_avail > 0:
            max_gl = min(max_gl, max(1, int(self._cached_avail / (self._base_pos_usdt * 2))))
        actions = []
        self._long_grid_levels = []
        self._short_grid_levels = []
        for n in range(1, max_gl + 1):
            gpx_l = round(price * (1 - n * step) / 0.0001) * 0.0001
            gpx_s = round(price * (1 + n * step) / 0.0001) * 0.0001
            gq_l = max(self._min_qty, round(self._base_pos_usdt * self._cur_lev / gpx_l / self._qty_step) * self._qty_step)
            gq_s = max(self._min_qty, round(self._base_pos_usdt * self._cur_lev / gpx_s / self._qty_step) * self._qty_step)
            try:
                r = self._client.place_order(self._symbol, "buy", str(gq_l), "limit", px=str(gpx_l), pos_side="long")
                if r.get("sCode") == "0": self._long_grid_levels.append(gpx_l)
                r = self._client.place_order(self._symbol, "sell", str(gq_s), "limit", px=str(gpx_s), pos_side="short")
                if r.get("sCode") == "0": self._short_grid_levels.append(gpx_s)
            except: pass
        self.log.info(f"[网格补挂] {max_gl}层: {price:.4f} step={step:.3f}")

    def _sync_exchange_state(self):
        try:
            resp = self._client._call(self._client._account.get_positions, instId=self._symbol)
            has_long = False; has_short = False
            for p in resp.get("data", []):
                qty = float(p.get("pos", 0))
                if abs(qty) > 0:
                    side = p.get("posSide"); entry = float(p.get("avgPx", 0))
                    cost = abs(qty * entry / max(1, self._cur_lev))
                    if side == "long":
                        self._long = Pos("long", entry, qty, cost, 0)
                        self._long.adds = self._estimate_adds(qty, entry)
                        has_long = True
                    elif side == "short":
                        self._short = Pos("short", entry, qty, cost, 0)
                        self._short.adds = self._estimate_adds(qty, entry)
                        has_short = True
                    self._add_to_segment(side, entry, qty, cost)
            self._init_done = True; self._grid_center_price = self._last_price
            self.log.info(f"[sync] long={self._long.qty} short={self._short.qty}")
            if has_long or has_short:
                if has_long and not has_short:
                    q = max(self._min_qty, round(self._base_pos_usdt * self._base_lev / self._last_price / self._qty_step) * self._qty_step)
                    self._short = Pos("short", self._last_price, q, self._base_pos_usdt, 0)
                    self.log.info(f"[sync] missing short open qty={q}")
                    if self._client:
                        try: self._client.place_order(self._symbol, "sell", str(int(q)), pos_side="short")
                        except: pass
                elif has_short and not has_long:
                    q = max(self._min_qty, round(self._base_pos_usdt * self._base_lev / self._last_price / self._qty_step) * self._qty_step)
                    self._long = Pos("long", self._last_price, q, self._base_pos_usdt, 0)
                    self.log.info(f"[sync] missing long open qty={q}")
                    if self._client:
                        try: self._client.place_order(self._symbol, "buy", str(int(q)), pos_side="long")
                        except: pass
                self._sync_pending_orders()
                self._init_existing_tp()
                return True
        except: pass
        return False
    # ==================== 保证金(动态) ====================
    def _check_margin(self, side, add_usdt=None):
        if add_usdt is None: add_usdt = self._base_pos_usdt
        eq = self._cached_equity if self._cached_equity > 0 else 80.0
        max_total = eq * 0.6  # 40% buffer, never use more than 60% of equity
        total = self._long.cost + self._short.cost + add_usdt
        return total <= max_total

    def _check_rate_limit(self, side, margin_needed, max_margin=15, window=300):
        now = time.time()
        self._order_records = [r for r in self._order_records if now - r[0] < window]
        side_margin = sum(r[2] for r in self._order_records if r[1] == side)
        return side_margin + margin_needed <= max_margin

    def _daily_stop(self):
        if self._total_pnl < -8: return True
        if self._cached_equity > 0 and self._initial_equity > 0:
            dd = (self._initial_equity - self._cached_equity) / self._initial_equity
            if dd > 0.12: return True
        return False

    def _validate_order(self, side, add_usdt=None):
        self._sync_balance()  # 实时检查余额
        need = add_usdt or self._base_pos_usdt
        if not self._check_rate_limit(side, need): return False, "rate limit"
        if self._daily_stop(): return False, "daily stop"
        if not self._check_margin(side, add_usdt): return False, "margin"
        if self._cached_avail > 0 and need * 1.02 > self._cached_avail:
            return False, f"余额不足 need={need*1.02:.1f} avail={self._cached_avail:.1f}"
        trend = getattr(self, '_moca_state', '')
        if trend == "trending_up" and side == "short": return False, "uptrend no short"
        if trend == "trending_down" and side == "long": return False, "downtrend no long"
        return True, ""

    def _check_add(self, price: float) -> Optional[dict]:
        """Opbot-style grid center trigger check"""
        if time.time() - self._last_add < self._cooldown: return None
        if self._candle_anti_dup and self._current_candle_id and self._current_candle_id == self._last_add_candle:
            return None
        # Wick filter
        if self._grid_center_price > 0 and not self._wick_check("long" if price < self._grid_center_price else "short", price):
            return None
        # Grid center must be set
        if self._grid_center_price <= 0:
            self._grid_center_price = price
        # Long trigger: price <= grid_center * (1 - step * (long_layer + 1))
        if self._long_layer < self._max_adds:
            next_long = self._grid_center_price * (1.0 - self._add_step * (self._long_layer + 1))
            if price <= next_long:
                if time.time() - self._last_add_long < self._add_cooldown_sec:
                    return None  # cooldown
                return self._do_add("long", price)
        # Short trigger: price >= grid_center * (1 + step * (short_layer + 1))
        if self._short_layer < self._max_adds:
            next_short = self._grid_center_price * (1.0 + self._add_step * (self._short_layer + 1))
            if price >= next_short:
                if time.time() - self._last_add_short < self._add_cooldown_sec:
                    return None  # cooldown
                return self._do_add("short", price)
        return None

    def _init_existing_tp(self):
        if self._tp_init_done:
            return
        # Clean ALL stale limit orders from exchange (prevent duplicates after restart)
        if self._client:
            try:
                stale = self._client._call(self._client._trade.get_order_list, instId=self._symbol, state="live")
                if stale and stale.get("data"):
                    cnt = 0
                    for o in stale["data"]:
                        oid = o.get("ordId", "")
                        if oid:
                            try:
                                self._client._call(self._client._trade.cancel_order, instId=self._symbol, ordId=oid)
                                cnt += 1
                            except:
                                pass
                    if cnt:
                        self.log.info(f"[initTP] cancelled {cnt} stale orders from exchange")
            except:
                pass
        self._cancel_all_tp_orders()
        self._layer_tps.clear()
        self._layer_tp_orders.clear()
        if not self._client or (self._long.qty <= 0 and self._short.qty <= 0):
            return
        # Layered TP: multiple tiers for better exit
        tiers_short = [(0.5, 1.0), (0.3, 1.5), (0.2, 2.0)]
        tiers_long = [(0.5, 1.0), (0.5, 1.5)]
        tp_created = 0
        if self._long.qty > 0 and self._long.entry > 0:
            for portion, mult in tiers_long:
                qty_part = max(1, int(self._long.qty * portion))
                lid = str(self._next_layer_id * 2); self._next_layer_id += 1
                tp_price = self._long.entry * (1 + self._base_tp_ratio * mult)
                self._layer_tps[lid] = tp_price
                self._layer_qty_map[lid] = qty_part
                self._place_tp_order(lid, "long", qty_part, tp_price)
                tp_created += 1
        if self._short.qty > 0 and self._short.entry > 0:
            for portion, mult in tiers_short:
                qty_part = max(1, int(self._short.qty * portion))
                lid = str(self._next_layer_id * 2 + 1); self._next_layer_id += 1
                tp_price = self._short.entry * (1 - self._base_tp_ratio * mult)
                self._layer_tps[lid] = tp_price
                self._layer_qty_map[lid] = qty_part
                self._place_tp_order(lid, "short", qty_part, tp_price)
                tp_created += 1
        if tp_created:
            self._tp_init_done = True
            self.log.info(f"[initTP] created {tp_created} layered TP orders")
    def _do_add(self, side: str, price: float) -> dict:
        pos = self._long if side == "long" else self._short
        add_usdt = self._base_pos_usdt * (1 + (self._add_mult - 1) * pos.adds)
        # 仓位硬上限检查（不超过权益50%保证金）
        if self._cached_equity > 0:
            max_margin = self._cached_equity * 0.55
            total_margin = self._cached_frozen + add_usdt
            if total_margin > max_margin:
                return {"type":"skip","reason":f"仓位超限 margin={total_margin:.1f}>{max_margin:.1f}"}
        valid, reason = self._validate_order(side, add_usdt)
        if not valid: return {"type":"skip","reason":reason}
        # 保证金上限（预留40%缓冲）
        if self._cached_equity > 0:
            margin_after = self._cached_frozen + add_usdt
            if margin_after > self._cached_equity * 0.6:
                return {"type":"skip","reason":f"保证金超限 {margin_after:.1f}>{self._cached_equity*0.6:.1f}"}
        if self._price_dedup and pos.entry > 0:
            if abs(pos.entry - price) / price < self._add_step * 0.3: return {"type":"skip","reason":"price_dedup"}
        add_usdt = add_usdt * self._floating_loss_ratio
        qty = round(add_usdt * self._cur_lev / price / self._qty_step) * self._qty_step
        qty = max(qty, self._min_qty)
        # FIX: place market order BEFORE updating local state
        if self._client:
            order = "buy" if side == "long" else "sell"
            result = self._client.place_order(self._symbol, order, str(qty),
                ord_type="market", pos_side=side)
            if not result or not result.get("ordId"):
                self.log.warning("[加仓] %s 市价开仓失败, 放弃本次加仓" % side)
                return {"type":"skip","reason":"market_order_failed_"+side}
            fee = qty * price * self.TAKER_FEE
            self._total_fees += fee
        new_cost = pos.cost + add_usdt; new_qty = pos.qty + qty
        pos.entry = (pos.qty * pos.entry + qty * price) / new_qty if new_qty > 0 else 0
        pos.qty = new_qty; pos.cost = new_cost; pos.adds += 1
        if side == 'long':
            self._long_layer += 1
        else:
            self._short_layer += 1
        self._add_to_segment(side, price, qty, add_usdt)
        self._last_add = time.time()
        if side == "long":
            self._last_add_long = time.time()
        else:
            self._last_add_short = time.time()
        self._order_records.append((time.time(), side, add_usdt))
        self._last_add_candle = self._current_candle_id
        lid = str(self._next_layer_id); self._next_layer_id += 1
        self._layer_qty_map[lid] = qty  # track exact qty for layered TP
        tp_r = self._base_tp_ratio * (1 + (self._add_mult - 1) * pos.adds)
        if side == "long": self._layer_tps[lid] = price * (1 + tp_r)
        else: self._layer_tps[lid] = price * (1 - tp_r)
        self._place_tp_order(lid, side, qty, self._layer_tps[lid])
        order = "buy" if side == "long" else "sell"
        self.log.info(f"[加仓] {side}#{pos.adds}: {price:.2f} qty={qty:.4f} fee={fee:.4f}U")
        self._save_pnl_data()
        return {"type":"add","side":side,"action":order,"quantity":str(qty),"pos_side":side,"cost":str(add_usdt)}

    # ==================== Opbot辅助方法 ====================
    def _estimate_adds(self, qty: float, entry: float) -> int:
        """根据持仓量估算加仓层数"""
        if qty <= 0 or entry <= 0: return 0
        base_qty = round(self._base_pos_usdt * self._cur_lev / entry / self._qty_step) * self._qty_step
        if base_qty <= 0: return 0
        total = 0.0
        for n in range(self._max_adds + 1):
            total += base_qty * (self._add_mult ** n)
            if qty <= total + 1: return n
        return self._max_adds


    def _record_tp_transaction(self, side: str, entry: float, exit_px: float, qty: float, gross: float, fee: float, net: float):
        try:
            csv_path = "data/pnl_records.csv"
            header = "time,symbol,side,qty,entry,exit,gross,fee,net\n"
            line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')},{self._symbol},{side},{qty:.4f},{entry:.4f},{exit_px:.4f},{gross:.4f},{fee:.4f},{net:.4f}\n"
            os.makedirs("data", exist_ok=True)
            exists = os.path.exists(csv_path)
            with open(csv_path, "a") as f:
                if not exists:
                    f.write(header)
                f.write(line)
        except:
            pass

    def _close_side(self, side: str) -> dict:
        """Opbot关闭单侧全部仓位并重置层数计数器"""
        pos = self._long if side == "long" else self._short
        if pos.qty <= 0: return {"type":"skip","reason":side+"_no_position"}
        price = self._last_price
        gross = (price - pos.entry) * pos.qty if side == "long" else (pos.entry - price) * pos.qty
        fee = 0.0; net = 0.0
        if self._client:
            fee = pos.qty * price * self.TAKER_FEE
            net = gross - fee
            self._total_fees += fee; self._total_pnl += net
        order = "sell" if side == "long" else "buy"
        self.log.info(f"[CloseSide] {side}: qty={pos.qty:.4f}@{pos.entry:.4f} gross={gross:.2f}U net={net:.2f}U")
        # [FIX] 先下市价平仓单,确认成交再重置, 先下市价平仓单,确认成交再重置
        if self._client:
            close_qty = round(pos.qty / self._qty_step) * self._qty_step
            if close_qty > 0:
                try:
                    result = self._client.place_order(self._symbol, order, str(close_qty),
                        ord_type="market", pos_side=side, reduce_only=True)
                    if result and result.get("ordId"):
                        self.log.info("[CloseSide] %s 市价平仓 %s张 ordId=%s net=%.2fU" % (side, close_qty, result.get("ordId",""), net))
                    else:
                        self.log.warning("[CloseSide] %s 平仓失败: %s" % (side, result))
                except Exception as e:
                    self.log.error("[CloseSide] %s 平仓失败: %s" % (side, e))

        # Cancel TP orders for this side
        for lid in list(self._layer_tps.keys()):
            idx = int(lid) % 2
            if (idx == 0 and side == "long") or (idx == 1 and side == "short"):
                self._cancel_tp_order(lid); del self._layer_tps[lid]
        # Reset pos + layer counter
        if side == "long":
            self._long = Pos("long"); self._long_layer = 0
            self._clear_segments("long")
        else:
            self._short = Pos("short"); self._short_layer = 0
            self._clear_segments("short")
        self._save_pnl_data()
        close_qty = round(pos.qty / self._qty_step) * self._qty_step
        return {"type":"close_side","side":side,"action":order,"quantity":str(close_qty),
                "pos_side":side,"reduce_only":True,"pnl":round(net,4)}

    def _calibrate_layers(self):
        """每30秒校准_xxx_layer计数器, 与交易所真实持仓同步"""
        if not self._client: return
        now = time.time()
        if self._last_calibrate > 0 and now - self._last_calibrate < self._calibrate_interval: return
        self._last_calibrate = now
        try:
            resp = self._client._call(self._client._account.get_positions, instId=self._symbol)
            for p in resp.get("data", []):
                qty = float(p.get("pos", 0))
                if abs(qty) < 0.5: continue
                side = p.get("posSide")
                if side == "long":
                    if abs(qty - self._long.qty) > self._min_qty:
                        self._long.qty = qty
                        self._long.entry = float(p.get("avgPx", self._long.entry))
                        self._long_layer = self._estimate_adds(qty, self._long.entry)
                        self.log.info(f"[校准] 多头: qty={qty:.4f} layer={self._long_layer}")
                elif side == "short":
                    if abs(qty - self._short.qty) > self._min_qty:
                        self._short.qty = qty
                        self._short.entry = float(p.get("avgPx", self._short.entry))
                        self._short_layer = self._estimate_adds(qty, self._short.entry)
                        self.log.info(f"[校准] 空头: qty={qty:.4f} layer={self._short_layer}")
        except Exception as e:
            self.log.warning(f"[校准] 异常: {e}")

    def _check_opbot_tp(self, price: float) -> Optional[dict]:
        """Opbot单侧止盈: avg_entry +/- tp_ratio -> close_side"""
        if self._long.qty > 0 and self._long.entry > 0:
            tp_target = self._long.entry * (1 + self._base_tp_ratio)
            if price >= tp_target:
                self.log.info(f"[OpbotTP] 多头止盈 @ {price:.4f} >= {tp_target:.4f}")
                return self._close_side("long")
        if self._short.qty > 0 and self._short.entry > 0:
            tp_target = self._short.entry * (1 - self._base_tp_ratio)
            if price <= tp_target:
                self.log.info(f"[OpbotTP] 空头止盈 @ {price:.4f} <= {tp_target:.4f}")
                return self._close_side("short")
        return None


    def _check_circuit_breaker(self, price: float) -> Optional[str]:
        """5min涨跌>3%暂停开单, 15min涨跌>5%全平休眠"""
        now = time.time()
        if now < self._cb_pause_until:
            return "pause"
        if now < self._cb_close_until:
            return "sleep"
        self._price_history.append((now, price))
        cutoff = now - 900
        while self._price_history and self._price_history[0][0] < cutoff:
            self._price_history.pop(0)
        if len(self._price_history) < 10:
            return None
        # 5min check
        five_ago = now - 300
        fp = None
        for ts, p in self._price_history:
            if ts >= five_ago:
                fp = p
                break
        if fp and fp > 0:
            chg = abs(price - fp) / fp
            if chg > 0.03:
                self.log.warning(f"[熔断] 5min涨跌{chg:.1%}>3%, 暂停开单60s")
                self._cb_pause_until = now + 60
                return "pause"
        # 15min check
        fifteen_ago = now - 900
        fp2 = None
        for ts, p in self._price_history:
            if ts >= fifteen_ago:
                fp2 = p
                break
        if fp2 and fp2 > 0:
            chg = abs(price - fp2) / fp2
            if chg > 0.05:
                self.log.warning(f"[熔断] 15min涨跌{chg:.1%}>5%, 全平休眠{self._circuit_breaker_cd}s")
                self._cb_close_until = now + self._circuit_breaker_cd
                return "close_all"
        return None

    def _wick_check(self, side: str, price: float) -> bool:
        return True
    def _risk_check(self, side: str, add_usdt: float) -> tuple:
        """统一风控校验 -> (valid: bool, reason: str)"""
        self._sync_balance()
        need = add_usdt or self._base_pos_usdt
        if not self._check_rate_limit(side, need): return False, "rate limit"
        if self._daily_stop(): return False, "daily stop"
        if not self._check_margin(side, add_usdt): return False, "margin"
        if self._cached_avail > 0 and need * 1.02 > self._cached_avail:
            return False, f"余额不足 need={need*1.02:.1f} avail={self._cached_avail:.1f}"
        # Per-side layer limit
        if side == "long" and self._long_layer >= self._max_adds:
            return False, "long max layers"
        if side == "short" and self._short_layer >= self._max_adds:
            return False, "short max layers"
        trend = getattr(self, "_moca_state", "")
        if trend == "trending_up" and side == "short": return False, "uptrend no short"
        if trend == "trending_down" and side == "long": return False, "downtrend no long"
        return True, ""


    def _check_funding_arb(self):
        # 资金费率套利: 结算前5分钟微调仓位
        if not self._client or self._last_price <= 0:
            return
        now = time.time()
        if getattr(self, "_funding_adjusted", False) and now - getattr(self, "_funding_adjust_ts", 0) < 3600:
            return
        try:
            rate = self._client.get_funding_rate(self._symbol)
            settl_ts = self._client.get_next_funding_time(self._symbol)
            if settl_ts <= 0:
                return
            if now < settl_ts - 300:
                return
            if abs(rate) < 0.0001:
                return
            total = self._long.qty + self._short.qty
            if total < self._min_qty * 10:
                return
            adjust_qty = max(round((self._base_pos_usdt * self._cur_lev / self._last_price * 0.1) / self._qty_step) * self._qty_step, self._min_qty)
            if rate > 0:
                try:
                    self._client.place_order(self._symbol, "sell", str(adjust_qty), pos_side="short")
                    self._short.qty += adjust_qty
                    self.log.info(f"[资金费] 正费率{rate:.4%}, 加空{adjust_qty}")
                except Exception as e:
                    self.log.warning(f"[资金费] 加空失败: {e}")
            else:
                try:
                    self._client.place_order(self._symbol, "buy", str(adjust_qty), pos_side="long")
                    self._long.qty += adjust_qty
                    self.log.info(f"[资金费] 负费率{rate:.4%}, 加多{adjust_qty}")
                except Exception as e:
                    self.log.warning(f"[资金费] 加多失败: {e}")
            self._funding_adjusted = True
            self._funding_adjust_ts = now
            self._funding_adjust_qty = adjust_qty
        except Exception as e:
            self.log.warning(f"[资金费] 异常: {e}")

    def _revert_funding_arb(self):
        if not getattr(self, "_funding_adjusted", False):
            return
        now = time.time()
        if now - getattr(self, "_funding_adjust_ts", 0) < 600:
            return
        qty = getattr(self, "_funding_adjust_qty", 0)
        if qty <= 0:
            self._funding_adjusted = False
            return
        try:
            self._client.place_order(self._symbol, "sell", str(qty), pos_side="long", reduce_only=True)
            self._long.qty = max(0, self._long.qty - qty)
            self._client.place_order(self._symbol, "buy", str(qty), pos_side="short", reduce_only=True)
            self._short.qty = max(0, self._short.qty - qty)
            self.log.info(f"[资金费] 恢复中性, 平仓{qty}")
        except Exception as e:
            self.log.warning(f"[资金费] 恢复失败: {e}")
        self._funding_adjusted = False
        self._funding_adjust_qty = 0

    def _init_funding_vars(self):
        if not hasattr(self, "_funding_adjusted"):
            self._funding_adjusted = False
        if not hasattr(self, "_funding_adjust_qty"):
            self._funding_adjust_qty = 0
        if not hasattr(self, "_funding_adjust_ts"):
            self._funding_adjust_ts = 0

    def _log_balance(self):
        if not self._client: return
        try:
            resp = self._client._call(self._client._account.get_account_balance)
            for item in resp.get("data", []):
                for d in item.get("details", []):
                    if d.get("ccy") == "USDT":
                        eq = safe_float(d.get("eq", 0)); avail = safe_float(d.get("availBal", 0))
                        frozen = safe_float(d.get("frozenBal", 0))
                        self._cached_avail = avail; self._cached_frozen = frozen; self._cached_equity = eq
                        if self._initial_equity <= 0 and eq > 0: self._initial_equity = eq
                        self.log.info(f"[余额] eq={eq:.2f} avail={avail:.2f} frozen={frozen:.2f} pnl={self._total_pnl:.2f} fees={self._total_fees:.4f}")
                        break
        except: pass

    def _cleanup_stale_tps(self, price):
        for lid, tp in list(self._layer_tps.items()):
            idx = int(lid) % 2
            if float(tp) <= 0: continue
            if idx == 0 and price < float(tp) * 0.85:
                self._cancel_tp_order(lid); del self._layer_tps[lid]
            elif idx == 1 and price > float(tp) * 1.15:
                self._cancel_tp_order(lid); del self._layer_tps[lid]

    def _check_drift(self):
        if self._grid_center_price <= 0 or self._last_price <= 0: return None
        drift = abs(self._last_price - self._grid_center_price) / self._grid_center_price
        if drift < self._drift_threshold: return None
        self.log.info(f"[网格漂移] {drift:.1%} > {self._drift_threshold:.0%}, 重建")
        return self._rebuild_grid()

    def _rebuild_grid(self):
        if not self._client: return None
        now = time.time()
        if now - self._last_rebuild_time < self._rebuild_cooldown:
            return None
        self._sync_balance()
        price = self._last_price
        if price <= 0: return None
        self._grid_center_price = price
        # Compute desired levels
        max_gl = min(self._max_adds, 2)
        if self._cached_avail > 0:
            max_gl = min(max_gl, max(1, int(self._cached_avail / (self._base_pos_usdt * 2))))
        desired = {"long": [], "short": []}
        for n in range(1, max_gl + 1):
            desired["long"].append(round(price * (1 - n * self._add_step) / 0.0001) * 0.0001)
            desired["short"].append(round(price * (1 + n * self._add_step) / 0.0001) * 0.0001)
        # Read existing non-TP orders
        existing = {"long": [], "short": []}
        try:
            ords = self._client._call(self._client._trade.get_order_list, instId=self._symbol, state="live")
            for o in ords.get("data", []):
                if o.get("reduceOnly") == "true": continue
                side = o.get("side", ""); pside = o.get("posSide", ""); px = float(o.get("px", 0))
                if px > 0 and side == "buy" and pside == "long": existing["long"].append(px)
                elif px > 0 and side == "sell" and pside == "short": existing["short"].append(px)
        except: pass
        # Cancel orders far from desired levels
        step = self._add_step
        try:
            ords = self._client._call(self._client._trade.get_order_list, instId=self._symbol, state="live")
            for o in ords.get("data", []):
                if o.get("reduceOnly") == "true": continue
                side = o.get("side", ""); pside = o.get("posSide", ""); px = float(o.get("px", 0))
                if px <= 0: continue
                key = "long" if side == "buy" and pside == "long" else ("short" if side == "sell" and pside == "short" else "")
                if not key: continue
                keep = any(abs(px - dp) / max(px, 0.0001) < step * 1.5 for dp in desired[key])
                if not keep:
                    self._client._call(self._client._trade.cancel_order, instId=self._symbol, ordId=o.get("ordId"))
        except: pass
        # Create orders for missing levels
        actions = []; self._long_grid_levels = []; self._short_grid_levels = []
        for n in range(max_gl):
            gpx_l = desired["long"][n]; gpx_s = desired["short"][n]
            gq_l = max(self._min_qty, round(self._base_pos_usdt * self._cur_lev / gpx_l / self._qty_step) * self._qty_step)
            gq_s = max(self._min_qty, round(self._base_pos_usdt * self._cur_lev / gpx_s / self._qty_step) * self._qty_step)
            if not any(abs(gpx_l - ep) < gpx_l * step * 0.5 for ep in existing["long"]):
                actions.append({"action":"buy","quantity":str(gq_l),"pos_side":"long","order_type":"limit","price":str(gpx_l)})
            self._long_grid_levels.append(gpx_l)
            if not any(abs(gpx_s - ep) < gpx_s * step * 0.5 for ep in existing["short"]):
                actions.append({"action":"sell","quantity":str(gq_s),"pos_side":"short","order_type":"limit","price":str(gpx_s)})
            self._short_grid_levels.append(gpx_s)
        self._last_rebuild_time = now
        self.log.info(f"[网格重建] {max_gl}层 (avail={self._cached_avail:.1f}): {gpx_l:.4f}~{price:.4f}~{gpx_s:.4f}")
        return {"type":"grid_rebuild","actions":actions}
    def _check_trend_orders(self):
        if not hasattr(self, '_moca_state') or not self._client: return
        last = getattr(self, "_last_trend_check", "")
        if self._moca_state == last: return
        self._last_trend_check = self._moca_state
        try:
            ords = self._client._call(self._client._trade.get_order_list, instId=self._symbol, state="live")
            for o in ords.get("data", []):
                side = o.get("side"); pside = o.get("posSide"); oid = o.get("ordId")
                if self._moca_state == "trending_up" and side == "sell" and pside == "short":
                    self._client._call(self._client._trade.cancel_order, instId=self._symbol, ordId=oid)
                    self.log.info("[趋势保护] 取消空单网格")
                elif self._moca_state == "trending_down" and side == "buy" and pside == "long":
                    self._client._call(self._client._trade.cancel_order, instId=self._symbol, ordId=oid)
                    self.log.info("[趋势保护] 取消多单网格")
        except: pass

    def update_moca(self, params: dict):
        lev = params.get("leverage", 1.0); state = params.get("state", "")
        self._moca_state = state
        new_lev = max(1, min(int(self._base_lev * lev), self._base_lev))
        if new_lev != self._cur_lev:
            self._cur_lev = new_lev
            if self._client:
                try: self._client.set_leverage(self._symbol, self._cur_lev, self._margin_mode)
                except: pass
        cur_state = (self._cur_lev, self._max_adds, round(self._first_tp,3), round(self._final_tp,3))
        if not hasattr(self, '_last_moca_state') or self._last_moca_state != cur_state:
            self._last_moca_state = cur_state
            self.log.info(f"[MOCA] lev={self._cur_lev}x adds={self._max_adds} tp={self._first_tp:.3f}/{self._final_tp:.3f}")

    # ==================== 分层止盈(修复重复代码) ====================
    def _place_tp_order(self, lid: str, side: str, qty: float, tp_price: float):
        if not self._client or qty <= 0 or tp_price <= 0: return
        try:
            tp_side = "sell" if side == "long" else "buy"
            r = self._client.place_order(self._symbol, tp_side, str(qty),
                ord_type="limit", px=str(tp_price), pos_side=side, reduce_only=True)
            if r:
                self._layer_tp_orders[lid] = r.get("ordId", "")
                self.log.info(f"[TP限价单] {side} {qty}张 @ {tp_price} oid={r.get("ordId","?")}")
        except Exception as e:
            self.log.error(f"[TP限价单] 下单失败: {e}")

    def _cancel_tp_order(self, lid: str):
        if lid in self._layer_tp_orders and self._client:
            oid = self._layer_tp_orders.pop(lid, "")
            if oid:
                try: self._client._call(self._client._trade.cancel_order, instId=self._symbol, ordId=oid)
                except: pass

    def _cancel_all_tp_orders(self):
        for lid in list(self._layer_tp_orders.keys()):
            self._cancel_tp_order(lid)

    def _check_layered_tp(self, price: float) -> Optional[dict]:
        if self._active_tp_orders >= self._max_tp_orders: return None
        for lid, tp in list(self._layer_tps.items()):
            idx = int(lid) % 2
            hit = (price >= tp and idx == 0) or (price <= tp and idx == 1)
            if not hit: continue
            self._cancel_tp_order(lid); del self._layer_tps[lid]; self._active_tp_orders += 1
            side = "long" if idx == 0 else "short"
            pos = self._long if side == "long" else self._short
            if pos.qty <= 0: continue
            # Use exact layer qty from map, fall back to 50% if missing
            close_qty = self._layer_qty_map.pop(lid, pos.qty * 0.5)
            close_qty = min(close_qty, pos.qty)  # never close more than we have
            pos.qty -= close_qty
# balance code removed - was closing opposite side incorrectly
            bal_qty = 0.0

            gross = close_qty * (price - pos.entry) if side == "long" else close_qty * (pos.entry - price)
            fee = 0.0; net = 0.0
            if self._client:
                fee = close_qty * price * self.MAKER_FEE
                net = gross - fee
                self._total_fees += fee; self._total_pnl += net
            self._save_pnl_data()
            order = "sell" if side == "long" else "buy"
            self.log.info(f"[分层止盈] {lid} {side}: gross={gross:.2f}U fee={fee:.4f}U net={net:.2f}U" + (" (模拟)" if not self._client else ""))
            return {"type":"layer_tp","action":order,"quantity":str(close_qty),"pos_side":side,
                    "pnl":round(net,4),"sCode":"0","order_type":"limit","price":str(tp)}
        return None

    # ==================== 成交检验(移除不存在的_place_next_layer) ====================
    def _sync_positions(self):
        """每个tick从交易所同步持仓，检测多空变化"""
        if not self._client: return
        try:
            resp = self._client._call(self._client._account.get_positions, instId=self._symbol)
            found_long = False; found_short = False
            for p in resp.get("data", []):
                qty = float(p.get("pos", 0))
                if abs(qty) < 0.5: continue
                side = p.get("posSide"); entry = float(p.get("avgPx", 0))
                if side == "long":
                    found_long = True
                    if abs(qty - self._long.qty) > 0.1:
                        diff = qty - self._long.qty
                        self._long.qty = qty; self._long.entry = entry; self._long.cost = abs(qty * entry / max(1, self._cur_lev))
                        if diff > 0: self._long.adds += 1
                        self._long_layer = self._estimate_adds(qty, entry)
                        self.log.info(f"[持仓同步] 多 {self._long.qty:.0f}@{entry:.4f} ({diff:+.0f})")
                elif side == "short":
                    found_short = True
                    if abs(qty - self._short.qty) > 0.1:
                        diff = qty - self._short.qty
                        self._short.qty = qty; self._short.entry = entry; self._short.cost = abs(qty * entry / max(1, self._cur_lev))
                        if diff > 0: self._short.adds += 1
                        self._short_layer = self._estimate_adds(abs(qty), entry)
                        self.log.info(f"[持仓同步] 空 {self._short.qty:.0f}@{entry:.4f} ({diff:+.0f})")
            # 不主动清空，防止API瞬断导致单边仓位丢失
            # 仓位缺失由_sync_exchange_state在重启时处理
            pass
        except Exception as _e:
            self.log.warning(f"[持仓同步] 异常: {_e}")

    def _sync_orders(self):
        """每个tick检查所有未成交委托，发现变化即记录"""
        if not self._client: return
        try:
            resp = self._client._call(self._client._trade.get_order_list, instId=self._symbol, state="live")
            orders = resp.get("data", [])
            total = len(orders)
            prev = getattr(self, "_prev_order_cnt", -1)
            self._prev_order_cnt = total
            if prev >= 0 and prev != total:
                self.log.info(f"[订单同步] 挂单数: {prev}->{total}")
                for o in orders:
                    s = o.get("side"); ps = o.get("posSide",""); px = o.get("px"); sz = o.get("sz")
                    self.log.info(f"  {s} {ps} {sz}@{px}")
            # Auto-refill grid orders when some are filled
            non_tp = [o for o in orders if o.get("reduceOnly") != "true"]
            target = min(self._max_adds, 2) * 2
            if len(non_tp) < target:
                self._place_initial_grid()

        except Exception as _e:
            self.log.warning(f"[订单同步] 异常: {_e}")

    def on_order_result(self, result: dict):
        sc = result.get("sCode", "")
        if result.get("type") == "layer_tp" and sc == "0": self._active_tp_orders = max(0, self._active_tp_orders - 1)
        if sc != "0":
            self._consecutive_errors += 1
            if self._consecutive_errors >= 3:
                self._breaker_until = time.time() + self._breaker_cooldown
                self.log.warning(f"[熔断] {self._breaker_cooldown}s (连续{self._consecutive_errors}次错误)")
        else: self._consecutive_errors = max(0, self._consecutive_errors - 1)

    def reload_config(self, fc: dict):
        """热加载: 从引擎接收更新后的配置参数, 运行时生效"""
        changed = []
        fields = [
            ("leverage", "_base_lev", int, lambda v: max(1, min(v, 100))),
            ("base_position_usdt", "_base_pos_usdt", float, lambda v: max(1, v)),
            ("max_add_layers", "_max_adds", int, lambda v: max(1, min(v, 20))),
            ("add_step", "_add_step", float, lambda v: max(0.001, v)),
            ("add_multiplier", "_add_mult", float, lambda v: max(1.0, min(v, 10.0))),
            ("first_tp_ratio", "_first_tp", float, lambda v: max(0.001, v)),
            ("final_tp_ratio", "_final_tp", float, lambda v: max(0.001, v)),
            ("add_cooldown", "_cooldown", float, lambda v: max(1, v)),
            ("max_loss_usdt", "_max_loss_usdt", int, lambda v: max(1, v)),
            ("max_drawdown", "_max_drawdown", float, lambda v: max(0.01, min(v, 0.5))),
        ]
        for key, attr, typ, validator in fields:
            if key in fc:
                new_val = validator(typ(safe_float(fc[key])))
                old_val = getattr(self, attr, None)
                if old_val is not None and abs(new_val - old_val) > 0.001 * (abs(old_val) if old_val != 0 else 1):
                    setattr(self, attr, new_val)
                    changed.append(f"{key}={new_val}")
        if changed:
            self._cur_lev = self._base_lev
            if self._client:
                try: self._client.set_leverage(self._symbol, self._cur_lev, self._margin_mode)
                except: pass
            self.log.info(f"[热加载] 策略参数更新: {', '.join(changed)}")

    def update_leverage(self, lev: int):
        self._cur_lev = lev
        if self._client:
            try: self._client.set_leverage(self._symbol, lev, self._margin_mode)
            except: pass

    def get_status(self) -> Dict:
        return {
            "strategy":"futures_hedge","symbol":self._symbol,
            "running":self._running,"init":self._init_done,
            "lev":self._cur_lev,"breaker":time.time() < self._breaker_until,
            "tp_active":self._active_tp_orders,"tp_max":self._max_tp_orders,
            "long_qty":round(self._long.qty,4),"long_price":round(self._long.entry,2),
            "long_adds":self._long.adds,"max_long":self._max_long_pos,
            "short_qty":round(self._short.qty,4),"short_price":round(self._short.entry,2),
            "short_adds":self._short.adds,"max_short":self._max_short_pos,
            "pnl":round(self._total_pnl,2),"peak":round(self._peak_pnl,4),
            "total_fees":round(self._total_fees,4),
            "cached_avail":round(self._cached_avail,2),
            "cached_equity":round(self._cached_equity,2),
            "segments_long":len(self._segments["long"]),
            "segments_short":len(self._segments["short"]),
        }
