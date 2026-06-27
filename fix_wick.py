import re, os

path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    content = f.read()

# Fix line 691: wick filter side selection
old = 'if not self._wick_check("long" if self._long_layer < self._max_adds else "short", price):'
new = 'if self._grid_center_price > 0 and not self._wick_check("long" if price < self._grid_center_price else "short", price):'

if old in content:
    content = content.replace(old, new)
    with open(path, "w") as f:
        f.write(content)
    print("FIX APPLIED")
    # Verify
    import py_compile
    py_compile.compile(path, doraise=True)
    print("SYNTAX OK")
else:
    print("OLD pattern not found, checking current...")
    for i, line in enumerate(content.split("\n")[688:694], 689):
        print(f"  L{i}: {line}")
