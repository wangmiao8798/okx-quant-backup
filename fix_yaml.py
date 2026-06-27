import sys
path = "/opt/okx_quant/check_account.py"
with open(path) as f:
    c = f.read()
if "import yaml" not in c:
    c = c.replace("import sys, json, subprocess", "import sys, json, subprocess, yaml")
    with open(path, "w") as f:
        f.write(c)
        print("fixed check_account.py")
with open(path) as f:
    print(f.read()[:100])
