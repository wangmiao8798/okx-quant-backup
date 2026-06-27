import json, ssl, urllib.request
cfg = json.load(open("/opt/okx_quant/config/ai_trader.json"))
token = cfg.get("token", "")
headers = {"Authorization": f"Bearer {token}"}
ctx = ssl._create_unverified_context()
url = "https://ai4trade.ai/api/challenge/challenge-collab-v1-crypto-individual/status"
try:
    req = urllib.request.Request(url, headers=headers)
    resp = urllib.request.urlopen(req, context=ctx, timeout=8)
    body = resp.read().decode()
    print(f"Status: {resp.status}")
    print(f"Body: {body[:200]}")
except urllib.error.HTTPError as e:
    print(f"HTTP Error: {e.code} {e.reason}")
    body = e.read().decode()[:200]
    print(f"Body: {body}")
except Exception as e:
    print(f"Error: {e}")
