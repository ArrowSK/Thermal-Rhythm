"""Pure heating policy and conservative command acknowledgement guard."""
from dataclasses import dataclass
from datetime import time
from .engine import finite_number

@dataclass(frozen=True)
class Policy:
    target_c: float | None
    reason: str
    permits_write: bool

def in_period(now: time, start: time, end: time) -> bool:
    """Local wall-clock schedule, including periods crossing midnight."""
    if start == end:
        return True
    return start <= now < end if start < end else now >= start or now < end

def policy(comfort: float, eco: float, *, scheduled: bool | None = True,
           presence: tuple[str, ...] = (), windows: tuple[str, ...] = (),
           season: str = "on", hold: str = "off", profile: str = "auto") -> Policy:
    """Never infer absence or closed windows from unknown inputs."""
    c, e = finite_number(comfort), finite_number(eco)
    if c is None or e is None or not 5 <= e <= c <= 40:
        return Policy(None, "invalid_configuration", False)
    if hold != "off":
        return Policy(None, "manual_hold" if hold == "on" else "hold_unknown", False)
    if season != "on":
        return Policy(None, "season_disabled" if season == "off" else "season_unknown", False)
    if any(w not in ("on", "off") for w in windows):
        return Policy(None, "window_unknown", False)
    if "on" in windows:
        return Policy(e, "window_open", True)
    if profile == "eco":
        return Policy(e, "forced_eco", True)
    if profile == "comfort":
        return Policy(c, "forced_comfort", True)
    if profile != "auto":
        return Policy(None, "invalid_profile", False)
    if "home" not in presence:
        if any(s in ("unknown", "unavailable", "") for s in presence):
            return Policy(None, "presence_unknown", False)
        if presence:
            return Policy(e, "away", True)
    if scheduled is None:
        return Policy(None, "schedule_unknown", False)
    return Policy(c if scheduled else e, "comfort_schedule" if scheduled else "eco_schedule", True)

def same(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and abs(a-b) < 0.0001

@dataclass
class CommandGuard:
    """One outstanding request; never retry unconfirmed commands."""
    armed: bool = False
    baseline: float | None = None
    pending: float | None = None
    sent_at: float | None = None
    status: str = "disarmed"

    def arm(self, observed: float | None) -> bool:
        if observed is None or self.pending is not None:
            return False
        self.armed, self.baseline, self.status = True, observed, "armed"
        return True

    def stop(self, reason: str = "disarmed") -> None:
        self.armed = False
        self.status = reason
        self.pending = None
        self.baseline = None

    def inspect(self, observed: float | None, now: float) -> bool:
        if not self.armed:
            return False
        if observed is None:
            self.stop("target_unavailable")
            return False
        if self.pending is not None:
            if same(observed, self.pending):
                self.baseline, self.pending, self.status = observed, None, "acknowledged"
            elif not same(observed, self.baseline):
                self.stop("external_change")
                return False
            elif self.sent_at is not None and now - self.sent_at >= 90:
                self.stop("ack_timeout")
                return False
            else:
                self.status = "awaiting_ack"
                return False
        if not same(observed, self.baseline):
            self.stop("external_change")
            return False
        return True

    def ready(self, desired: float, observed: float, now: float) -> bool:
        if not self.inspect(observed, now) or same(desired, observed):
            return False
        if self.sent_at is not None and now - self.sent_at < 60:
            self.status = "rate_limited"
            return False
        self.pending, self.sent_at, self.status = desired, now, "awaiting_ack"
        return True
