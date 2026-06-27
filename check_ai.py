import json, ssl, urllib.request
cfg = json.load(open("/opt/okx_quant/config/ai_trader.json"))
token = cfg.get("token", "")
headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
ctx = ssl._create_unverified_context()
# Check challenge status
for path in ["/api/challenge/challenge-collab-v1-crypto-individual/status",
             "/api/account/balance",
             "/api/account/info"]:
    url = f"https://ai4trade.ai{path}"
    try:
        req = urllib.request.Request(url, headers=headers)
        resp = urllib.request.urlopen(req, context=ctx, timeout=8)
        data = json.load(resp)
        print(f"[{path}] OK")
        print(json.dumps(data, indent=2)[:300])
    except Exception as e:
        print(f"[{path}] {e}")
    print()
