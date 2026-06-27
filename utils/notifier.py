"""通知模块 - 邮件发送 + 站内通知存储"""
import smtplib, time, json
from email.mime.text import MIMEText

class Notifier:
    def __init__(self, config_path="/opt/okx_quant/config/config.yaml"):
        self._cfg = {}
        try:
            import yaml
            self._cfg = yaml.safe_load(open(config_path)).get("notify", {}).get("email", {})
        except: pass

    def send_email(self, subject: str, body: str) -> bool:
        if not self._cfg.get("enabled"): return False
        try:
            msg = MIMEText(body, "plain", "utf-8")
            msg["Subject"] = subject
            msg["From"] = self._cfg.get("email", "")
            msg["To"] = self._cfg.get("to", "")
            with smtplib.SMTP_SSL(self._cfg.get("smtp_server","smtp.qq.com"),
                                  int(self._cfg.get("smtp_port",465))) as s:
                s.login(self._cfg.get("email",""), self._cfg.get("password",""))
                s.send_message(msg)
            return True
        except Exception as e:
            print(f"[通知] 邮件发送失败: {e}")
            return False

    def send(self, msg: str):
        self.send_email("[量化] 系统通知", msg)

    def notify(self, user_id: int, title: str, content: str, strategy_id: int = 0):
        """发送通知: 存储到DB + 尝试发邮件"""
        try:
            from utils.database import Database
            db = Database("data/trading.db")
            ts = int(time.time() * 1000)
            db._conn.execute(
                "INSERT INTO notifications(user_id,ts,title,content,strategy_id,is_read) VALUES(?,?,?,?,?,0)",
                (user_id, ts, title, content, strategy_id)
            )
            db._conn.commit()
            db.close()
        except: pass
        self.send_email(f"[量化] {title}", content)
