#!/usr/bin/env python3
"""Opbot Grid 策略回测 - 基于OKX历史K线数据"""
import sys, json, time, math
sys.path.insert(0, "/opt/okx_quant")

TAKER = 0.0005

def backtest(symbol="CRV-USDT-SWAP", days=90):
    """获取历史5mK线+模拟网格"""
    # 通过OKX API获取K线
    import ssl, urllib.request
    ctx = ssl._create_unverified_context()
    all_candles = []
    after = ""
    limit = 300
    end = int(time.time() * 1000)
    start = end - days * 86400 * 1000
    bs_url = "https://www.okx.com/api/v5/market/history-candles"
    while after != "0":
        url = f"{bs_url}?instId={symbol}&bar=5m&limit={limit}"
        if after:
            url += f"&after={after}"
        try:
            r = urllib.request.urlopen(url, timeout=10, context=ctx)
            d = json.load(r)
            data = d.get("data", [])
            if not data:
                break
            all_candles.extend(data)
            after = data[-1][0]
            if len(data) < limit:
                break
        except:
            break
    if not all_candles:
        # 用较短的公开K线接口
        url = f"https://www.okx.com/api/v5/market/candles?instId={symbol}&bar=5m&limit={min(300, days*288)}"
        try:
            r = urllib.request.urlopen(url, timeout=10, context=ctx)
            d = json.load(r)
            all_candles = d.get("data", [])
        except:
            pass
    if not all_candles:
        print("无法获取K线数据")
        return {}
    print(f"获取到 {len(all_candles)} 根5mK线")
    candles = []
    for c in reversed(all_candles):
        candles.append({
            "ts": int(c[0]),
            "o": float(c[1]), "h": float(c[2]),
            "l": float(c[3]), "c": float(c[4]),
            "vol": float(c[5])
        })
    # 回测参数
    equity = 215.0
    lev = 3
    base_pos = 50.0
    step = 0.02
    mult = 1.3
    max_layers = 5
    tp = 0.02
    center = 0.0
    ll = 0; sl = 0
    lq = 0.0; sq = 0.0
    le = 0.0; se = 0.0
    pnl = 0.0; fees = 0.0
    peak = equity
    dd = 0.0
    trades = 0; wins = 0
    eq_curve = []
    for i, cdl in enumerate(candles):
        px = cdl["c"]
        if center <= 0:
            center = px
            q = round(base_pos * lev / px / 0.001) * 0.001
            lq = q; sq = q
            le = px; se = px
            eq_curve.append(equity)
            continue
        # TP
        if lq > 1e-6 and px >= le * (1 + tp):
            gross = lq * (px - le)
            fee = lq * px * TAKER
            net = gross - fee
            pnl += net; fees += fee
            trades += 1
            if net > 0: wins += 1
            lq = 0; ll = 0
        if sq > 1e-6 and px <= se * (1 - tp):
            gross = sq * (se - px)
            fee = sq * px * TAKER
            net = gross - fee
            pnl += net; fees += fee
            trades += 1
            if net > 0: wins += 1
            sq = 0; sl = 0
        # Add
        if ll < max_layers:
            trig = center * (1 - step * (ll + 1))
            if px <= trig:
                aq = round(base_pos * lev * (mult ** ll) / px / 0.001) * 0.001
                lq += aq; le = ((le * (lq - aq)) + (px * aq)) / lq if lq > 0 else px
                ll += 1; fees += aq * px * TAKER
        if sl < max_layers:
            trig = center * (1 + step * (sl + 1))
            if px >= trig:
                aq = round(base_pos * lev * (mult ** sl) / px / 0.001) * 0.001
                sq += aq; se = ((se * (sq - aq)) + (px * aq)) / sq if sq > 0 else px
                sl += 1; fees += aq * px * TAKER
        upnl = lq * (px - le) + sq * (se - px)
        eq_now = equity + pnl - fees + upnl
        peak = max(peak, eq_now)
        dd = max(dd, (peak - eq_now) / peak * 100)
        eq_curve.append(eq_now)
    days_run = len(candles) * 5 / 1440
    net_pnl = pnl - fees
    wr = wins / max(trades, 1) * 100
    ret = net_pnl / equity * 100
    annual_ret = ret / max(days_run, 1) * 365 if days_run > 0 else 0
    print(f"\n{'='*55}")
    print(f"  Opbot 网格策略回测报告")
    print(f"  交易对: {symbol}")
    print(f"  回测区间: {days_run:.1f} 天 ({len(candles)} 根5mK线)")
    print(f"{'='*55}")
    print(f"  初始资金:   ${equity:.2f}")
    print(f"  最终资金:   ${equity + net_pnl:.2f}")
    print(f"  净利润:     ${net_pnl:.2f} ({ret:+.2f}%)")
    print(f"  年化收益:   {annual_ret:+.1f}%")
    print(f"  交易次数:   {trades}")
    print(f"  胜率:       {wr:.1f}%")
    print(f"  最大回撤:   {dd:.2f}%")
    print(f"  手续费:     ${fees:.2f}")
    print(f"  Sharpe:     {ret / max(dd, 0.01):.2f}")
    print(f"  最终持仓:   多{lq:.3f} 空{sq:.3f}")
    print(f"{'='*55}")
    # 月度分解
    print(f"\n  月度分解:")
    monthly = {}
    for cdl in candles:
        t = time.localtime(cdl["ts"] / 1000)
        mk = f"{t.tm_year}-{t.tm_mon:02d}"
        if mk not in monthly:
            monthly[mk] = {"p": cdl["c"], "count": 0}
        monthly[mk]["count"] += 1
    for mk in sorted(monthly.keys()):
        print(f"    {mk}: {monthly[mk]['count']} candles")
    return {"pnl": net_pnl, "ret": ret, "dd": dd, "trades": trades, "wr": wr}

if __name__ == "__main__":
    sym = sys.argv[1] if len(sys.argv) > 1 else "CRV-USDT-SWAP"
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 90
    backtest(sym, days)