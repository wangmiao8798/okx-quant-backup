#!/usr/bin/env python3
import sys, os, json, time
sys.path.insert(0, "/opt/okx_quant")
os.chdir("/opt/okx_quant")
from final_backtest import run_bt

# FARTCOIN Opbot极速版推荐参数
# 中小币种步长0.3%, 但FARTCOIN波动大→用0.5%
# 止盈≥2倍步长: 0.5%×2=1%, 加滑点→1.2%
configs = [
    ("step=0.5% tp=1.2%", 0.005, 4, 1.3, 0.012, 5, 2),
    ("step=0.8% tp=1.6%", 0.008, 4, 1.3, 0.016, 5, 2),
    ("step=0.3% tp=0.7%", 0.003, 4, 1.3, 0.007, 3, 2),
]
for label, step, layers, mult, tp, base, lev in configs:
    r = run_bt("FARTCOIN-USDT-SWAP", step, layers, mult, tp, base, lev, pages=30)
    if r:
        print(f"\n{'='*55}")
        print(f"  FARTCOIN | {label}")
        print(f"  区间:{r['days']}d  PnL:${r['net_pnl']}({r['return_pct']:+.2f}%)")
        print(f"  交易:{r['trades']}  WR:{r['win_rate']}%  DD:{r['max_dd']:.2f}%")
        print(f"  终仓:L={r['final_long']}@{r['final_long_entry']} S={r['final_short']}")
    else:
        print(f"\n  FARTCOIN {label}: 无数据")

# 保存最佳结果
results = []
for label, step, layers, mult, tp, base, lev in configs:
    r = run_bt("FARTCOIN-USDT-SWAP", step, layers, mult, tp, base, lev, pages=30)
    if r:
        results.append({"label":label,"step":step,"tp":tp,**r})
if results:
    best = max(results, key=lambda x: x["return_pct"])
    print(f"\n  ✅ 最优: {best['label']}  PnL:{best['return_pct']:+.2f}%")
    best_file = "data/fartcoin_config.json"
    os.makedirs("data", exist_ok=True)
    with open(best_file,"w") as f:
        json.dump({"timestamp":time.strftime("%Y-%m-%d %H:%M:%S"),"results":results,"best":best["label"]}, f, indent=2)
    print(f"  已保存: {best_file}")