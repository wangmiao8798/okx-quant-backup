path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    content = f.read()

# Disable wick filter: make it always return True  
old_wick = "    def _wick_check(self, side: str, price: float) -> bool:\n        """????: 3?????????????"""\n        now = time.time()\n        if self._wick_side == side and self._wick_px > 0:\n            px_diff = abs(price - self._wick_px) / max(price, 1e-8)\n            if px_diff < self._add_step * 0.5 and now - self._wick_ts < 3:\n                self.log.info(f"[????] {side} {price:.4f} ????, ??")\n                return False\n        self._wick_px = price\n        self._wick_ts = now\n        self._wick_side = side\n        return True"

new_wick = "    def _wick_check(self, side: str, price: float) -> bool:\n        """????: ??????????????+??????"""\n        return True"

if old_wick in content:
    content = content.replace(old_wick, new_wick)
    with open(path, "w") as f:
        f.write(content)
    print("WICK FILTER DISABLED")
    import py_compile
    py_compile.compile(path, doraise=True)
    print("SYNTAX OK")
else:
    print("OLD pattern not found")
    # Print current _wick_check for debugging
    lines = content.split("\n")
    for i, line in enumerate(lines[903:918], 904):
        print(f"  L{i}: {line}")
