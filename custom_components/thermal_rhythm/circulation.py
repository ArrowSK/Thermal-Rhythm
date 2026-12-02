"""Pure circulation policy and acknowledged on/off ownership; no HVAC demand."""
from dataclasses import dataclass
from .engine import finite_number

def request_fan(mode,*,occupied,allow_empty=False,quiet=False,safe=True,indoor=None,
                comfort=25,gradient=None,threshold=2,hysteresis=0.5,running=False,
                hvac_active=None):
    if mode=="off":
        return False,"disabled"
    if not safe or quiet:
        return False,"safety_or_quiet"
    if occupied is None:
        return False,"occupancy_unknown"
    if mode=="comfort":
        if not occupied:
            return False,"unoccupied"
        t,c=map(finite_number,(indoor,comfort))
        return (t is not None and c is not None and t>=c-(hysteresis if running else 0),"comfort")
    if not occupied and not allow_empty:
        return False,"unoccupied"
    if mode=="follow":
        return hvac_active is True,"hvac_follow" if hvac_active is not None else "activity_unknown"
    if mode=="balance":
        g,limit,h=map(finite_number,(gradient,threshold,hysteresis))
        if None in (g,limit,h) or not 0<h<limit:
            return False,"gradient_invalid"
        return g>=limit-(h if running else 0),"temperature_balance"
    return False,"invalid_mode"

@dataclass
class FanSession:
    baseline: str | None=None
    pending: str | None=None
    sent: float | None=None
    started: float | None=None
    owned: bool=False
    blocked: bool=False
    expired: bool=False
    status: str="idle"

    def reset(self):
        self.baseline=self.pending=None
        self.sent=self.started=None
        self.owned=self.blocked=self.expired=False
        self.status="idle"

    def step(self,observed,want,now,max_runtime,enabled):
        """No takeover of manually running fans; no retries on uncertain IR."""
        if self.blocked:
            return None
        if observed not in ("on","off"):
            self.blocked=True
            self.status="unavailable"
            return None
        if self.baseline is None:
            self.baseline=observed
            if observed=="on":
                self.blocked=True
                self.status="manual_on"
                return None
        if self.pending:
            if now-self.sent>=90:
                self.blocked=True
                self.status="ack_timeout"
                return None
            if observed!=self.pending:
                return None
            self.baseline=observed
            self.owned=observed=="on"
            self.started=self.sent if self.owned else None
            self.pending=None
        elif observed!=self.baseline:
            self.blocked=True
            self.status="manual_override"
            return None
        if self.owned and self.started is not None and now-self.started>=max_runtime:
            self.expired=True
        if not want and not self.owned:
            self.expired=False
        desired="on" if enabled and want and not self.expired else "off"
        if desired==observed:
            self.status="circulating" if self.owned else "runtime_limit" if self.expired else "idle"
            return None
        if desired=="off" and not self.owned:
            return None
        if self.sent is not None and now-self.sent<30 and desired=="on":
            return None
        self.pending=desired
        self.sent=now
        self.status="starting" if desired=="on" else "stopping"
        return desired
