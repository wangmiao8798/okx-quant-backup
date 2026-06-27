"""SQLite 数据存储：交易记录 + 权益快照"""
import sqlite3, json, threading, os, time
from typing import List, Dict, Optional


class Database:
    def __init__(self, db_path: str = "data/trading.db"):
        os.makedirs(os.path.dirname(db_path) if os.path.dirname(db_path) else ".", exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._lock = threading.Lock()
        self._init_tables()

    def _init_tables(self):
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts INTEGER, strategy TEXT, side TEXT,
                    symbol TEXT, price REAL, quantity REAL,
                    cost REAL, pnl REAL, fee REAL,
                    order_id TEXT
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS equity (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts INTEGER, equity REAL,
                    usdt REAL, btc REAL, btc_price REAL
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS strategy_status (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts INTEGER, strategy TEXT, state TEXT
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS strategy_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    strategy TEXT, symbol TEXT, pid INTEGER,
                    status TEXT DEFAULT "running",
                    start_ts INTEGER, heartbeat_ts INTEGER,
                    config TEXT
                )
            """)
            cur.execute("CREATE INDEX IF NOT EXISTS idx_trades_ts ON trades(ts)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_equity_ts ON equity(ts)")
        try:
            cur.execute("CREATE TABLE IF NOT EXISTS notifications (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, ts INTEGER NOT NULL, title TEXT, content TEXT, strategy_id INTEGER DEFAULT 0, is_read INTEGER DEFAULT 0)")
        except:
            pass
            try:
                cur.execute('''
                    CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE NOT NULL,
                        password_hash TEXT NOT NULL,
                        email TEXT,
                        created_ts INTEGER,
                        last_login_ts INTEGER
                    )
                ''')
                cur.execute('''
                    CREATE TABLE IF NOT EXISTS user_api_keys (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        exchange TEXT DEFAULT "okx",
                        api_key_enc TEXT NOT NULL,
                        api_secret_enc TEXT NOT NULL,
                        passphrase_enc TEXT NOT NULL,
                        alias TEXT,
                        created_ts INTEGER,
                        FOREIGN KEY(user_id) REFERENCES users(id)
                    )
                ''')
                cur.execute('''
                    CREATE TABLE IF NOT EXISTS user_strategies (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        api_key_id INTEGER NOT NULL,
                        name TEXT,
                        symbol TEXT NOT NULL,
                        leverage INTEGER DEFAULT 3,
                        base_position_usdt REAL DEFAULT 5,
                        max_add_layers INTEGER DEFAULT 6,
                        add_step REAL DEFAULT 0.003,
                        add_multiplier REAL DEFAULT 1.25,
                        first_tp_ratio REAL DEFAULT 0.0065,
                        final_tp_ratio REAL DEFAULT 0.013,
                        max_margin_ratio REAL DEFAULT 0.5,
                        status TEXT DEFAULT "stopped",
                        pid INTEGER,
                        created_ts INTEGER,
                        started_ts INTEGER,
                        FOREIGN KEY(user_id) REFERENCES users(id),
                        FOREIGN KEY(api_key_id) REFERENCES user_api_keys(id)
                    )
                ''')
            except:
                pass
            self._conn.commit()
        print(f"Database ready")

    def add_trade(self, ts: int, strategy: str, side: str, symbol: str,
                  price: float, quantity: float, cost: float = 0.0,
                  pnl: float = 0.0, fee: float = 0.0, order_id: str = ""):
        with self._lock:
            self._conn.execute(
                "INSERT INTO trades(ts,strategy,side,symbol,price,quantity,cost,pnl,fee,order_id) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (ts, strategy, side, symbol, price, quantity, cost, pnl, fee, order_id)
            )
            self._conn.commit()

    def add_equity(self, ts: int, equity: float,
                   usdt: float = 0, btc: float = 0, btc_price: float = 0):
        with self._lock:
            self._conn.execute(
                "INSERT INTO equity(ts,equity,usdt,btc,btc_price) VALUES(?,?,?,?,?)",
                (ts, equity, usdt, btc, btc_price)
            )
            self._conn.commit()

    def add_strategy_state(self, ts: int, strategy: str, state: dict):
        with self._lock:
            self._conn.execute(
                "INSERT INTO strategy_status(ts,strategy,state) VALUES(?,?,?)",
                (ts, strategy, json.dumps(state))
            )
            self._conn.commit()

    def get_recent_trades(self, limit: int = 30) -> List[Dict]:
        rows = self._conn.execute(
            "SELECT * FROM trades ORDER BY ts DESC LIMIT ?", (limit,)
        ).fetchall()
        cols = ["id","ts","strategy","side","symbol","price","quantity","cost","pnl","fee","order_id"]
        return [dict(zip(cols, r)) for r in rows]

    def get_equity_curve(self, since_ts: int = 0) -> List[Dict]:
        rows = self._conn.execute(
            "SELECT ts,equity FROM equity WHERE ts > ? ORDER BY ts", (since_ts,)
        ).fetchall()
        return [{"ts": r[0], "equity": r[1]} for r in rows]

    def get_trade_summary(self) -> Dict:
        total = self._conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
        wins = self._conn.execute("SELECT COUNT(*) FROM trades WHERE pnl > 0").fetchone()[0]
        gross_pnl = self._conn.execute("SELECT COALESCE(SUM(pnl),0) FROM trades").fetchone()[0]
        return {
            "total_trades": total,
            "wins": wins,
            "losses": total - wins,
            "total_pnl": round(gross_pnl, 2),
        }

    def save_state(self, strategy: str, state: dict):
        import json
        with self._lock:
            self._conn.execute(
                "INSERT INTO strategy_status(ts,strategy,state) VALUES(?,?,?)",
                (int(time.time()*1000), strategy, json.dumps(state))
            )
            self._conn.commit()

    def load_state(self, strategy: str) -> dict:
        row = self._conn.execute(
            "SELECT state FROM strategy_status WHERE strategy=? ORDER BY ts DESC LIMIT 1",
            (strategy,)
        ).fetchone()
        import json
        return json.loads(row[0]) if row else {}

    def start_run(self, strategy: str, symbol: str, pid: int, config: str = "") -> int:
        pid = int(pid)
        """创建运行记录, 返回run_id"""
        ts = int(time.time() * 1000)
        cur = self._conn.execute(
            "INSERT INTO strategy_runs(strategy,symbol,pid,status,start_ts,heartbeat_ts,config) "
            "VALUES(?,?,?,'running',?,?,?)",
            (strategy, symbol, pid, ts, ts, config)
        )
        self._conn.commit()
        return cur.lastrowid

    def stop_run(self, run_id: int):
        """停止运行记录"""
        self._conn.execute(
            "UPDATE strategy_runs SET status='stopped',heartbeat_ts=? WHERE id=?",
            (int(time.time() * 1000), run_id)
        )
        self._conn.commit()

    def update_heartbeat(self, run_id: int):
        """更新心跳"""
        self._conn.execute(
            "UPDATE strategy_runs SET heartbeat_ts=? WHERE id=?",
            (int(time.time() * 1000), run_id)
        )
        self._conn.commit()

    def get_active_runs(self, strategy: str = "") -> list:
        """获取正在运行的实例"""
        if strategy:
            rows = self._conn.execute(
                "SELECT * FROM strategy_runs WHERE strategy=? AND status='running'", (strategy,)
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM strategy_runs WHERE status='running'"
            ).fetchall()
        cols = ["id","strategy","symbol","pid","status","start_ts","heartbeat_ts","config"]
        return [dict(zip(cols, r)) for r in rows]

    def stop_all_runs(self, strategy: str = ""):
        """停止所有运行实例"""
        ts = int(time.time() * 1000)
        if strategy:
            self._conn.execute(
                "UPDATE strategy_runs SET status='stopped',heartbeat_ts=? WHERE strategy=? AND status='running'",
                (ts, strategy)
            )
        else:
            self._conn.execute(
                "UPDATE strategy_runs SET status='stopped',heartbeat_ts=? WHERE status='running'",
                (ts,)
            )
        self._conn.commit()


    def _hash_password(self, password: str) -> str:
        import hashlib
        return hashlib.sha256(password.encode()).hexdigest()

    def seed_admin(self):
        with self._lock:
            row = self._conn.execute("SELECT id FROM users WHERE username=?", ("admin",)).fetchone()
            if row:
                return
            import time
            self._conn.execute(
                "INSERT INTO users(username, password_hash, email, created_ts) VALUES(?,?,?,?)",
                ("admin", self._hash_password("q98056q"), "admin@local", int(time.time()))
            )
            self._conn.commit()

    def verify_user(self, username: str, password: str) -> dict:
        self.seed_admin()
        row = self._conn.execute(
            "SELECT id, password_hash FROM users WHERE username=?", (username,)
        ).fetchone()
        if not row:
            return {"ok": False, "msg": "user not found"}
        if row[1] == self._hash_password(password):
            return {"ok": True, "user_id": row[0]}
        return {"ok": False, "msg": "wrong password"}

    def register_user(self, username: str, password: str, email: str = "") -> dict:
        self.seed_admin()
        try:
            import time
            self._conn.execute(
                "INSERT INTO users(username, password_hash, email, created_ts) VALUES(?,?,?,?)",
                (username, self._hash_password(password), email, int(time.time()))
            )
            self._conn.commit()
            return {"ok": True, "msg": "registered"}
        except Exception as e:
            return {"ok": False, "msg": str(e)}

    def get_user(self, username: str) -> dict:
        row = self._conn.execute(
            "SELECT id, username, email FROM users WHERE username=?", (username,)
        ).fetchone()
        if not row:
            return {"ok": False}
        return {"ok": True, "user_id": row[0], "username": row[1], "email": row[2]}

    def get_user_strategies(self, user_id: int) -> list:
        rows = self._conn.execute(
            "SELECT * FROM user_strategies WHERE user_id=?", (user_id,)
        ).fetchall()
        cols = ["id","user_id","api_key_id","name","symbol","leverage","base_position_usdt",
                "max_add_layers","add_step","add_multiplier","first_tp_ratio","final_tp_ratio",
                "max_margin_ratio","status","pid","created_ts","started_ts"]
        return [dict(zip(cols, r)) for r in rows]

    def create_strategy(self, user_id: int, api_key_id: int, symbol: str,
                        name: str = "", leverage: int = 3, base_position_usdt: float = 5,
                        max_add_layers: int = 6, add_step: float = 0.003,
                        add_multiplier: float = 1.25, first_tp_ratio: float = 0.0065,
                        final_tp_ratio: float = 0.013, max_margin_ratio: float = 0.5,
                        max_daily_loss: float = 20.0, max_total_loss: float = 50.0,
                        max_drawdown: float = 15.0) -> dict:
        try:
            import time
            ts = int(time.time())
            cur = self._conn.execute(
                "INSERT INTO user_strategies(user_id, api_key_id, name, symbol, leverage, "
                "base_position_usdt, max_add_layers, add_step, add_multiplier, "
                "first_tp_ratio, final_tp_ratio, max_margin_ratio, status, created_ts) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'stopped',?)",
                (user_id, api_key_id, name, symbol, leverage, base_position_usdt,
                 max_add_layers, add_step, add_multiplier, first_tp_ratio, final_tp_ratio,
                 max_margin_ratio, ts)
            )
            self._conn.commit()
            return {"ok": True, "strategy_id": cur.lastrowid}
        except Exception as e:
            return {"ok": False, "msg": str(e)}

    def update_strategy_status(self, strategy_id: int, status: str):
        self._conn.execute(
            "UPDATE user_strategies SET status=? WHERE id=?", (status, strategy_id)
        )
        self._conn.commit()

    def get_user_api_keys(self, user_id: int) -> list:
        rows = self._conn.execute(
            "SELECT id, exchange, alias, created_ts FROM user_api_keys WHERE user_id=?", (user_id,)
        ).fetchall()
        cols = ["id","exchange","alias","created_ts"]
        return [dict(zip(cols, r)) for r in rows]

    def create_api_key(self, user_id: int, exchange: str, api_key: str,
                       api_secret: str, passphrase: str, alias: str = "") -> dict:
        try:
            import time
            from utils.crypto import UserCrypto
            cur = self._conn.execute(
                "INSERT INTO user_api_keys(user_id, exchange, api_key_enc, api_secret_enc, "
                "passphrase_enc, alias, created_ts) VALUES(?,?,?,?,?,?,?)",
                (user_id, exchange, UserCrypto.encrypt(api_key), UserCrypto.encrypt(api_secret), UserCrypto.encrypt(passphrase), alias, int(time.time()))
            )
            self._conn.commit()
            return {"ok": True, "api_key_id": cur.lastrowid}
        except Exception as e:
            return {"ok": False, "msg": str(e)}


    def get_user_api_key_data(self, key_id: int) -> dict:
        rows = self._conn.execute(
            "SELECT api_key_enc, api_secret_enc, passphrase_enc FROM user_api_keys WHERE id=?",
            (key_id,)
        ).fetchone()
        if not rows:
            return {"ok": False, "msg": "key not found"}
        try:
            from utils.crypto import UserCrypto
            return {"ok": True,
                    "api_key": UserCrypto.decrypt(rows[0]),
                    "api_secret": UserCrypto.decrypt(rows[1]),
                    "passphrase": UserCrypto.decrypt(rows[2])}
        except Exception as e:
            return {"ok": False, "msg": f"decrypt failed: {e}"}

    def close(self):
        self._conn.close()
