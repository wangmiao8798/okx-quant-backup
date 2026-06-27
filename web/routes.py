"""FastAPI Web 管理后台 - API路由"""
import os, json, subprocess, time, shutil, re
from pathlib import Path
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from config_manager import (save_api_password, 
    load_web_config, save_web_config, load_engine_config, save_engine_config,
    test_api_connection, generate_token
)
from auth import check_token

router = APIRouter(prefix="/api")

PROJ = Path(__file__).resolve().parent.parent

# ---- 依赖：认证 ----
def require_auth(token: str = ""):
    # 从Cookie或Header获取token
    pass

# ---- 辅助函数 ----
def _get_token(request):
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    return ""

def _api_key_masked(key):
    if len(key) > 8:
        return key[:4] + "*" * (len(key) - 8) + key[-4:]
    return key

# ========== 认证 ==========
class LoginForm(BaseModel):
    username: str
    password: str

@router.post("/auth/login")
async def api_login(form: LoginForm):
    from auth import login as auth_login
    token = auth_login(form.username, form.password)
    if token:
        return {"code": 0, "token": token, "msg": "登录成功"}
    return {"code": 1, "msg": "用户名或密码错误"}

@router.post("/auth/change-pw")
async def api_change_pw(data: dict):
    from auth import change_password
    ok = change_password(data.get("old_pw", ""), data.get("new_pw", ""))
    return {"code": 0 if ok else 1, "msg": "修改成功" if ok else "旧密码错误"}

# ========== API密钥 ==========
@router.get("/config/api-keys")
async def get_api_keys(token: str = ""):
    from auth import check_token
    if not check_token(token):
        raise HTTPException(401, "未登录")
    try:
        import sys
        sys.path.insert(0, str(PROJ))
        from api.crypto_utils import CredentialManager
        cfg = load_engine_config()
        cm = CredentialManager(cfg)
        if cm.exists():
            # 只是检查是否有密钥文件，不返回明文
            return {"code": 0, "has_keys": True, "key_file": cfg.get("exchange",{}).get("okx",{}).get("key_file","")}
        return {"code": 0, "has_keys": False}
    except Exception as e:
        return {"code": 0, "has_keys": False, "note": str(e)}

class APIKeyForm(BaseModel):
    api_key: str
    api_secret: str
    passphrase: str
    password: str

@router.post("/config/api-keys")
async def save_api_keys(form: APIKeyForm, token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    if not form.api_key or not form.api_secret or not form.passphrase:
        return {"code": 1, "msg": "密钥不完整"}
    try:
        import sys
        sys.path.insert(0, str(PROJ))
        from api.crypto_utils import CredentialManager
        cfg = load_engine_config()
        cm = CredentialManager(cfg)
        cm.set_password(form.password)
        cm.save(form.api_key, form.api_secret, form.passphrase)
        save_api_password(form.password)
        return {"code": 0, "msg": "密钥已加密保存"}
    except Exception as e:
        return {"code": 1, "msg": f"保存失败: {e}"}

@router.post("/config/test-connection")
async def test_connection(data: dict, token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    ok, msg = test_api_connection(
        data.get("api_key",""), data.get("api_secret",""), data.get("passphrase","")
    )
    return {"code": 0 if ok else 1, "msg": "连接成功" if ok else f"连接失败: {msg}"}

# ========== 运行模式 ==========
@router.get("/config/mode")
async def get_mode(token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    cfg = load_engine_config()
    return {"code": 0, "mode": "demo" if cfg.get("global",{}).get("demo",False) else "live"}

class ModeForm(BaseModel):
    mode: str

@router.post("/config/mode")
async def set_mode(form: ModeForm, token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    cfg = load_engine_config()
    if form.mode == "demo":
        cfg["global"]["demo"] = True
    else:
        cfg["global"]["demo"] = False
    save_engine_config(cfg)
    return {"code": 0, "msg": f"已切换至{'演示' if form.mode=='demo' else '实盘'}模式"}

# ========== 现货策略配置 ==========
@router.get("/config/spot")
async def get_spot_config(token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    cfg = load_engine_config()
    spot = cfg.get("spot", {})
    return {"code": 0, "config": spot}

@router.post("/config/spot")
async def save_spot_config(data: dict, token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    cfg = load_engine_config()
    spot = cfg.get("spot", {})
    for k, v in data.get("config", {}).items():
        spot[k] = v
    cfg["spot"] = spot
    save_engine_config(cfg)
    return {"code": 0, "msg": "现货配置已保存"}

# ========== 合约策略配置 ==========
@router.get("/config/futures")
async def get_futures_config(token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    cfg = load_engine_config()
    fut = cfg.get("futures", {})
    return {"code": 0, "config": fut}

@router.post("/config/futures")
async def save_futures_config(data: dict, token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    cfg = load_engine_config()
    fut = cfg.get("futures", {})
    for k, v in data.get("config", {}).items():
        fut[k] = v
    cfg["futures"] = fut
    save_engine_config(cfg)
    return {"code": 0, "msg": "合约配置已保存"}

# ========== 风控参数 ==========
@router.get("/config/risk")
async def get_risk_config(token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    cfg = load_engine_config()
    risk = cfg.get("risk", {})
    # 增加全局风控
    global_cfg = cfg.get("global", {})
    risk["_global"] = {
        "max_daily_loss": global_cfg.get("max_daily_loss", 1000),
        "max_position_per_strategy": global_cfg.get("max_position_per_strategy", 10),
        "max_loss_per_trade": global_cfg.get("max_loss_per_trade", 100),
        "emergency_stop": global_cfg.get("emergency_stop", True),
    }
    return {"code": 0, "config": risk}

@router.post("/config/risk")
async def save_risk_config(data: dict, token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    cfg = load_engine_config()
    risk = cfg.get("risk", {})
    for section in ["black_swan", "liquidation"]:
        if section in data.get("config", {}):
            risk[section] = {**risk.get(section, {}), **data["config"][section]}
    cfg["risk"] = risk
    # 全局风控
    gl = data.get("config", {}).get("_global", {})
    if "global" not in cfg:
        cfg["global"] = {}
    for k in ["max_daily_loss", "max_position_per_strategy", "max_loss_per_trade", "emergency_stop"]:
        if k in gl:
            cfg["global"][k] = gl[k]
    save_engine_config(cfg)
    return {"code": 0, "msg": "风控配置已保存"}

# ========== 进程控制 ==========
def _run_script(name):
    script = PROJ / "bin" / name
    if not script.exists():
        return {"code": 1, "msg": f"脚本不存在: {name}"}
    try:
        result = subprocess.run(
            ["bash", str(script)], capture_output=True, text=True, timeout=30,
            cwd=str(PROJ)
        )
        return {"code": 0, "msg": result.stdout[:500], "err": result.stderr[:500]}
    except subprocess.TimeoutExpired:
        return {"code": 0, "msg": "命令已超时但可能已执行"}
    except Exception as e:
        return {"code": 1, "msg": str(e)}

@router.post("/process/stop")
async def process_stop(token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    return _run_script("stop.sh")

@router.post("/process/restart")
async def process_restart(token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    return _run_script("restart.sh")

@router.post("/process/clear-logs")
async def process_clear_logs(token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    log_dir = PROJ / "logs"
    for f in log_dir.glob("*.log*"):
        try:
            f.unlink()
        except:
            pass
    return {"code": 0, "msg": "日志已清空"}

@router.post("/process/reload")
async def process_reload(token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    # 发送SIGHUP信号到主进程
    pid_file = PROJ / "data" / "run.pid"
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text().strip())
            os.kill(pid, 1)  # SIGHUP
            return {"code": 0, "msg": "已发送重载信号"}
        except:
            return {"code": 1, "msg": "发送信号失败"}
    return {"code": 1, "msg": "未找到运行中的进程"}

# ========== 状态信息 ==========
@router.get("/status")
async def get_status(token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    pid_file = PROJ / "data" / "run.pid"
    running = False
    pid = 0
    uptime = 0
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text().strip())
            os.kill(pid, 0)
            running = True
            import psutil
            p = psutil.Process(pid)
            uptime = int(time.time() - p.create_time())
        except:
            running = False
    # 读取盈亏记录
    pnl = {"total_trades": 0, "total_pnl": 0, "win_rate": 0}
    pnl_file = PROJ / "data" / "pnl_records.csv"
    if pnl_file.exists():
        try:
            import csv
            total, wins, pnl_sum = 0, 0, 0.0
            with open(pnl_file, "r") as f:
                for row in csv.DictReader(f):
                    total += 1
                    p = float(row.get("pnl", 0))
                    pnl_sum += p
                    if p > 0: wins += 1
            pnl = {"total_trades": total, "total_pnl": round(pnl_sum, 2), "win_rate": round(wins/total*100,1) if total else 0}
        except:
            pass
    cfg = load_engine_config()
    # 查余额
    balance = 0.0
    try:
        import sys, yaml
        sys.path.insert(0, str(PROJ))
        from api.okx_client import OKXClient
        from api.crypto_utils import CredentialManager
        with open(str(PROJ / "config" / "config.yaml")) as f:
            bc = yaml.safe_load(f)
        cm = CredentialManager(bc)
        if cm.exists():
            pw = ""
            wc = load_web_config()
            pw = wc.get("api_password", "")
            if pw:
                cm.set_password(pw)
                bk = cm.load()
                if bk:
                    client = OKXClient(bk, flag=bc.get("exchange",{}).get("okx",{}).get("flag","1"))
                    balance = client.get_total_equity()
    except:
        pass

    return {
        "code": 0,
        "running": running,
        "pid": pid,
        "uptime": uptime,
        "mode": "demo" if cfg.get("global",{}).get("demo",False) else "live",
        "pnl": pnl,
        "balance": round(balance, 2),
    }

# ========== 日志查看 ==========
@router.get("/logs")
async def get_logs(lines: int = 200, level: str = "", token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    log_file = PROJ / "logs" / "trading.log"
    if not log_file.exists():
        return {"code": 0, "lines": []}
    try:
        with open(log_file, "r", errors="replace") as f:
            all_lines = f.readlines()
        tail = all_lines[-min(lines, len(all_lines)):]
        if level:
            tail = [l for l in tail if f"[{level}]" in l or f"[{level.upper()}]" in l]
        return {"code": 0, "lines": [l.rstrip("\n\r") for l in tail]}
    except Exception as e:
        return {"code": 1, "msg": str(e)}

# ========== 系统监控 ==========

# ========== 数据分析 ==========
@router.get("/analytics/trades")
async def get_analytics_trades(limit: int = 30, token: str = ""):
    from auth import check_token
    if not check_token(token):
        raise HTTPException(401, "未登录")
    try:
        import sys; sys.path.insert(0, str(PROJ))
        from utils.database import Database
        db = Database(str(PROJ / "data" / "trading.db"))
        trades = db.get_recent_trades(limit)
        summary = db.get_trade_summary()
    except:
        trades, summary = [], {}
    return {"code": 0, "trades": trades, "summary": summary}

@router.get("/analytics/equity")
async def get_analytics_equity(token: str = ""):
    from auth import check_token
    if not check_token(token):
        raise HTTPException(401, "未登录")
    try:
        import sys; sys.path.insert(0, str(PROJ))
        from utils.database import Database
        db = Database(str(PROJ / "data" / "trading.db"))
        curve = db.get_equity_curve()
    except:
        curve = []
    return {"code": 0, "curve": curve}

@router.get("/monitor")
async def get_monitor(token: str = ""):
    if not check_token(token):
        raise HTTPException(401, "未登录")
    try:
        import psutil
        cpu = psutil.cpu_percent(interval=0.5)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        return {
            "code": 0,
            "cpu": cpu,
            "memory": {"total": mem.total, "used": mem.used, "percent": mem.percent},
            "disk": {"total": disk.total, "used": disk.used, "percent": disk.percent},
        }
    except Exception as e:
        return {"code": 1, "msg": str(e)}


@router.get("/strategies")
async def get_strategies(token: str = ""):
    from auth import check_token
    if not check_token(token):
        raise HTTPException(401, "未登录")
    try:
        sys.path.insert(0, str(PROJ))
        from utils.database import Database
        db = Database(str(PROJ / "data" / "trading.db"))
        runs = db.get_active_runs()
        pid_file = PROJ / "data" / "run.pid"
        pid = None
        if pid_file.exists():
            try: pid = int(pid_file.read_text().strip())
            except: pass
        running = False
        if pid:
            try: os.kill(pid, 0); running = True
            except: pass
        return {"code": 0, "runs": runs, "pid": pid, "running": running}
    except Exception as e:
        return {"code": 1, "msg": str(e)}

@router.get("/strategies/engine-status")
async def get_engine_status(token: str = ""):
    from auth import check_token
    if not check_token(token):
        raise HTTPException(401, "未登录")
    pid_file = PROJ / "data" / "run.pid"
    pid = None; running = False
    if pid_file.exists():
        try: pid = int(pid_file.read_text().strip())
        except: pass
    if pid:
        try: os.kill(pid, 0); running = True
        except: pass
    strategy_data = {}
    if running:
        try:
            from utils.database import Database as DB
            d = DB(str(PROJ / "data" / "trading.db"))
            summary = d.get_trade_summary()
            equity_curve = d.get_equity_curve()
            recent = d.get_recent_trades(5)
            strategy_data = {"summary": summary, "equity_count": len(equity_curve), "recent_trades": recent}
        except: pass
    pnl_data = {}
    real_upnl = 0.0
    real_equity = 0.0
    pnl_file = PROJ / "data" / "fee_pnl.json"
    if pnl_file.exists():
        try: import json; pnl_data = json.loads(pnl_file.read_text())
        except: pass
    # Get real account PnL from exchange
    try:
        import yaml
        cfg = yaml.safe_load(open(str(PROJ / "config" / "config.yaml")))
        pw = json.load(open(str(PROJ / "web" / "web_config.json"))).get("api_password","")
        from api.okx_client import OKXClient
        from api.crypto_utils import CredentialManager
        cm = CredentialManager(cfg)
        if pw: cm.set_password(pw)
        keys = cm.load()
        client = OKXClient(keys)
        init_eq = pnl_data.get("initial_equity", 0)
        cur_eq = client.get_total_equity()
        real_equity = cur_eq
        real_upnl = cur_eq - init_eq if init_eq > 0 else 0
    except Exception as ex:
        pass
    pnl_data["real_upnl"] = round(real_upnl, 2)
    pnl_data["real_equity"] = round(real_equity, 2)
    price = None
    log_file = PROJ / "logs" / "trading.log"
    if log_file.exists():
        try:
            last_lines = log_file.read_text().strip().split(chr(10))
            for line in reversed(last_lines):
                if "skip @" in line or "->" in line:
                    import re
                    m = re.search(r'@\s*([\d.]+)', line)
                    if m: price = float(m.group(1)); break
        except: pass
    return {"code": 0, "pid": pid, "running": running, "strategy": strategy_data, "pnl": pnl_data, "current_price": price}


@router.post("/auth/register")
async def api_register(data: dict):
    from auth import register
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()
    email = data.get("email", "").strip()
    if not username or len(username) < 2:
        return {"code": 1, "msg": "username too short"}
    if not password or len(password) < 4:
        return {"code": 1, "msg": "password too short"}
    r = register(username, password, email)
    if r["ok"]:
        return {"code": 0, "msg": "registered"}
    return {"code": 1, "msg": r["msg"]}

@router.get("/user/info")
async def api_user_info(token: str = ""):
    from auth import check_token, get_user_id, get_username
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    uid = get_user_id(token)
    username = get_username(token)
    from utils.database import Database
    db = Database(str(PROJ / "data" / "trading.db"))
    info = db.get_user(username)
    db.close()
    return {"code": 0, "user_id": uid, "username": username, "user": info}

@router.get("/user/keys")
async def api_get_keys(token: str = ""):
    from auth import check_token, get_user_id
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    uid = get_user_id(token)
    db = Database(str(PROJ / "data" / "trading.db"))
    keys = db.get_user_api_keys(uid)
    db.close()
    return {"code": 0, "keys": keys}

@router.post("/user/keys")
async def api_save_key(data: dict, token: str = ""):
    from auth import check_token, get_user_id
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    uid = get_user_id(token)
    db = Database(str(PROJ / "data" / "trading.db"))
    r = db.save_api_key(uid, data["api_key"], data["api_secret"], data["passphrase"], data.get("alias", ""))
    db.close()
    if r["ok"]:
        return {"code": 0, "key_id": r["key_id"]}
    return {"code": 1, "msg": r["msg"]}

@router.get("/user/strategies")
async def api_get_strategies(token: str = ""):
    from auth import check_token, get_user_id
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    uid = get_user_id(token)
    from utils.database import Database
    from core.process_manager import ProcessManager
    db = Database(str(PROJ / "data" / "trading.db"))
    pm = ProcessManager()
    strategies = pm.list_user_strategies(uid, db)
    db.close()
    return {"code": 0, "strategies": strategies}

@router.post("/user/strategies")
async def api_create_strategy(data: dict, token: str = ""):
    from auth import check_token, get_user_id
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    uid = get_user_id(token)
    db = Database(str(PROJ / "data" / "trading.db"))
    r = db.create_strategy(uid, data["api_key_id"], data["symbol"],
                          name=data.get("name", ""),
                          leverage=int(data.get("leverage", 3)),
                          base_position_usdt=float(data.get("base_position_usdt", 5)),
                          max_add_layers=int(data.get("max_add_layers", 6)),
                          add_step=float(data.get("add_step", 0.003)),
                          add_multiplier=float(data.get("add_multiplier", 1.25)),
                          first_tp_ratio=float(data.get("first_tp_ratio", 0.0065)),
                          final_tp_ratio=float(data.get("final_tp_ratio", 0.013)),
                          max_daily_loss=float(data.get("max_daily_loss", 20)),
                          max_total_loss=float(data.get("max_total_loss", 50)),
                          max_drawdown=float(data.get("max_drawdown", 15)),
                          max_margin_ratio=float(data.get("max_margin_ratio", 0.5)))
    db.close()
    if r["ok"]:
        return {"code": 0, "strategy_id": r["strategy_id"]}
    return {"code": 1, "msg": r["msg"]}



@router.post("/user/strategies/{sid}/start")
async def api_start_strategy(sid: int, token: str = ""):
    from auth import check_token, get_user_id
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    uid = get_user_id(token)
    from utils.database import Database
    from core.process_manager import ProcessManager
    from utils.database import Database
    db = Database(str(PROJ / "data" / "trading.db"))
    # Get user strategy
    strategies = db.get_user_strategies(uid)
    strategy = None
    for s in strategies:
        if s["id"] == sid:
            strategy = s
            break
    if not strategy:
        db.close()
        return {"code": 1, "msg": "strategy not found"}
    # Get user API keys
    keys = db.get_user_api_keys(uid)
    api_key_obj = None
    for k in keys:
        if k["id"] == strategy.get("api_key_id"):
            api_key_obj = k
            break
    db.close()
    if not api_key_obj:
        return {"code": 1, "msg": "API key not found, save API key first"}
    # Get decrypted API key data
    key_data = db.get_user_api_key_data(api_key_obj["id"])
    if not key_data.get("ok"):
        return {"code": 1, "msg": key_data.get("msg", "API key data not found")}
    pm = ProcessManager()
    db3 = Database(str(PROJ / "data" / "trading.db"))
    result = pm.start(sid, uid, db3, key_data["api_key"], key_data["api_secret"], key_data["passphrase"], strategy)
    db3.close()
    if result.get("ok"):
        return {"code": 0, "pid": result["pid"], "msg": f"started (PID {result['pid']})"}
    return {"code": 1, "msg": result.get("msg", "start failed")}

@router.post("/user/strategies/{sid}/stop")
async def api_stop_strategy(sid: int, token: str = ""):
    from auth import check_token, get_user_id
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    uid = get_user_id(token)
    from utils.database import Database
    from core.process_manager import ProcessManager
    from utils.database import Database
    db = Database(str(PROJ / "data" / "trading.db"))
    pm = ProcessManager()
    result = pm.stop(sid, db)
    if not result.get("ok"):
        db.update_strategy_status(sid, "stopped")
    db.close()
    if result.get("ok"):
        return {"code": 0, "msg": result.get("msg", "stopped")}
    return {"code": 1, "msg": result.get("msg", "not running")}

@router.get("/user/strategies/{sid}/status")
async def api_strategy_status(sid: int, token: str = ""):
    from auth import check_token, get_user_id
    if not check_token(token):
        raise HTTPException(401, "unauthorized")
    uid = get_user_id(token)
    from utils.database import Database
    from core.process_manager import ProcessManager
    from utils.database import Database
    db = Database(str(PROJ / "data" / "trading.db"))
    pm = ProcessManager()
    status = pm.status(sid, db)
    db.close()
    return {"code": 0, "status": status}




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


@router.get("/user/notifications")
async def api_get_notifications(token: str = ""):
    from auth import check_token, get_user_id
    if not check_token(token): raise HTTPException(401, "unauthorized")
    uid = get_user_id(token)
    from utils.database import Database
    db = Database(str(PROJ / "data" / "trading.db"))
    rows = db._conn.execute(
        "SELECT id,ts,title,content,strategy_id,is_read FROM notifications WHERE user_id=? ORDER BY ts DESC LIMIT 50",
        (uid,)
    ).fetchall()
    db.close()
    cols = ["id","ts","title","content","strategy_id","is_read"]
    return {"code": 0, "notifications": [dict(zip(cols, r)) for r in rows]}

@router.post("/user/notifications/{nid}/read")
async def api_read_notification(nid: int, token: str = ""):
    from auth import check_token
    if not check_token(token): raise HTTPException(401, "unauthorized")
    from utils.database import Database
    db = Database(str(PROJ / "data" / "trading.db"))
    db._conn.execute("UPDATE notifications SET is_read=1 WHERE id=?", (nid,))
    db._conn.commit(); db.close()
    return {"code": 0, "msg": "read"}

@router.get("/user/notifications/unread-count")
async def api_unread_count(token: str = ""):
    from auth import check_token, get_user_id
    if not check_token(token): raise HTTPException(401, "unauthorized")
    uid = get_user_id(token)
    from utils.database import Database
    db = Database(str(PROJ / "data" / "trading.db"))
    cnt = db._conn.execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", (uid,)
    ).fetchone()[0]
    db.close()
    return {"code": 0, "count": cnt}


@router.get("/app")
async def multi_app():
    from fastapi.responses import HTMLResponse
    html_path = Path(__file__).resolve().parent / "static" / "multi.html"
    if html_path.exists():
        return HTMLResponse(html_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>App not found</h1>")
@router.get("/account")
async def get_account_status():
    import yaml, json
    try:
        cfg = yaml.safe_load(open("config/config.yaml"))
        pw = ""
        try:
            pw = json.load(open("web/web_config.json")).get("api_password","")
        except:
            pass
        from api.okx_client import OKXClient
        from api.crypto_utils import CredentialManager
        cm = CredentialManager(cfg)
        if pw: cm.set_password(pw)
        keys = cm.load()
        client = OKXClient(keys)
    except Exception as e:
        return {"code":-1,"error":str(e)}
    bal, pos = {}, []
    try:
        r = client._call(client._account.get_account_balance)
        for d in r.get("data",[{}])[0].get("details",[]):
            if d.get("ccy")=="USDT":
                bal = {"eq":float(d["eq"]),"avail":float(d["availBal"]),"frozen":float(d["frozenBal"])}
    except: pass
    try:
        r2 = client._call(client._account.get_positions, instId="CRV-USDT-SWAP")
        for p in r2.get("data",[]):
            if abs(float(p.get("pos",0)))>0:
                pos.append({"side":p["posSide"],"qty":float(p["pos"]),"entry":float(p["avgPx"]),"upnl":float(p.get("upl",0))})
    except: pass
    pid = ""
    try: pid = open("data/run.pid").read().strip()
    except: pass
    return {"code":0,"data":{"pid":pid,"running":bool(pid),"balance":bal,"positions":pos}}

@router.get("/orders")
async def get_orders(token: str = ""):
    from auth import check_token
    if not check_token(token):
        return {"code": 401, "msg": "unauthorized"}
    import yaml, json
    try:
        cfg = yaml.safe_load(open("config/config.yaml"))
        pw = json.load(open("web/web_config.json")).get("api_password","")
        from api.okx_client import OKXClient
        from api.crypto_utils import CredentialManager
        cm = CredentialManager(cfg)
        if pw: cm.set_password(pw)
        keys = cm.load()
        client = OKXClient(keys)
        # Get pending orders
        orders = client.get_order_list(instId="CRV-USDT-SWAP", state="live")
        return {"code": 0, "orders": orders}
    except Exception as e:
        return {"code": -1, "error": str(e)}
