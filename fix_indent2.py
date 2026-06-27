path = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path, "r") as f:
    lines = f.readlines()
# Fix line 858 (0-indexed: 857) - short side log.info  
idx = 857
stripped = lines[idx].lstrip()
lines[idx] = " " * 20 + stripped
with open(path, "w") as f:
    f.writelines(lines)
print("Fixed line 858:", repr(lines[idx][:40]))
