import os
# Fix check_account.py yaml bug
path = "/opt/okx_quant/check_account.py"
with open(path) as f:
    c = f.read()
old = "import sys, json, subprocess"
new = "import sys, json, subprocess, yaml"
if old in c and "yaml" not in c:
    c = c.replace(old, new)
    with open(path, "w") as f:
        f.write(c)
    print("check_account fixed")

# Check for duplicates in strategy file
path2 = "/opt/okx_quant/strategies/futures_hedge.py"
with open(path2) as f:
    lines = f.readlines()
count = sum(1 for l in lines if "def _record_tp_transaction" in l)
print(f"_record_tp count: {count}")
if count > 1:
    found = False
    new_lines = []
    for l in lines:
        if "def _record_tp_transaction" in l:
            if found:
                continue
            found = True
        new_lines.append(l)
    with open(path2, "w") as f:
        f.writelines(new_lines)
    import py_compile
    py_compile.compile(path2, doraise=True)
    print("Duplicates removed")

# Add config backup to start.sh
path3 = "/opt/okx_quant/start.sh"
with open(path3) as f:
    c = f.read()
if "config backup" not in c:
    backup_line = '\n# Auto config backup\nmkdir -p data/config_backups\ncp config/config.yaml data/config_backups/config.yaml.$(date +%Y%m%d_%H%M%S) 2>/dev/null\n'
    c = c.replace("#!/bin/bash", "#!/bin/bash" + backup_line)
    with open(path3, "w") as f:
        f.write(c)
    print("start.sh backup added")

print("Cleanup done")
