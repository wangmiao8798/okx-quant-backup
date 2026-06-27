import py_compile, sys

path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    lines = f.readlines()

# Find _sync_orders and insert refill before its except
in_sync_orders = False
insert_pos = None
for i, line in enumerate(lines):
    if "def _sync_orders" in line:
        in_sync_orders = True
    if in_sync_orders and line.strip() == "except Exception as _e:" and len(line) - len(line.lstrip()) == 8:
        insert_pos = i
        break

if insert_pos:
    refill = [
        "            # Auto-refill grid orders when some are filled\n",
        "            non_tp = [o for o in orders if o.get(\"reduceOnly\") != \"true\"]\n",
        "            target = min(self._max_adds, 2) * 2\n",
        "            if len(non_tp) < target:\n",
        "                self._place_initial_grid()\n",
        "\n",
    ]
    for k, rline in enumerate(refill):
        lines.insert(insert_pos + k, rline)
    with open(path, "w") as f:
        f.writelines(lines)
    py_compile.compile(path, doraise=True)
    print(f"OK - refill added at line {insert_pos+1}")
else:
    print("ERROR - except not found")
