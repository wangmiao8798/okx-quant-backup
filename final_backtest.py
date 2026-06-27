#!/usr/bin/env python3
"""最终配置回测 - 保存结果到 data/backtest_result.json"""
import sys, json, subprocess, time, os

TAKER = 0.0005
RESULT_FILE = "data/backtest_result.json"

def get_candles(symbol, pages=1):
    """使用curl获取K线数据"""
    all_c = []
    after = ""
    for _ in range(pages):
        url = f"https://www.okx.com/api/v5/market/history-candles?instId={symbol}&bar=5m&limit=300"
        if after:
            url += f"&after={after}"
        try:
            r = subprocess.run(["curl","-s","--max-time","10",url],capture_output=True,text=True,timeout=15)
            d = json.loads(r.stdout)
            data = d.get("data",[])
            if not data: break
            all_c.extend(data)
            after = data[-1][0]
        except:
            break
    candles = []
    for c in reversed(all_c):
        candles.append({"ts":int(c[0]),"o":float(c[1]),"h":float(c[2]),"l":float(c[3]),"c":float(c[4]),"vol":float(c[5])})
    return candles

def run_bt(symbol, step, layers, mult, tp, base, lev=3, pages=3):
    """单次回测, 返回结果dict"""
    candles = get_candles(symbol, pages)
    if not candles: return None
    eq = 215.0
    center = 0.0; ll = 0; sl = 0; lq = 0.0; sq = 0.0; le = 0.0; se = 0.0
    pnl = 0.0; fees = 0.0; peak = eq; mdd = 0.0
    trades = 0; wins = 0
    daily_pnl = {}
    for c in candles:
        px = c["c"]
        day_key = time.strftime("%Y-%m-%d", time.localtime(c["ts"]/1000))
        if center <= 0:
            center = px
            q = round(base * lev / px / 0.001) * 0.001
            lq = q; sq = q; le = px; se = px
            if day_key not in daily_pnl: daily_pnl[day_key] = 0
            continue
        # TP
        if lq > 1e-6 and px >= le * (1 + tp):
            n = lq*(px-le) - lq*px*TAKER; pnl += n; fees += lq*px*TAKER; trades += 1
            if n > 0: wins += 1; lq = 0; ll = 0
            if day_key in daily_pnl: daily_pnl[day_key] += n
            else: daily_pnl[day_key] = n
        if sq > 1e-6 and px <= se * (1 - tp):
            n = sq*(se-px) - sq*px*TAKER; pnl += n; fees += sq*px*TAKER; trades += 1
            if n > 0: wins += 1; sq = 0; sl = 0
            if day_key in daily_pnl: daily_pnl[day_key] += n
            else: daily_pnl[day_key] = n
        # Add
        if ll < layers:
            tr = center * (1 - step * (ll + 1))
            if px <= tr:
                aq = round(base * lev * (mult ** ll) / px / 0.001) * 0.001
                lq += aq; le = ((le*(lq-aq))+(px*aq))/lq if lq>0 else px; ll+=1; fees+=aq*px*TAKER
        if sl < layers:
            tr = center * (1 + step * (sl + 1))
            if px >= tr:
                aq = round(base * lev * (mult ** sl) / px / 0.001) * 0.001
                sq += aq; se = ((se*(sq-aq))+(px*aq))/sq if sq>0 else px; sl+=1; fees+=aq*px*TAKER
        upnl = lq*(px-le)+sq*(se-px); eq_n = eq+pnl-fees+upnl; peak = max(peak,eq_n)
        mdd = max(mdd,(peak-eq_n)/peak*100)
        if day_key not in daily_pnl: daily_pnl[day_key] = 0
    days = len(candles)*5/1440; net = pnl-fees; wr = wins/max(trades,1)*100
    ret = net/eq*100; ann = ret/max(days,0.1)*365
    return {"symbol":symbol,"days":round(days,1),"candles":len(candles),
            "step":step,"layers":layers,"mult":mult,"tp":tp,"base":base,"lev":lev,
            "net_pnl":round(net,2),"return_pct":round(ret,2),"annual_pct":round(ann,1),
            "trades":trades,"win_rate":round(wr,1),"max_dd":round(mdd,2),
            "fees":round(fees,4),"final_long":round(lq,3),"final_short":round(sq,3),
            "final_long_entry":round(le,4),"final_short_entry":round(se,4)}

def main():
    results = []
    # 最终配置 + 对比
    configs = [
        ("CRV-USDT-SWAP", 0.008, 6, 1.25, 0.016, 10, 3),  # 新配置
        ("CRV-USDT-SWAP", 0.003, 6, 1.25, 0.0065, 5, 3), # 旧配置
        ("CRV-USDT-SWAP", 0.005, 6, 1.25, 0.01, 8, 3),   # 中间值
        ("BTC-USDT-SWAP", 0.005, 6, 1.25, 0.01, 10, 3),  # BTC新配置
        ("ETH-USDT-SWAP", 0.005, 6, 1.25, 0.01, 10, 3),  # ETH新配置
    ]
    for sym, step, layers, mult, tp, base, lev in configs:
        r = run_bt(sym, step, layers, mult, tp, base, lev, pages=30)
        if r:
            results.append(r)
            print(f"\n{r['symbol']} step={step} layers={layers} tp={tp} base={base}")
            print(f"  {r['days']}d  PnL:${r['net_pnl']} ({r['return_pct']:+.2f}%)  Ann:{r['annual_pct']:+.0f}%")
            print(f"  Trades:{r['trades']}  WR:{r['win_rate']}%  DD:{r['max_dd']}%  Fees:${r['fees']}")
            print(f"  Final:L={r['final_long']}@{r['final_long_entry']} S={r['final_short']}@{r['final_short_entry']}")
    # 保存
    os.makedirs("data", exist_ok=True)
    with open(RESULT_FILE, "w") as f:
        json.dump({"timestamp":time.strftime("%Y-%m-%d %H:%M:%S"),"results":results}, f, indent=2)
    print(f"\n结果已保存: {RESULT_FILE}")

if __name__ == "__main__":
    main()