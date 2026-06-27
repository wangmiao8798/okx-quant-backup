import sys, json, subprocess, time

def get_candles(symbol, pages=3):
    all_c = []
    before = "
    for _ in range(pages):
        url = fhttps://www.okx.com/api/v5/market/candles?instId={symbol}&bar=5m&limit=300
        if before:
            url += f&after={before}
        try:
            r = subprocess.run([curl,-s,--max-time,10,url],capture_output=True,text=True,timeout=15)
            d = json.loads(r.stdout)
            data = d.get(data,[])
            if not data: break
            all_c.extend(data)
            before = data[-1][0]
        except:
            break
    candles = []
    for c in reversed(all_c):
        candles.append({ts:int(c[0]),o:float(c[1]),h:float(c[2]),l:float(c[3]),c:float(c[4]),vol:float(c[5])})
    return candles

def bt(symbol, step, ml=5, tp_r=0.02, mult=1.3, pages=3):
    candles = get_candles(symbol, pages)
    if not candles: return None
    eq = 215.0; lev = 3; base = 50.0
    center = 0.0; ll = 0; sl = 0; lq = 0.0; sq = 0.0; le = 0.0; se = 0.0
    pnl = 0.0; fees = 0.0; peak = eq; mdd = 0.0
    trades = 0; wins = 0
    for c in candles:
        px = c[c]
        if center <= 0:
            center = px
            q = round(base * lev / px / 0.001) * 0.001
            lq = q; sq = q; le = px; se = px
            continue
        if lq > 1e-6 and px >= le * (1 + tp_r):
            n = lq * (px - le) - lq * px * 0.0005; pnl += n; fees += lq * px * 0.0005; trades += 1
            if n > 0: wins += 1; lq = 0; ll = 0
        if sq > 1e-6 and px <= se * (1 - tp_r):
            n = sq * (se - px) - sq * px * 0.0005; pnl += n; fees += sq * px * 0.0005; trades += 1
            if n > 0: wins += 1; sq = 0; sl = 0
        if ll < ml:
            tr = center * (1 - step * (ll + 1))
            if px <= tr:
                aq = round(base * lev * (mult ** ll) / px / 0.001) * 0.001
                lq += aq; le = ((le*(lq-aq))+(px*aq))/lq if lq>0 else px; ll+=1; fees+=aq*px*0.0005
        if sl < ml:
            tr = center * (1 + step * (sl + 1))
            if px >= tr:
                aq = round(base * lev * (mult ** sl) / px / 0.001) * 0.001
                sq += aq; se = ((se*(sq-aq))+(px*aq))/sq if sq>0 else px; sl+=1; fees+=aq*px*0.0005
        upnl = lq*(px-le)+sq*(se-px); eq_n = eq+pnl-fees+upnl; peak = max(peak,eq_n)
        mdd = max(mdd,(peak-eq_n)/peak*100)
    days = len(candles)*5/1440; net = pnl-fees; wr = wins/max(trades,1)*100
    ret = net/eq*100; annual = ret/max(days,0.1)*365
    return {days:days,net:net,ret:ret,annual:annual,trades:trades,wr:wr,dd:mdd,fees:fees,lq:lq,sq:sq}

params = [
    (CRV-USDT-SWAP, 0.02, 5, 0.02),
    (CRV-USDT-SWAP, 0.01, 8, 0.02),
    (BTC-USDT-SWAP, 0.005, 8, 0.01),
    (ETH-USDT-SWAP, 0.005, 8, 0.01),
]
for sym, step, ml, tp in params:
    r = bt(sym, step, ml, tp, pages=5)
    if r:
        print(f\n{sym} step={step} layers={ml} tp={tp})
        print(f {r[ days]:.0f}d PnL:${r[net]:.2f}({r[ret]:+.2f}%) Ann:{r[annual]:+.0f}%)
        print(f Trades:{r[trades]} WR:{r[wr]:.0f}% DD:{r[dd]:.1f}% Fees:${r[fees]:.2f})
    else:
        print(f\n{sym}: No data)
PYEOF
timeout 60 /opt/okx_quant/venv/bin/python3 /opt/okx_quant/bt2.py
