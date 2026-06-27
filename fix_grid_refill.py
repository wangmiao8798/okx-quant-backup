import py_compile
path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    lines = f.readlines()
# Remove the guard line in _place_initial_grid
new_lines = []
guard_removed = False
for line in lines:
    if "if self._long_grid_levels or self._short_grid_levels:" in line:
        guard_removed = True
        continue  # skip this line
    new_lines.append(line)
# Add refill logic at end of _sync_orders try block
refill_code = [
    "        # Auto-refill grid orders when some are filled\n",
    "        non_tp = [o for o in orders if o.get(\"reduceOnly\") != \"true\"]\n",
    "        target = min(self._max_adds, 2) * 2\n",
    "        if len(non_tp) < target:\n",
    "            self._place_initial_grid()\n",
]
inserted = False
for i, line in enumerate(new_lines):
    if line.strip() == "except Exception as _e:" and "????" in new_lines[i-1]:
        for j, rline in enumerate(refill_code):
            new_lines.insert(i+j, rline)
        inserted = True
        break
with open(path, "w") as f:
    f.writelines(new_lines)
py_compile.compile(path, doraise=True)
print(f"OK guard_removed={guard_removed} refill_inserted={inserted}")
