path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path) as f:
    lines = f.readlines()

# Find lines in _sync_exchange_state where has_pos handling ends
target = None
for i in range(627, 660):
    if i < len(lines):
        line = lines[i]
        # Looking for: return True  (the last line of has_pos block in _sync_exchange_state)
        if line.strip() == "return True" and i > 645:
            target = i
            break

if target:
    # Add _init_existing_tp() before the return True
    indent = " " * 16
    lines.insert(target, indent + "self._init_existing_tp()\n")
    print(f"Added _init_existing_tp() before line {target+1}")

# Also fix _init_pos: same issue
target2 = None
for i in range(394, 425):
    if i < len(lines):
        line = lines[i]
        if "???????,?????" in line:
            target2 = i
            break

if target2:
    indent = " " * 16
    lines.insert(target2, indent + "self._init_existing_tp()\n")
    print(f"Added _init_existing_tp() before line {target2+1}")

with open(path, "w") as f:
    f.writelines(lines)

import py_compile
py_compile.compile(path, doraise=True)
print("SYNTAX OK")
print("FIX COMPLETE")
