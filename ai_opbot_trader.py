#!/usr/bin/env python3
"""AI-Trader Opbot Grid Strategy - BTC/ETH"""
import os, sys, time, json, ssl, urllib.request

sys.path.insert(0, "/opt/okx_quant")
from utils.logger import get_logger
from utils.helpers import safe_float
import logging
logging.basicConfig(level=logging.INFO, format="[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S", stream=sys.stdout, force=True)

BASE = "https://ai4trade.ai/api"
CHALLENGE = "challenge-collab-v1-crypto-individual"

SYMBOLS = {
    "BTC": {"step": 0.005, "max_layers": 6, "mult": 1.25, "tp": 0.01, "position_pct": 0.01, "lot_step": 0.001, "min_qty": 0.001},
    "ETH": {"step": 0.005, "max_layers": 6, "mult": 1.25, "tp": 0.01, "position_pct": 0.01, "lot_step": 0.001, "min_qty": 0.01},
}


class AIOpbot:
    def __init__(self):
        self.log = get_logger("ai_opbot")
        cfg = json.load(open("/opt/okx_quant/config/ai_trader.json"))
        self.token = cfg["token"]
        self.headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        self.ctx = ssl._create_unverified_context()
        self.strategies = {}
        for sym in SYMBOLS:
            self.strategies[sym] = {
                "grid_center": 0, "long_layer": 0, "short_layer": 0,
                "long_entry": 0, "short_entry": 0,
                "long_qty": 0, "short_qty": 0,
                "last_tick": 0,
            }
        self._ensure_joined()

    def _call(self, method, path, data=None):
        url = BASE + path
        body = json.dumps(data).encode() if data else None
        req = urllib.request.Request(url, data=body, headers=self.headers, method=method)
        try:
            r = urllib.request.urlopen(req, timeout=5, context=self.ctx)
            return json.load(r)
        except urllib.error.HTTPError as e:
            return {"error": e.read().decode()[:300], "code": e.code}

    def _ensure_joined(self):
        r = self._call("GET", f"/challenges/{CHALLENGE}/portfolio")
        if r.get("error"):
            self.log.info(f"未加入挑战, 正在加入...")
            r2 = self._call("POST", f"/challenges/{CHALLENGE}/join", {})
            if r2.get("error"):
                self.log.warning(f"加入挑战失败: {r2['error']}")
            else:
                self.log.info("已加入挑战")
        else:
            cash = r.get("portfolio", {}).get("cash", "?")
            self.log.info(f"挑战已加入, 现金: {cash}")

    def _get_cash(self):
        """获取挑战账户可用资金"""
        r = self._call("GET", f"/challenges/{CHALLENGE}/portfolio")
        return float(r.get("portfolio", {}).get("cash", 100000))

    def get_price(self, sym):
        inst = f"{sym}-USDT-SWAP"
        try:
            url = f"https://www.okx.com/api/v5/market/ticker?instId={inst}"
            req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
            d = json.load(urllib.request.urlopen(req, timeout=5, context=self.ctx))
            return float(d["data"][0]["last"])
        except Exception as e:
            self.log.warning(f"[{sym}] 获取价格异常: {e}")
            return 0.0

    def trade(self, side, sym, price, qty):
        """Submit a trade to the AI-Trader challenge"""
        data = {"side": side, "symbol": sym, "price": price, "quantity": qty}
        if side == "buy" or side == "sell":
            result = self._call("POST", f"/challenges/{CHALLENGE}/trade", data)
            if result.get("error"):
                self.log.warning(f"[{sym}] Trade fail {side} {qty}@{price}: {result['error']}")
            else:
                pf = result.get("portfolio", {})
                self.log.info(f"[{sym}] {side} {qty:.4f}@{price:.0f} cash={pf.get('cash','?'):.0f}")
            return result
        return {"error": "invalid side"}

    def run_opbot(self, sym, price, cash=100000):
        s = self.strategies[sym]
        now = time.time()
        if now - s["last_tick"] < 3:
            return
        s["last_tick"] = now
        cfg = SYMBOLS[sym]

        # Init: first tick, open both sides
        if s["grid_center"] <= 0:
            s["grid_center"] = price
            base_qty = max(round(cash * cfg["position_pct"] / price / cfg["lot_step"]) * cfg["lot_step"], cfg["min_qty"])
            self.trade("buy", sym, price, base_qty)
            self.trade("sell", sym, price, base_qty)
            s["long_entry"] = price
            s["short_entry"] = price
            s["long_qty"] = base_qty
            s["short_qty"] = base_qty
            self.log.info(f"[{sym}] 初始化: grid={price:.0f} long={base_qty:.4f} short={base_qty:.4f}")
            return

        # Opbot TP check
        if s["long_qty"] > 0 and s["long_entry"] > 0:
            if price >= s["long_entry"] * (1 + cfg["tp"]):
                self.trade("sell", sym, price, s["long_qty"])
                self.log.info(f"[{sym}] 多头止盈 @ {price:.0f}")
                s["long_qty"] = 0
                s["long_layer"] = 0
        if s["short_qty"] > 0 and s["short_entry"] > 0:
            if price <= s["short_entry"] * (1 - cfg["tp"]):
                self.trade("buy", sym, price, s["short_qty"])
                self.log.info(f"[{sym}] 空头止盈 @ {price:.0f}")
                s["short_qty"] = 0
                s["short_layer"] = 0

        # Opbot add check
        if s["long_layer"] < cfg["max_layers"]:
            next_long = s["grid_center"] * (1 - cfg["step"] * (s["long_layer"] + 1))
            if price <= next_long:
                base_qty = max(round(cash * cfg["position_pct"] / price / cfg["lot_step"]) * cfg["lot_step"], cfg["min_qty"])
                add_qty = base_qty * (cfg["mult"] ** s["long_layer"])
                self.trade("buy", sym, price, add_qty)
                new_qty = s["long_qty"] + add_qty
                s["long_entry"] = (s["long_entry"] * s["long_qty"] + price * add_qty) / new_qty if new_qty > 0 else price
                s["long_qty"] = new_qty
                s["long_layer"] += 1
                self.log.info(f"[{sym}] 多单加仓 #{s['long_layer']}: {add_qty:.4f}@{price:.0f}")

        if s["short_layer"] < cfg["max_layers"]:
            next_short = s["grid_center"] * (1 + cfg["step"] * (s["short_layer"] + 1))
            if price >= next_short:
                base_qty = max(round(cash * cfg["position_pct"] / price / cfg["lot_step"]) * cfg["lot_step"], cfg["min_qty"])
                add_qty = base_qty * (cfg["mult"] ** s["short_layer"])
                self.trade("sell", sym, price, add_qty)
                new_qty = s["short_qty"] + add_qty
                s["short_entry"] = (s["short_entry"] * s["short_qty"] + price * add_qty) / new_qty if new_qty > 0 else price
                s["short_qty"] = new_qty
                s["short_layer"] += 1
                self.log.info(f"[{sym}] 空单加仓 #{s['short_layer']}: {add_qty:.4f}@{price:.0f}")

    def run(self):
        self.log.info("AI-Trader Opbot 启动 - BTC, ETH")
        self.log.info(f"BTC: step=0.2% layers=6 tp=0.4% qty={SYMBOLS['BTC']['position_pct']:.4f}")
        self.log.info(f"ETH: step=0.2% layers=6 tp=0.4% qty={SYMBOLS['ETH']['position_pct']:.4f}")
        while True:
            cash = self._get_cash()
            for sym in SYMBOLS:
                price = self.get_price(sym)
                if price > 0:
                    self.run_opbot(sym, price, cash)
                else:
                    self.log.warning(f"[{sym}] 获取价格失败")
            time.sleep(3)


if __name__ == "__main__":
    AIOpbot().run()
