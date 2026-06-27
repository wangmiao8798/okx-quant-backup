path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path, "r") as f:
    lines = f.readlines()

start = None
for i, line in enumerate(lines):
    if "def _wick_check" in line:
        start = i
        break

if start is not None:
    # Find end of function (next def or end of file)
    end = start + 1
    while end < len(lines) and not lines[end].startswith("    def ") and not lines[end].startswith("class "):
        end += 1
    # Replace with simple version
    new_func = [
        "    def _wick_check(self, side: str, price: float) -> bool:\n",
        "        return True\n",
    ]
    lines[start:end] = new_func
    with open(path, "w") as f:
        f.writelines(lines)
    import py_compile
    py_compile.compile(path, doraise=True)
    print("OK: disabled wick filter")
else:
    print("ERROR: _wick_check not found")
