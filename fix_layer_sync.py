import py_compile

path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    content = f.read()

# Add layer counter update in _sync_positions for long side
old_long = "                        self._long.qty = qty; self._long.entry = entry; self._long.cost = abs(qty * entry / max(1, self._cur_lev))\n                        if diff > 0: self._long.adds += 1"
new_long = "                        self._long.qty = qty; self._long.entry = entry; self._long.cost = abs(qty * entry / max(1, self._cur_lev))\n                        if diff > 0: self._long.adds += 1\n                        self._long_layer = self._estimate_adds(qty, entry)"

if old_long in content:
    content = content.replace(old_long, new_long)
    print("Long fixed")

# Add layer counter update for short side
old_short = "                        self._short.qty = qty; self._short.entry = entry; self._short.cost = abs(qty * entry / max(1, self._cur_lev))\n                        if diff > 0: self._short.adds += 1"
new_short = "                        self._short.qty = qty; self._short.entry = entry; self._short.cost = abs(qty * entry / max(1, self._cur_lev))\n                        if diff > 0: self._short.adds += 1\n                        self._short_layer = self._estimate_adds(abs(qty), entry)"

if old_short in content:
    content = content.replace(old_short, new_short)
    print("Short fixed")

with open(path, "w") as f:
    f.write(content)

py_compile.compile(path, doraise=True)
print("OK")
