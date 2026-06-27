import time
from utils.logger import get_logger

class LiquidationGuard:
    def __init__(self, config, on_lev=None, on_pos=None, on_emer=None):
        self.log = get_logger("risk.liquidation")
        lc = config.get("risk",{}).get("liquidation",{})
        self._enabled = lc.get("enabled",True)
        self._safety = lc.get("safety_margin_rate",0.5)
        self._step = lc.get("leverage_step",1)
        self._rr = lc.get("reduce_position_ratio",0.25)
        self._emer = lc.get("emergency_margin_rate",0.2)
        self._on_lev = on_lev; self._on_pos = on_pos; self._on_emer = on_emer
        self._acts = {"lev":0,"pos":0,"emer":0}
        self._last = 0

    def check_and_act(self, risk, cur_lev):
        if not self._enabled: return None
        now = time.time()
        if now-self._last < 60: return None
        m = risk.get("margin",0); n = risk.get("notional",0)
        if m<=0 or n<=0: return None
        r = m/n
        self.log.info(f"风控: margin_rate={r:.4f}")
        if r < self._emer:
            self.log.warning(f"紧急全平! rate={r:.4f}")
            self._acts["emer"]+=1; self._last=now
            if self._on_emer: self._on_emer()
            return "emergency"
        if r < self._safety:
            new = max(1,cur_lev-self._step)
            self.log.warning(f"降杠杆: {cur_lev}x->{new}x")
            self._acts["lev"]+=1; self._last=now
            if self._on_lev: self._on_lev(new)
            return f"lev_{new}x"
        if r < self._safety*1.5:
            self.log.info(f"减仓{self._rr*100:.0f}%")
            self._acts["pos"]+=1; self._last=now
            if self._on_pos: self._on_pos(self._rr)
            return f"reduce_{self._rr:.0%}"
        return None

    def stats(self): return dict(self._acts)
