import py_compile
path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    content = f.read()
content = content.replace("self._drift_threshold = 0.03", "self._drift_threshold = 0.015")
with open(path, "w") as f:
    f.write(content)
py_compile.compile(path, doraise=True)
print("OK")
