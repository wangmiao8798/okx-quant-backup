import re

path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    content = f.read()

# Add _ensure_tp_orders method before _sync_positions
old = "    # ==================== ????(??????_place_next_layer) ===================="
new = """    def _ensure_tp_orders(self):
        """\xe5\xae\x9a\xe6\x9c\x9f\xe6\xa3\x80\xe6\x9f\xa5TP\xe5\x8d\x95\xe5\xae\x8c\xe6\x95\xb4\xe6\x80\xa7\xef\xbc\x8c\xe7\xbc\xba\xe5\xa4\xb1\xe5\x88\x99\xe8\x87\xaa\xe5\x8a\xa8\xe8\xa1\xa5\xe6\x8c\x82"""
        now = time.time()
        if now - getattr(self, "_last_tp_ensure", 0) < 60:
            return
        self._last_tp_ensure = now
        self._init_existing_tp()

    # ==================== ????(??????_place_next_layer) ===================="""

content = content.replace(old, new, 1)

# Add call to _ensure_tp_orders() in _sync_positions call area
# Find the line where _calibrate_layers is called and add after it
old2 = "        self._calibrate_layers()  # Opbot\xe5\xb1\x82\xe6\x95\xb0\xe6\xa0\xa1\xe5\x87\x86\n        self._check_funding_arb()"
new2 = "        self._calibrate_layers()  # Opbot\xe5\xb1\x82\xe6\x95\xb0\xe6\xa0\xa1\xe5\x87\x86\n        self._ensure_tp_orders()\n        self._check_funding_arb()"

if old2 in content:
    content = content.replace(old2, new2, 1)

with open(path) as f:
    print("Modified")

import py_compile
py_compile.compile(path, doraise=True)
print("SYNTAX OK")
