import os, sys, yaml, py_compile

# 1. Modify main.py - add multi-config scanning
main_path = "/opt/okx_quant/main.py"
with open(main_path) as f:
    c = f.read()

old_init = "engine = MainEngine(config_path, api_keys)"
new_init = """    # ????????
    config_dir = os.path.dirname(os.path.abspath(config_path))
    extra_configs = []
    if os.path.isdir(config_dir):
        for f in sorted(os.listdir(config_dir)):
            fp = os.path.join(config_dir, f)
            if f.startswith("config_") and f.endswith(".yaml") and fp != os.path.abspath(config_path):
                extra_configs.append(fp)
    if extra_configs:
        print(f"[??] ?? {len(extra_configs)} ???????")
    engine = MainEngine(config_path, api_keys, extra_configs=extra_configs)"""

if old_init in c:
    c = c.replace(old_init, new_init)
    with open(main_path, "w") as f:
        f.write(c)
    print("main.py updated")
else:
    print("WARN: main.py old_init not found")

# 2. Mod engine.py - multi-config support
eng_path = "/opt/okx_quant/core/engine.py"
with open(eng_path) as f:
    lines = f.readlines()

# 2a. Change __init__ to accept extra_configs
for i, line in enumerate(lines):
    if "def __init__(self, config_path:" in line:
        lines[i] = "    def __init__(self, config_path: str = "config/config.yaml",\n"
        lines.insert(i+1, "                 extra_configs: Optional[list] = None,\n")
        print(f"Added extra_configs param")
        break

# 2b. Store extra_configs
for i, line in enumerate(lines):
    if "self._config_mtime = 0.0" in line:
        lines.insert(i+1, "        self._extra_configs = extra_configs or []\n")
        print(f"Stored extra_configs")
        break

# 2c. WS section - collect all symbols
for i, line in enumerate(lines):
    if "# WS??" in line and i > 100:
        # Replace the WS subscription section
        lines[i] = "        # WS?? - ??????\n"
        for j in range(i, i+10):
            if j < len(lines):
                if "self.ws_manager = WSClientManager()" in line or "self.ws_manager.subscribe" in lines[j+1]:
                    # Found WS setup, replace it
                    ws_code = [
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
                    lines[j:j+2] = ws_code
                    print(f"WS section updated")
                    break
        break

# 2d. DB run records for each strategy
for i, line in enumerate(lines):
    if "self._db_run_id = self.db.start_run" in line:
        lines[i] = "        self._db_run_ids = {}\n"
        lines.insert(i+1, "        try:\n")
        lines.insert(i+2, "            ids = {\"main\": self.db.start_run(\"futures_hedge\", sym, os.getpid())}\n")
        lines.insert(i+3, "            for _cfg in self._extra_configs:\n")
        lines.insert(i+4, "                _sc = yaml.safe_load(open(_cfg))\n")
        lines.insert(i+5, "                _sym = _sc.get(\"futures\", {}).get(\"symbol\", \"unknown\")\n")
        lines.insert(i+6, "                _nm = _sym.lower().replace(\"-usdt-swap\", \"\").replace(\"-\", \"_\")\n")
        lines.insert(i+7, "                ids[_nm] = self.db.start_run(f\"futures_{_nm}\", _sym, os.getpid())\n")
        lines.insert(i+8, "            self._db_run_ids = ids\n")
        lines.insert(i+9, "            self.log.info(f\"[DB] ?? {len(ids)} ?????\")\n")
        lines.insert(i+10, "        except Exception as e:\n")
        lines.insert(i+11, "            self.log.warning(f\"[DB] ????????: {e}\")\n")
        # Remove the old DB run record lines (2 lines: try + record)
        for j in range(i+12, i+14):
            if j < len(lines) and ("self._db_run_id" in lines[j] or "self.log.info" in lines[j]):
                lines[j] = ""  # These lines are replaced
        print(f"DB records updated")
        break

# 2e. _init_strategies - create multiple instances
for i, line in enumerate(lines):
    if "def _init_strategies(self):" in line:
        # Find the futures strategy creation section
        for j in range(i, len(lines)):
            if "fut = FuturesHedgeStrategy(self.config, self.client)" in lines[j]:
                # Add multi-currency strategies after the main one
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
                lines.insert(j+2, "".join(extra))
                print(f"_init_strategies updated")
                break
        break

# 2f. _execute_strategies - route tickers by symbol
for i, line in enumerate(lines):
    if "def _execute_strategies(self, ticker: dict):" in line:
        for j in range(i, min(i+15, len(lines))):
            if "action = strategy.on_tick(ticker)" in lines[j]:
                # Add symbol matching before on_tick call
                route_code = "\n            # ???????\n            strat_sym = getattr(strategy, \"_symbol\", \"\").lower()\n            tick_sym = ticker.get(\"instId\", \"\").lower() or ticker.get(\"symbol\", \"\").lower()\n            if strat_sym and tick_sym and strat_sym != tick_sym:\n                continue\n"
                lines[j-1] = lines[j-1] + route_code
                print(f"_execute_strategies updated")
                break
        break

# 2g. Add start/stop strategy methods before _main_loop
for i, line in enumerate(lines):
    if "def _main_loop(self):" in line:
        new_methods = [
            "\n",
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
            '        self.log.warning(f"[??] {name} ???")\n',
            "        return False\n",
            "\n",
        ]
        lines[i:i] = new_methods
        print(f"start/stop strategy methods added")
        break

with open(eng_path, "w") as f:
    f.writelines(lines)

py_compile.compile(eng_path, doraise=True)
print("engine.py syntax OK")
py_compile.compile(main_path, doraise=True)
print("main.py syntax OK")
print("ALL DONE")
