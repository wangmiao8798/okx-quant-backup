import py_compile
path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    lines = f.readlines()
new_lines = []
skip_next = False
for line in lines:
    if "if self._long_grid_levels or self._short_grid_levels:" in line:
        skip_next = True
        continue
    if skip_next and "return" in line and "????" in line:
        skip_next = False
        continue
    new_lines.append(line)
lines = new_lines
for i, line in enumerate(lines):
    if "def _sync_orders" in line:
        for j in range(i, min(i+30, len(lines))):
            if lines[j].strip().startswith("except Exception") and "_e:" in lines[j]:
                refill = [
                    "        # Auto-refill grid orders\n",
                    "        non_tp = [o for o in orders if o.get(\"reduceOnly\") != \"true\"]\n",
                    "        target = min(self._max_adds, 2) * 2\n",
                    "        if len(non_tp) < target:\n",
                    "            self._place_initial_grid()\n",
                ]
                for k, rline in enumerate(refill):
                    lines.insert(j+k, rline)
                break
        break
with open(path, "w") as f:
    f.writelines(lines)
py_compile.compile(path, doraise=True)
print("OK")
