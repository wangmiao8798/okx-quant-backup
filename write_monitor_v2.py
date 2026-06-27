import sys, os, json

OLD = '/opt/okx_quant/monitor_account.py'
NEW = '/opt/okx_quant/monitor_account_v2.py'

content = '''#!/usr/bin/env python3
"""Account monitor + alerting - direct OKX client"""

import sys, os, json, time as tm
from datetime import datetime

sys.path.insert(0, "/opt/okx_quant")
os.chdir("/opt/okx_quant")

LOG = "data/account_monitor.log"
STATE = "data/account_state.json"
PID_FILE = "data/run.pid"
_CLIENT = None

def _get_client():
    global _CLIENT
    if _CLIENT is not None:
        return _CLIENT
    from api.crypto_utils import CredentialManager
    from api.okx_client import OKXClient
    cm = CredentialManager({"exchange":{"okx":{"key_file":"data/keys.enc"}}})
    pw = json.load(open("web/web_config.json")).get("api_password","")
    cm.set_password(pw)
    keys = cm.load()
    _CLIENT = OKXClient(keys)
    return _CLIENT

def get_account():
    try:
        client = _get_client()
        r = client._call(client._account.get_account_balance)
        details = r.get("data",[{}])[0].get("details",[])
        eq = sum(float(d.get("eq",0)) for d in details)
        avail = sum(float(d.get("availBal",0)) for d in details)
        frozen = sum(float(d.get("frozenBal",0)) for d in details)
        pos_r = client._call(client._account.get_positions, instType="SWAP")
        positions = []
        for p in pos_r.get("data",[]):
            qty = abs(float(p.get("pos",0)))
            if qty < 0.001: continue
            positions.append({"side":p.get("posSide",""),"qty":qty,"entry":float(p.get("avgPx",0)),"upnl":float(p.get("upl",0))})
        ord_r = client._call(client._trade.get_order_list, instType="SWAP", state="live")
        orders = []
        for o in ord_r.get("data",[]):
            orders.append({"side":o.get("side",""),"posSide":o.get("posSide",""),"qty":float(o.get("sz",0)),"price":float(o.get("px",0)),"id":o.get("ordId","")})
        return {"running":True,"balance":{"eq":eq,"avail":avail,"frozen":frozen},"positions":positions,"orders":orders}
    except Exception as e:
        return {"running":False,"error":str(e)}

def log(msg):
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    with open(LOG,"a") as f: f.write(line+"\\n")
    print(line)

def check_engine():
    pid = ""
    try: pid = open(PID_FILE).read().strip()
    except: pass
    if not pid: return False
    try: os.kill(int(pid),0); return True
    except: return False

def check_alerts(acct, state):
    alerts = []
    if not check_engine(): alerts.append("???????!")
    bal = acct.get("balance",{})
    eq = bal.get("eq",0)
    if eq > 0 and state.get("peak_equity",0) > 0:
        dd = (state["peak_equity"]-eq)/state["peak_equity"]*100
        if dd > 10: alerts.append(f"??? {dd:.1f}%!")
        if dd > state.get("max_dd",0): state["max_dd"] = dd
    if eq > state.get("peak_equity",0): state["peak_equity"] = eq
    upnl = sum(p.get("upnl",0) for p in acct.get("positions",[]))
    if upnl < -10: alerts.append(f"??? !")
    return alerts

def main():
    acct = get_account()
    state = {"peak_equity":0,"max_dd":0,"prev_upnl":0}
    if os.path.exists(STATE):
        try:
            with open(STATE) as f: state.update(json.load(f))
        except: pass
    if not acct.get("running"):
        log(f"?????: {acct.get('error','')}")
        return
    bal = acct.get("balance",{})
    eq = bal.get("eq",0)
    pos = acct.get("positions",[])
    upnl = sum(p.get("upnl",0) for p in pos)
    pos_str = " | ".join(f'{p["side"]}{p["qty"]:.0f}@{p["entry"]:.4f}' for p in pos) if pos else "?"
    ord_str = f" | ??{len(acct.get('orders',[]))}?" if acct.get("orders") else ""
    log(f"??= ??= ??={pos_str}{ord_str}")
    log(f"??= ??=")
    for a in check_alerts(acct, state):
        log(f"[??] {a}")
    state["prev_upnl"] = upnl
    state["last_check"] = tm.time()
    state["last_equity"] = eq
    os.makedirs("data",exist_ok=True)
    with open(STATE,"w") as f: json.dump(state,f,indent=2)

if __name__ == "__main__":
    main()
'''

with open(NEW, 'w') as f:
    f.write(content)
print("Written", NEW)
