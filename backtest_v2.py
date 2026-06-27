#!/usr/bin/env python3
"""Opbot Grid 快速回测 - 基于OKX公开K线"""
import sys, json, time, ssl, urllib.request

TAKER = 0.0005
CTX = ssl._create_unverified_context()

def fetch_candles(symbol, limit=300):
    url = f"https://www.okx.com/api/v5/market/candles?instId={symbol}&bar=5m&limit={limit}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
r = urllib.request.urlopen(req, timeout=10, context=CTX)
        d = json.load(r)
        data = d.get("data", [])
        candles = []
        for c in reversed(data):
            candles.append({"ts":int(c[0]),"o":float(c[1]),"h":float(c[2]),"l":float(c[3]),"c":float(c[4]),"vol":float(c[5])})
        return candles
    except Exception as e:
        print(f"API error: {e}")
        return []

def run(symbol, max_candles=300):
    candles = fetch_candles(symbol, max_candles)
    if not candles:
        print("No data from OKX API")
        return
    eq = 215.0; lev = 3; base = 50.0
    step = 0.02; mult = 1.3; ml = 5; tp_r = 0.02
    center = 0.0; ll = 0; sl = 0; lq = 0.0; sq = 0.0; le = 0.0; se = 0.0
    pnl = 0.0; fees = 0.0; peak = eq; mdd = 0.0
    trades = 0; wins = 0
    eq_curve = []
    print(f"Backtest: {symbol} | {len(candles)} candles @ 5m")
    for i, c in enumerate(candles):
        px = c["c"]
        if center <= 0:
            center = px
            q = round(base * lev / px / 0.001) * 0.001
            lq = q; sq = q; le = px; se = px
            eq_curve.append(eq)
            continue
        # TP
        for side in ["long","short"]:
            hit = False
            if side == "long" and lq > 1e-6 and px >= le * (1 + tp_r):
                gross = lq * (px - le); fee = lq * px * TAKER; net = gross - fee
                pnl += net; fees += fee; trades += 1
                if net > 0: wins += 1
                lq = 0; ll = 0; hit = True
            elif side == "short" and sq > 1e-6 and px <= se * (1 - tp_r):
                gross = sq * (se - px); fee = sq * px * TAKER; net = gross - fee
                pnl += net; fees += fee; trades += 1
                if net > 0: wins += 1
                sq = 0; sl = 0; hit = True
        # Add
        if ll < ml:
            tr = center * (1 - step * (ll + 1))
            if px <= tr:
                aq = round(base * lev * (mult ** ll) / px / 0.001) * 0.001
                lq += aq; le = ((le * (lq - aq)) + (px * aq)) / lq if lq > 0 else px
                ll += 1; fees += aq * px * TAKER
        if sl < ml:
            tr = center * (1 + step * (sl + 1))
            if px >= tr:
                aq = round(base * lev * (mult ** sl) / px / 0.001) * 0.001
                sq += aq; se = ((se * (sq - aq)) + (px * aq)) / sq if sq > 0 else px
                sl += 1; fees += aq * px * TAKER
        upnl = lq * (px - le) + sq * (se - px)
        eq_n = eq + pnl - fees + upnl
        peak = max(peak, eq_n)
        mdd = max(mdd, (peak - eq_n) / peak * 100)
        eq_curve.append(eq_n)
    days = len(candles) * 5 / 1440
    net = pnl - fees
    wr = wins / max(trades, 1) * 100
    ret = net / eq * 100
    annual = ret / max(days, 0.1) * 365
    print(f"\n{'='*58}")
    print(f"  Opbot Grid Backtest: {symbol}")
    print(f"  Period: {days:.2f}d ({len(candles)}x5m)  Step:{step} Layers:{ml} Mult:{mult} TP:{tp_r}")
    print(f"{'='*58}")
    print(f"  Start: ${eq:.2f}  End: ${eq+net:.2f}  Profit: ${net:.2f} ({ret:+.2f}%)")
    print(f"  Annualized: {annual:+.1f}%  Trades: {trades}  WinRate: {wr:.0f}%")
    print(f"  MaxDD: {mdd:.2f}%  Fees: ${fees:.2f}  Final: L={lq:.3f} S={sq:.3f}")
    print(f"{'='*58}\n")

if __name__ == "__main__":
    sym = sys.argv[1] if len(sys.argv) > 1 else "CRV-USDT-SWAP"
    lim = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    run(sym, lim)