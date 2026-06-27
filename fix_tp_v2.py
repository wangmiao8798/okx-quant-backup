import py_compile
path = "/opt/okx_quant/strategies/futures_hedge.py"
lines = open(path).readlines()
# Insert _ensure_tp_orders method before _sync_positions (around line 1169)
new_method = [
    "    def _ensure_tp_orders(self):\n",
    "        now = time.time()\n",
    "        if now - getattr(self, '_last_tp_ensure', 0) < 60:\n",
    "            return\n",
    "        self._last_tp_ensure = now\n",
    "        self._init_existing_tp()\n",
    "\n",
]
# Find the insert location
insert_at = None
for i, line in enumerate(lines):
    if line.strip().startswith("# =") and "??" in line:
        insert_at = i
        break
if insert_at:
    lines[insert_at:insert_at] = new_method
# Add call after _calibrate_layers (line moved due to insert)
for i, line in enumerate(lines):
    if "self._calibrate_layers()" in line and "_ensure" not in line:
        lines.insert(i+1, "        self._ensure_tp_orders()\n")
        break
open(path, "w").writelines(lines)
py_compile.compile(path, doraise=True)
print("OK")
