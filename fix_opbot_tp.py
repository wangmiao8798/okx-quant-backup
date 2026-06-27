path = "/opt/okx_quant/strategies/futures_hedge.py"
lines = open(path).readlines()
for i, line in enumerate(lines):
    if "action = self._check_tp(pnl_rate, price)" in line:
        lines.insert(i, "        # Opbot single-side TP (independent of total PnL)\n")
        lines.insert(i+1, "        tp_action = self._check_opbot_tp(price)\n")
        lines.insert(i+2, "        if tp_action:\n")
        lines.insert(i+3, "            return tp_action\n")
        open(path, "w").writelines(lines)
        import py_compile
        py_compile.compile(path, doraise=True)
        print("OK")
        break
