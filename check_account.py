#!/usr/bin/env python3
import sys, json, subprocess
sys.path.insert(0, "/opt/okx_quant")

import yaml
from api.crypto_utils import CredentialManager
from api.okx_client import OKXClient

# Load keys
cm = CredentialManager({"exchange":{"okx":{"key_file":"data/keys.enc"}}})
import json; pw=json.load(open("web/web_config.json")).get("api_password",""); cm.set_password(pw)
try:
    keys = cm.load()
    print("Keys loaded")
except:
    # Try web config password
    import yaml
    cfg = yaml.safe_load(open("config/config.yaml"))
    pw = cfg.get("web",{}).get("api_password","")
    if pw:
        cm.set_password(pw)
        keys = cm.load()
    else:
        print("Cannot load keys"); import sys; sys.exit(1)
        sys.exit(1)

client = OKXClient(keys)

# Balance
r = client._call(client._account.get_account_balance)
for d in r.get("data",[{}])[0].get("details",[]):
    if d.get("ccy")=="USDT":
        print(f"\nBALANCE: eq={d['eq']} avail={d['availBal']} frozen={d['frozenBal']}")

# Positions
r2 = client._call(client._account.get_positions, instId="CRV-USDT-SWAP")
print(f"\nPOSITIONS:")
for p in r2.get("data",[]):
    qty = float(p.get("pos",0))
    if abs(qty) > 0:
        print(f"  {p['posSide']}: {qty}@{p['avgPx']} upnl={p.get('upl','?')}")

# Orders
r3 = client._call(client._trade.get_order_list, instId="CRV-USDT-SWAP", state="live")
print(f"\nORDERS: {len(r3.get('data',[]))}")
for o in r3.get("data",[])[:5]:
    print(f"  {o['side']} {o.get('posSide','')} {o['sz']}@{o.get('px','market')}")

# Check symbol config
cfg = yaml.safe_load(open("config/config.yaml"))
fc = cfg.get("futures",{})
print(f"\nCONFIG: step={fc.get('add_step')} base_dynamic={fc.get('position_pct')} margin_ratio={fc.get('max_margin_ratio')}")