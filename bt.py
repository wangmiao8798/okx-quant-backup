#!/usr/bin/env python3
"""Opbot Grid 快速回测 - 基于OKX公开K线(使用curl避免User-Agent问题)"""
import sys, json, subprocess, urllib.request, ssl

TAKER = 0.0005

def fetch(symbol, limit=300):
    url = f"https://www.okx.com/api/v5/market/candles?instId={symbol}&bar=5m&limit={limit}"
    try:
        r = subprocess.run(["curl", "-s", "--max-time", "10", url], capture_output=True, text=True, timeout=15)
        if r.returncode != 0: return []
        d = json.loads(r.stdout)
        data = d.get("data", [])
        candles = []
        for c in reversed(data):
            candles.append({"ts":int(c[0]),"o":float(c[1]),"h":float(c[2]),"l":float(c[3]),"c":float(c[4]),"vol":float(c[5])})
        return candles
    except:
        return []

def run(symbol, max_candles=300):
    candles = fetch(symbol, max_candles)
    if not candles:
        print(f"No data for {symbol}")
        return
    eq = 215.0; lev = 3; base = 50.0
    step = 0.02; mult = 1.3; ml = 5; tp_r = 0.02
    center = 0.0; ll = 0; sl = 0; lq = 0.0; sq = 0.0; le = 0.0; se = 0.0
    pnl = 0.0; fees = 0.0; peak = eq; mdd = 0.0
    trades = 0; wins = 0
    print(f"Backtest: {symbol} | {len(candles)} candles @ 5m")
    for c in candles:
        px = c["c"]
        if center <= 0:
            center = px
            q = round(base * lev / px / 0.001) * 0.001
            lq = q; sq = q; le = px; se = px
            continue
        # TP
        if lq > 1e-6 and px >= le * (1 + tp_r):
            g = lq * (px - le); f = lq * px * TAKER; n = g - f
            pnl += n; fees += f; trades += 1
            if n > 0: wins += 1
            lq = 0; ll = 0
        if sq > 1e-6 and px <= se * (1 - tp_r):
            g = sq * (se - px); f = sq * px * TAKER; n = g - f
            pnl += n; fees += f; trades += 1
            if n > 0: wins += 1
            sq = 0; sl = 0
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
    days = len(candles) * 5 / 1440
    net = pnl - fees
    wr = wins / max(trades, 1) * 100
    ret = net / eq * 100
    annual = ret / max(days, 0.1) * 365
    print(f"\n{'='*58}")
    print(f"  {symbol}  |  Step:{step}  Layers:{ml}  TP:{tp_r}")
    print(f"  Period:{days:.1f}d  Start:${eq:.1f}  End:${eq+net:.1f}")
    print(f"  PnL:${net:.2f} ({ret:+.2f}%)  Annual:{annual:+.1f}%")
    print(f"  Trades:{trades}  WR:{wr:.0f}%  MaxDD:{mdd:.1f}%  Fees:${fees:.2f}")
    print(f"  Final:L={lq:.3f}  S={sq:.3f}")
    print(f"{'='*58}\n")
    return {"pnl":net,"ret":ret,"dd":mdd,"trades":trades,"wr":wr}

if __name__ == "__main__":
    sym = sys.argv[1] if len(sys.argv) > 1 else "CRV-USDT-SWAP"
    lim = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    run(sym, lim)