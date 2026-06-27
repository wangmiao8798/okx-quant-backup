path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    lines = f.readlines()
method = [
    "    def _ensure_tp_orders(self):\n",
    "        now = time.time()\n",
    "        if now - getattr(self, '_last_tp_ensure', 0) < 60:\n",
    "            return\n",
    "        self._last_tp_ensure = now\n",
    "        self._init_existing_tp()\n",
    "\n",
]
for i, line in enumerate(lines):
    if line.strip() == "def _sync_positions(self):":
        lines[i:i] = method
        break
with open(path, "w") as f:
    f.writelines(lines)
import py_compile
py_compile.compile(path, doraise=True)
print("OK")
