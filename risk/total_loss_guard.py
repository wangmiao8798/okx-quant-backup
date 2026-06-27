"""全局止损：总亏损达到阈值时停止交易"""
import time
from utils.logger import get_logger

class TotalLossGuard:
    def __init__(self, config, on_stop=None):
        self.log = get_logger("risk.totalloss")
        rc = config.get("risk", {}).get("stop_loss", {})
        self._enabled = rc.get("enabled", True)
        self._pct = rc.get("total_loss_pct", 12)
        self._cool = rc.get("cooldown_seconds", 600)
        self._on_stop = on_stop
        self._frozen = False
        self._since = 0.0
        self._initial_eq = 0.0

    def set_initial_equity(self, eq: float):
        self._initial_eq = eq

    def check(self, current_eq: float) -> bool:
        """检查总亏损，返回True=安全，False=触发止损"""
        if not self._enabled or self._initial_eq <= 0:
            return True
        now = time.time()
        if self._frozen:
            if now - self._since >= self._cool:
                self._frozen = False
                self._initial_eq = current_eq
                self.log.info("止损冷却结束，重置追踪")
            return True
        if current_eq <= 0:
            return True
        loss_pct = max(0, (self._initial_eq - current_eq) / self._initial_eq * 100)
        if loss_pct >= self._pct:
            self._frozen = True
            self._since = now
            self.log.warning(f"全局止损触发: 亏损{loss_pct:.1f}% >= {self._pct}%")
            if self._on_stop:
                self._on_stop()
            return False
        return True

    @property
    def halted(self):
        return self._frozen
