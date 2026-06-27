import py_compile
path = "/opt/okx_quant/strategies/base.py"
with open(path) as f:
    lines = f.readlines()
for i, line in enumerate(lines):
    if line.strip() == "self.log = get_logger(name)":
        lines.insert(i+1, "        self._running = False\n")
        break
with open(path, "w") as f:
    f.writelines(lines)
py_compile.compile(path, doraise=True)
print("OK")
