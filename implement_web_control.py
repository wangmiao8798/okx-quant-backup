import os, json, py_compile

# 1. Add engine command processing and status reporting
eng_path = "/opt/okx_quant/core/engine.py"
with open(eng_path) as f:
    content = f.read()

# Add command processing in main loop
old_cmd = '            while self._running:'
new_cmd = """            # ????????
            cmd_file = "data/strategies_cmd.json"
            if os.path.exists(cmd_file):
                try:
                    with open(cmd_file) as _cf:
                        _cmds = json.load(_cf)
                    if isinstance(_cmds, list):
                        for _c in _cmds:
                            _nm = _c.get("name", "")
                            _act = _c.get("action", "")
                            if _act == "start":
                                self.start_strategy(_nm)
                            elif _act == "stop":
                                self.stop_strategy(_nm)
                    os.remove(cmd_file)
                except Exception as _e:
                    self.log.warning(f"[CMD] ??????: {_e}")

            # ????????
            if tick_count % 60 == 0:
                try:
                    _st = {}
                    for _nm, _s in self.strategies.items():
                        _st[_nm] = {
                            "running": getattr(_s, "is_running", False) if hasattr(_s, "is_running") else getattr(_s, "_running", False),
                            "symbol": getattr(_s, "_symbol", ""),
                            "type": "spot" if "spot" in _nm else "futures",
                        }
                        # Add position info if available
                        if hasattr(_s, "_long") and hasattr(_s, "_short"):
                            _st[_nm]["long"] = {"qty": getattr(_s._long, "qty", 0), "entry": getattr(_s._long, "entry", 0)}
                            _st[_nm]["short"] = {"qty": getattr(_s._short, "qty", 0), "entry": getattr(_s._short, "entry", 0)}
                    os.makedirs("data", exist_ok=True)
                    with open("data/strategies_status.json", "w") as _sf:
                        json.dump(_st, _sf, indent=2)
                except: pass

            while self._running:"""

content = content.replace(old_cmd, new_cmd)
with open(eng_path, "w") as f:
    f.write(content)
py_compile.compile(eng_path, doraise=True)
print("engine.py updated")

# 2. Add web panel API endpoints for multi-currency control
routes_path = "/opt/okx_quant/web/routes.py"
with open(routes_path) as f:
    content = f.read()

# Add new endpoints before api_get_notifications
old_notif = "\n@router.get(\"/user/notifications\")"
new_control = """
@router.get("/engine/strategies/status")
async def api_engine_strategies(token: str = ""):
    from auth import check_token
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    import json, os
    sp = "data/strategies_status.json"
    if os.path.exists(sp):
        try:
            st = json.load(open(sp))
            return {"code": 0, "strategies": st}
        except:
            return {"code": 0, "strategies": {}}
    return {"code": 0, "strategies": {}}

@router.post("/engine/strategies/{name}/start")
async def api_engine_start_strategy(name: str, token: str = ""):
    from auth import check_token
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    import json, os
    os.makedirs("data", exist_ok=True)
    try:
        cmds = json.load(open("data/strategies_cmd.json")) if os.path.exists("data/strategies_cmd.json") else []
    except:
        cmds = []
    cmds.append({"name": name, "action": "start"})
    with open("data/strategies_cmd.json", "w") as f:
        json.dump(cmds, f)
    return {"code": 0, "msg": f"start command sent for {name}"}

@router.post("/engine/strategies/{name}/stop")
async def api_engine_stop_strategy(name: str, token: str = ""):
    from auth import check_token
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    import json, os
    os.makedirs("data", exist_ok=True)
    try:
        cmds = json.load(open("data/strategies_cmd.json")) if os.path.exists("data/strategies_cmd.json") else []
    except:
        cmds = []
    cmds.append({"name": name, "action": "stop"})
    with open("data/strategies_cmd.json", "w") as f:
        json.dump(cmds, f)
    return {"code": 0, "msg": f"stop command sent for {name}"}

""" + old_notif

content = content.replace(old_notif, new_control)
with open(routes_path, "w") as f:
    f.write(content)
print("routes.py updated")

print("ALL DONE")
