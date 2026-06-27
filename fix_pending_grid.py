import py_compile
path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    content = f.read()
# Change: only skip grid placement if there are non-TP (non-reduce-only) orders
old = "            if not orders:\n                self._place_initial_grid()\n                return"
new = "            # Only skip grid placement if there are non-TP orders\n            grid_orders = [o for o in orders if o.get(\"reduceOnly\") != \"true\"]\n            if not grid_orders:\n                self._place_initial_grid()\n                return"
content = content.replace(old, new)
with open(path, "w") as f:
    f.write(content)
py_compile.compile(path, doraise=True)
print("OK")
