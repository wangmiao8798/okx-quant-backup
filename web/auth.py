# Web auth - multi-user
import hashlib, secrets, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from utils.database import Database

_tokens = {}

def get_db():
    return Database("data/trading.db")

def login(username, password):
    db = get_db()
    result = db.verify_user(username, password)
    db.close()
    if result["ok"]:
        token = secrets.token_hex(32)
        _tokens[token] = {"user_id": result["user_id"], "username": username}
        return token
    return None

def check_token(token):
    return token in _tokens

def get_user_id(token):
    info = _tokens.get(token)
    return info["user_id"] if info else None

def get_username(token):
    info = _tokens.get(token)
    return info["username"] if info else None

def register(username, password, email=""):
    db = get_db()
    result = db.register_user(username, password, email)
    db.close()
    if result["ok"]:
        return {"ok": True, "msg": "OK"}
    msg = result.get("msg", "")
    if "UNIQUE" in msg or "unique" in msg:
        return {"ok": False, "msg": "username taken"}
    return {"ok": False, "msg": msg or "register failed"}

def change_password(username, old_pw, new_pw):
    db = get_db()
    verify = db.verify_user(username, old_pw)
    if not verify["ok"]:
        db.close()
        return False
    import re
    result = db.register_user(username, new_pw, "")
    db.close()
    return result["ok"]
