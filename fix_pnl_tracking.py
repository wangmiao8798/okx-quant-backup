import py_compile

path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    content = f.read()

# Add _record_tp_transaction method before _close_side
new_method = """
    def _record_tp_transaction(self, side: str, entry: float, exit_px: float, qty: float, gross: float, fee: float, net: float):
        try:
            csv_path = "data/pnl_records.csv"
            header = "time,symbol,side,qty,entry,exit,gross,fee,net\\n"
            line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')},{self._symbol},{side},{qty:.4f},{entry:.4f},{exit_px:.4f},{gross:.4f},{fee:.4f},{net:.4f}\\n"
            os.makedirs("data", exist_ok=True)
            exists = os.path.exists(csv_path)
            with open(csv_path, "a") as f:
                if not exists:
                    f.write(header)
                f.write(line)
        except:
            pass

"""
old_marker = "    def _close_side(self, side: str) -> dict:"
content = content.replace(old_marker, new_method + old_marker, 1)

# Add record call in _close_side (before return)
old_close_end = "        self._clear_segments(side)\\n        self._save_pnl_data()\\n        return"
new_close_end = "        self._clear_segments(side)\\n        self._record_tp_transaction(side, pos.entry, price, pos.qty, gross, fee, net)\\n        self._save_pnl_data()\\n        return"
content = content.replace(old_close_end, new_close_end, 1)

# Add record call in _check_layered_tp (before return)
old_layered = "        return None\\n\\n    def _check_opbot_tp"
new_layered = """            self._record_tp_transaction(side, pos.entry, price, close_qty, gross, fee, net)
            return {"type":"layer_tp",...}
        return None

    def _check_opbot_tp"""
content = content.replace(old_layered, new_layered, 1)

with open(path, "w") as f:
    f.write(content)

py_compile.compile(path, doraise=True)
print("OK")
