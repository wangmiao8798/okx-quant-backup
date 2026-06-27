import os, py_compile, sys

path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    content = f.read()

fixes = []

# 1. drift threshold: 0.03 -> 0.015
if "self._drift_threshold = 0.03" in content:
    content = content.replace("self._drift_threshold = 0.03", "self._drift_threshold = 0.015")
    fixes.append("drift")

# 2. sync_pending_orders: separate TP from grid orders
old_pending = "            if not orders:\n                self._place_initial_grid()\n                return"
new_pending = "            grid_orders = [o for o in orders if o.get(\"reduceOnly\") != \"true\"]\n            if not grid_orders:\n                self._place_initial_grid()\n                return"
if old_pending in content:
    content = content.replace(old_pending, new_pending)
    fixes.append("pending_grid")

# 3. sync_exchange_state: add _init_existing_tp call
old_sync = "            self._sync_pending_orders()\n            self._init_existing_tp()  "
if old_sync not in content:
    old_sync_simple = "            self._sync_pending_orders()"
    new_sync = old_sync_simple + "\n            self._init_existing_tp()"
    if old_sync_simple in content:
        content = content.replace(old_sync_simple, new_sync)
        fixes.append("init_tp")

# 4. on_tick: add tp_action before _check_tp
old_tick = "        action = self._check_tp(pnl_rate, price)"
new_tick = "        tp_action = self._check_opbot_tp(price)\n        if tp_action:\n            return tp_action\n        action = self._check_tp(pnl_rate, price)"
if "tp_action = self._check_opbot_tp(price)" not in content:
    content = content.replace(old_tick, new_tick)
    fixes.append("optp")

# 5. _ensure_tp_orders method and call
if "def _ensure_tp_orders" not in content:
    method_code = '''
    def _ensure_tp_orders(self):
        now = time.time()
        if now - getattr(self, "_last_tp_ensure", 0) < 60:
            return
        self._last_tp_ensure = now
        self._init_existing_tp()

'''
    old_marker = "    def _sync_positions(self):"
    content = content.replace(old_marker, method_code + old_marker)
    fixes.append("ensure_method")
    
    # Add call in calib area
    if "self._ensure_tp_orders()" not in content:
        old_cl = "        self._calibrate_layers()"
        new_cl = old_cl + "\n        self._ensure_tp_orders()"
        content = content.replace(old_cl, new_cl)
        fixes.append("ensure_call")

# 6. sync_orders: add grid refill (at correct indent)
if "Auto-refill grid orders" not in content:
    old_sync_orders_end = "            except Exception as _e:\n                self.log.warning"
    # careful - need to find the correct location
    refill_code = '''
            # Auto-refill grid orders
            non_tp = [o for o in orders if o.get("reduceOnly") != "true"]
            target = min(self._max_adds, 2) * 2
            if len(non_tp) < target:
                self._place_initial_grid()
'''[1:]
    # Find the last self.log.info in _sync_orders and insert after
    target_marker = "                    self.log.info(f\"  {s} {ps} {sz}@{px}\")"
    if target_marker in content:
        refill_indented = "            " + refill_code.replace("\n", "\n            ").strip("\n            ")
        insert_pos = content.find(target_marker) + len(target_marker)
        content = content[:insert_pos] + "\n" + refill_indented + content[insert_pos:]
        fixes.append("refill")
    elif "non_tp = [o for o in orders if o.get" not in content:
        # Alternative: insert before except
        old_except = "        except Exception as _e:\n            self.log.warning"
        refill4 = '''        # Auto-refill grid orders
        non_tp = [o for o in orders if o.get("reduceOnly") != "true"]
        target = min(self._max_adds, 2) * 2
        if len(non_tp) < target:
            self._place_initial_grid()

'''[1:]
        if old_except in content:
            content = content.replace(old_except, refill4 + old_except)
            fixes.append("refill_at_except")

with open(path, "w") as f:
    f.write(content)

py_compile.compile(path, doraise=True)
print(f"OK fixes={','.join(fixes) if fixes else 'none'}")
