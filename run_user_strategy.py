#!/usr/bin/env python3
"""
用户策略运行入口 —— 被 ProcessManager 调用启动
从数据库读取用户策略配置和API密钥，创建独立运行实例
"""
import sys, os, json, time, argparse
from pathlib import Path

PROJ = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJ))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy-id", type=int, required=True)
    parser.add_argument("--user-dir", type=str, required=True)
    parser.add_argument("--log-file", type=str, default="")
    args = parser.parse_args()

    user_dir = Path(args.user_dir)
    cfg_file = user_dir / "config.json"
    key_file = user_dir / "keys.json"

    # 读取配置
    if not cfg_file.exists():
        print(f"[错误] 策略配置不存在: {cfg_file}")
        sys.exit(1)
    with open(cfg_file) as f:
        config = json.load(f)

    # 读取API密钥
    if not key_file.exists():
        print(f"[错误] API密钥文件不存在: {key_file}")
        sys.exit(1)
    with open(key_file) as f:
        keys = json.load(f)

    # 写入 config.yaml (main.py 需要 yaml 格式)
    import yaml
    yaml_cfg = {
        "exchange": {"okx": {
            "flag": "0",
            "key_file": str(user_dir / "keys.enc"),
            "proxy": config.get("proxy", "")
        }},
        "futures_hedge": {
            "enabled": True,
            "symbol": config.get("symbol", "CRV-USDT-SWAP"),
            "leverage": config.get("leverage", 3),
            "margin_mode": "cross",
            "base_position_usdt": config.get("base_position_usdt", 5),
            "add_step": config.get("add_step", 0.003),
            "add_multiplier": config.get("add_multiplier", 1.25),
            "max_add_layers": config.get("max_add_layers", 6),
            "first_tp_ratio": config.get("first_tp_ratio", 0.0065),
            "final_tp_ratio": config.get("final_tp_ratio", 0.013),
            "max_margin_ratio": config.get("max_margin_ratio", 0.5),
            "max_short_pos": config.get("max_short_pos", 10),
        }
    }
    yaml_path = user_dir / "config.yaml"
    with open(yaml_path, "w") as f:
        yaml.dump(yaml_cfg, f, default_flow_style=False)

    # 使用 CredentialManager 加密保存API密钥
    from api.crypto_utils import CredentialManager
    cm = CredentialManager(yaml_cfg)
    pw_path = user_dir / "api_pwd.txt"
    if pw_path.exists():
        pw = pw_path.read_text().strip()
    else:
        # 生成随机密码并存储
        import secrets
        pw = secrets.token_hex(16)
        pw_path.write_text(pw)
    cm.set_password(pw)
    cm.save(keys["api_key"], keys["api_secret"], keys["passphrase"])
    print(f"[OK] API密钥已加密保存到 {yaml_cfg['exchange']['okx']['key_file']}")

    # 设置日志路径
    if args.log_file:
        log_path = Path(args.log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

    # 导入并启动引擎
    print(f"[OK] 启动用户策略 #{args.strategy_id} - {config.get('symbol', '?')}")
    from strategies.futures_hedge import MainEngine
    engine = MainEngine(str(yaml_path), {
        "api_key": keys["api_key"],
        "api_secret": keys["api_secret"],
        "passphrase": keys["passphrase"],
        "flag": "0"
    })
    engine.run()
