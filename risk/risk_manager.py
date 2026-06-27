from dataclasses import dataclass
from utils.logger import get_logger
from risk.black_swan import BlackSwanProtector
from risk.liquidation_guard import LiquidationGuard
from risk.total_loss_guard import TotalLossGuard

@dataclass
class RiskStatus:
    frozen: bool = False
    cooldown: float = 0
    liq: dict = None
    safe: bool = True

class RiskManager:
    def __init__(self, config, client=None):
        self.log = get_logger("risk.manager")
        self._cfg = config; self._client = client
        self._safe = True; self._reason = ""
        self.black_swan = BlackSwanProtector(config, on_trigger=self._bs)
        self.liquidation = LiquidationGuard(
            config, on_lev=self._rl, on_pos=self._rp, on_emer=self._re
        )
        self.total_loss = TotalLossGuard(config, on_stop=self._tl)

    def _bs(self):
        self._safe=False; self._reason="black_swan"
        self.log.warning("风控: 黑天鹅平仓")
        if self._client:
            try: self._client.close_all("")
            except: pass

    def _rl(self,lev):
        if not self._client: return
        try:
            s=self._cfg.get("futures",{}).get("symbol","BTC-USDT-SWAP")
            self._client.set_leverage(s,lev)
        except: pass

    def _rp(self,ratio):
        if not self._client: return
        try:
            s=self._cfg.get("futures",{}).get("symbol","BTC-USDT-SWAP")
            for p in self._client.get_positions(s):
                sz=float(p.get("pos",0))
                if sz<=0: continue
                rs=str(round(sz*ratio,4))
                sd="sell" if p["posSide"]=="long" else "buy"
                self._client.place_order(s,sd,rs,pos_side=p["posSide"],reduce_only=True)
        except: pass

    def _re(self):
        self._safe=False; self._reason="emergency"
    def _tl(self):
        self._safe=False; self._reason="total_loss"
        self.log.warning("风控: 全局止损触发")
        self.log.warning("风控: 紧急全平!")
        if self._client:
            try: self._client.close_all("")
            except: pass

    def check_all(self, risk, lev, price, prev):
        st=RiskStatus()
        self.black_swan.check(price,prev)
        st.frozen=self.black_swan.is_frozen; st.cooldown=self.black_swan.remaining
        if self.black_swan.is_frozen: self.black_swan.check_thaw()
        if self._client and not self.black_swan.is_frozen:
            self.liquidation.check_and_act(risk,lev)
        st.liq=self.liquidation.stats()
        st.safe=self._safe and not self.black_swan.is_frozen
        return st

    @property
    def halted(self): return not self._safe
    @property
    def halt_reason(self): return self._reason

    def reset(self):
        self._safe=True; self._reason=""
        self.black_swan.reset()
