#!/usr/bin/env python3
import sys, os, json, time
sys.path.insert(0, "/opt/okx_quant")
os.chdir("/opt/okx_quant")
from final_backtest import run_bt

# FARTCOIN config - memecoin params
r = run_bt("FARTCOIN-USDT-SWAP", 0.02, 5, 1.3, 0.04, 5, 2, pages=30)
if r:
    print(f"\n{'='*55}")
    print(f"  FARTCOIN-USDT-SWAP 回测结果")
    print(f"{'='*55}")
    print(f"  步长: 2%  层数: 5  倍率: 1.3  止盈: 4%")
    print(f"  底仓: $5  杠杆: 2x")
    print(f"  区间: {r['days']}天 ({r['candles']}根5mK线)")
    print(f"  PnL: ${r['net_pnl']} ({r['return_pct']:+.2f}%)  年化: {r['annual_pct']:+.0f}%")
    print(f"  交易: {r['trades']}笔  胜率: {r['win_rate']}%  DD: {r['max_dd']}%")
    print(f"  手续费: ${r['fees']}")
    print(f"  终仓: 多{r['final_long']}@{r['final_long_entry']} 空{r['final_short']}@{r['final_short_entry']}")
    print(f"{'='*55}")
else:
    print("回测失败: 无法获取K线数据")

# 保存结果
if r:
    result_file = "data/fartcoin_backtest.json"
    os.makedirs("data", exist_ok=True)
    with open(result_file, "w") as f:
        json.dump({"timestamp":time.strftime("%Y-%m-%d %H:%M:%S"),"result":r}, f, indent=2)
    print(f"结果已保存: {result_file}")