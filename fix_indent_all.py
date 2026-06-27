import py_compile
path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    lines = f.readlines()
fixed = 0
for i in range(len(lines)):
    l = lines[i]
    stripped = l.lstrip()
    if not stripped or stripped.startswith("#"):
        continue
    indent = len(l) - len(stripped)
    # Inside the _calibrate_layers method, lines with 24 spaces should be 20
    if indent == 24 and i < 870:
        lines[i] = " " * 20 + stripped
        print(f"Fixed line {i+1}: {stripped.rstrip()}")
        fixed += 1
with open(path, "w") as f:
    f.writelines(lines)
print(f"Total fixes: {fixed}")
py_compile.compile(path, doraise=True)
print("Syntax OK!")
