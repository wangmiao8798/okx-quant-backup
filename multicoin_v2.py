import py_compile, os, json

# 1. MAIN.PY: Scan extra configs
main_path = "/opt/okx_quant/main.py"
with open(main_path) as f:
    c = f.read()
old = "engine = MainEngine(config_path, api_keys)"
new = """    config_dir = os.path.dirname(os.path.abspath(config_path))
    extra_configs = []
    if os.path.isdir(config_dir):
        for f in sorted(os.listdir(config_dir)):
            fp = os.path.join(config_dir, f)
            if f.startswith("config_") and f.endswith(".yaml") and fp != os.path.abspath(config_path):
                extra_configs.append(fp)
    if extra_configs:
        print(f"[Multi] ?? {len(extra_configs)} ???????")
    engine = MainEngine(config_path, api_keys, extra_configs=extra_configs)"""
c = c.replace(old, new)
with open(main_path, "w") as f:
    f.write(c)
py_compile.compile(main_path, doraise=True)
print("1. main.py OK")

# 2. ENGINE.PY: Multi strategy support + command processing + status reporting
eng_path = "/opt/okx_quant/core/engine.py"
with open(eng_path) as f:
    lines = f.readlines()

changes = []

# 2a. Add extra_configs param to __init__
for i, line in enumerate(lines):
    if "def __init__(self, config_path:" in line:
        lines[i] = "    def __init__(self, config_path: str = \"config/config.yaml\",\n"
        lines.insert(i+1, "                 extra_configs: Optional[list] = None,\n")
        changes.append("extra_configs_param")
        break

# 2b. Store extra_configs
for i, line in enumerate(lines):
    if "self._config_mtime = 0.0" in line:
        lines.insert(i+1, "        self._extra_configs = extra_configs or []\n")
        changes.append("extra_configs_store")
        break

# 2c. Replace WS subscription section
for i, line in enumerate(lines):
    if "# WS??" in line and any("subscribe" in l for l in lines[i:i+5]):
        end = i
        while end < len(lines) and "self.log.info" not in lines[end]:
            end += 1
        # Mark old WS code for replacement
        for j in range(i, end+1):
            lines[j] = ""
        ws_code = [
            "        # WS?? - ??????\n",
            "        ws_symbols = set()\n",
            "        if self.config.get(\"global\", {}).get(\"enable_futures\", True):\n",
            "            sym = self.config.get(\"futures\", {}).get(\"symbol\", \"\")\n",
            "            if sym: ws_symbols.add(sym)\n",
            "        for _cfg in self._extra_configs:\n",
            "            try:\n",
            "                _sc = yaml.safe_load(open(_cfg))\n",
            "                _sym = _sc.get(\"futures\", {}).get(\"symbol\", \"\")\n",
            "                if _sym: ws_symbols.add(_sym)\n",
            "            except: pass\n",
            "        self.ws_manager = WSClientManager()\n",
            "        for sym in sorted(ws_symbols):\n",
            "            self.ws_manager.subscribe(sym)\n",
            "            self.log.info(f\"[WS] ??: {sym}\")\n",
        ]
        lines[i:i] = ws_code
        changes.append("ws_multi")
        break

# 2d. DB run records
for i, line in enumerate(lines):
    if "self._db_run_id = self.db.start_run(" in line:
        lines[i] = "        self._db_run_ids = {}\n"
        db_code = [
            "            self._db_run_ids[\"main\"] = self.db.start_run(\"futures_hedge\", sym, os.getpid())\n",
            "            for _cfg in self._extra_configs:\n",
            "                _sc = yaml.safe_load(open(_cfg))\n",
            "                _sym = _sc.get(\"futures\", {}).get(\"symbol\", \"unknown\")\n",
            "                _nm = _sym.lower().replace(\"-usdt-swap\", \"\").replace(\"-\", \"_\")\n",
            "                self._db_run_ids[_nm] = self.db.start_run(f\"futures_{_nm}\", _sym, os.getpid())\n",
            "            self.log.info(f\"[DB] ?? {len(self._db_run_ids)} ?????\")\n",
        ]
        for j, code in enumerate(db_code):
            lines.insert(i+1+j, code)
        changes.append("db_multi")
        break

# 2e. _init_strategies - multi instance
for i, line in enumerate(lines):
    if "fut = FuturesHedgeStrategy(self.config, self.client)" in line:
        extra = [
            "\n",
            "        # ??????\n",
            "        for _cfg in self._extra_configs:\n",
            "            try:\n",
            "                _sc = yaml.safe_load(open(_cfg))\n",
            "                _sym = _sc.get(\"futures\", {}).get(\"symbol\", \"unknown\")\n",
            "                _nm = _sym.lower().replace(\"-usdt-swap\", \"\").replace(\"-\", \"_\")\n",
            "                _fut = FuturesHedgeStrategy(_sc, self.client)\n",
            "                _fut.start()\n",
            "                self.strategies[f\"futures_{_nm}\"] = _fut\n",
            "                self.log.info(f\"[??] ??????: {_sym}\")\n",
            "            except Exception as e:\n",
            "                self.log.error(f\"[??] ?? {_cfg} ??: {e}\")\n",
        ]
        for j, code in enumerate(extra):
            lines.insert(i+2+j, code)
        changes.append("init_multi")
        break

# 2f. Command processing and status writing in main loop
for i, line in enumerate(lines):
    if "while self._running:" in line and "            while " in line:
        # Insert command processing code before the while loop
        cmd_blk = [
            "            # ????????\n",
            "            cmd_file = \"data/strategies_cmd.json\"\n",
            "            if os.path.exists(cmd_file):\n",
            "                try:\n",
            "                    with open(cmd_file) as _cf:\n",
            "                        _cmds = json.load(_cf)\n",
            "                    if isinstance(_cmds, list):\n",
            "                        for _c in _cmds:\n",
            "                            _nm = _c.get(\"name\", \"\")\n",
            "                            _act = _c.get(\"action\", \"\")\n",
            "                            if _act == \"start\":\n",
            "                                self.start_strategy(_nm)\n",
            "                            elif _act == \"stop\":\n",
            "                                self.stop_strategy(_nm)\n",
            "                    os.remove(cmd_file)\n",
            "                except Exception as _e:\n",
            "                    self.log.warning(f\"[CMD] ??????: {_e}\")\n",
            "\n",
            "            # ????????\n",
            "            if tick_count % 60 == 0:\n",
            "                try:\n",
            "                    _st = {}\n",
            "                    for _nm, _s in self.strategies.items():\n",
            "                        _rn = getattr(_s, \"_running\", True)\n",
            "                        if hasattr(_s, \"is_running\"):\n",
            "                            _rn = _s.is_running\n",
            "                        _st[_nm] = {\"running\": _rn, \"symbol\": getattr(_s, \"_symbol\", \"\")}\n",
            "                        if hasattr(_s, \"_long\"):\n",
            "                            _st[_nm][\"long\"] = {\"qty\": getattr(_s._long, \"qty\", 0)}\n",
            "                        if hasattr(_s, \"_short\"):\n",
            "                            _st[_nm][\"short\"] = {\"qty\": getattr(_s._short, \"qty\", 0)}\n",
            "                    os.makedirs(\"data\", exist_ok=True)\n",
            "                    with open(\"data/strategies_status.json\", \"w\") as _sf:\n",
            "                        json.dump(_st, _sf, indent=2)\n",
            "                except: pass\n",
            "\n",
        ]
        for j, code in enumerate(cmd_blk):
            lines.insert(i, code)
        changes.append("cmd_status")
        break

# 2g. Add start/stop strategy methods
for i, line in enumerate(lines):
    if "def _main_loop(self):" in line:
        methods = [
            "    def start_strategy(self, name: str) -> bool:\n",
            '        """??????"""\n',
            "        if name in self.strategies:\n",
            "            self.strategies[name].start()\n",
            '            self.log.info(f"[??] {name} ???")\n',
            "            return True\n",
            '        self.log.warning(f"[??] {name} ???")\n',
            "        return False\n",
            "\n",
            "    def stop_strategy(self, name: str) -> bool:\n",
            '        """???????????"""\n',
            "        if name in self.strategies:\n",
            "            self.strategies[name].stop()\n",
            '            self.log.info(f"[??] {name} ???")\n',
            "            return True\n",
            '        self.log.warning(f"[??] {name} ???")\n",
            "        return False\n",
            "\n",
        ]
        for j, code in enumerate(methods):
            lines.insert(i, code)
        changes.append("start_stop_methods")
        break

with open(eng_path, "w") as f:
    f.writelines(lines)
py_compile.compile(eng_path, doraise=True)
print(f"2. engine.py OK changes={changes}")

# 3. ROUTES.PY: Add engine strategy endpoints
routes_path = "/opt/okx_quant/web/routes.py"
with open(routes_path) as f:
    c = f.read()

old_notif = "@router.get(\"/user/notifications\")"
new_control = """@router.get("/engine/strategies/status")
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
    cmds = []
    if os.path.exists("data/strategies_cmd.json"):
        try: cmds = json.load(open("data/strategies_cmd.json"))
        except: pass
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
    cmds = []
    if os.path.exists("data/strategies_cmd.json"):
        try: cmds = json.load(open("data/strategies_cmd.json"))
        except: pass
    cmds.append({"name": name, "action": "stop"})
    with open("data/strategies_cmd.json", "w") as f:
        json.dump(cmds, f)
    return {"code": 0, "msg": f"stop command sent for {name}"}

""" + old_notif

c = c.replace(old_notif, new_control, 1)
with open(routes_path, "w") as f:
    f.write(c)
print("3. routes.py OK")

print("ALL DONE")
