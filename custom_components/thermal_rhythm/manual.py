"""Pure manual temperature hold and gradual release; no equipment authorization."""
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from .engine import finite_number

POLICIES=("duration_or_bed","duration","bedtime","next_period","nightly","permanent")
ORDINARY=("comfort_schedule","adaptive_rhythm","eco_schedule","away","forced_comfort","party")

def next_boundary(now,anchors):
    """Return next local calendar anchor timestamp, never a past instant."""
    if now.tzinfo is None:
        raise ValueError("timezone required")
    choices=[]
    for offset in range(8):
        day=now.date()+timedelta(days=offset)
        for anchor in anchors:
            clock=anchor.clock if hasattr(anchor,"clock") else anchor
            if getattr(anchor,"day",None) not in (None,day):
                continue
            stamp=datetime.combine(day,clock,tzinfo=now.tzinfo).timestamp()
            if stamp>now.timestamp():
                choices.append(stamp)
    return min(choices) if choices else None

def expiry(now,policy,minutes,bed,periods,reset):
    if policy not in POLICIES or type(minutes) is not int or not 1<=minutes<=1440:
        raise ValueError("invalid manual override policy")
    duration=now.timestamp()+minutes*60
    if policy=="permanent":
        return None
    if policy=="duration":
        return duration
    anchors=(bed if isinstance(bed,list) else [bed]) if policy in ("bedtime","duration_or_bed") else periods if policy=="next_period" else [reset]
    boundary=next_boundary(now,anchors)
    if boundary is None:
        return duration
    return min(duration,boundary) if policy=="duration_or_bed" else boundary

@dataclass
class ManualOverride:
    role: str | None=None
    target: float | None=None
    started: float | None=None
    until: float | None=None
    release_minutes: int=30
    changes: list=field(default_factory=list)
    status: str="inactive"

    def clear(self,reason="inactive"):
        self.role=self.target=self.started=self.until=None
        self.status=reason

    def begin(self,role,target,now,until,release_minutes):
        target=finite_number(target)
        if role not in ("heat","cool") or target is None or not 5<=target<=40 or not 0<=release_minutes<=120:
            return False
        if until is not None and (finite_number(until) is None or until<=now):
            return False
        self.changes=[t for t in self.changes if 0<=now-t<300]
        if len(self.changes)>=6:
            self.clear("repeated_external_changes")
            return False
        self.changes.append(now)
        self.role,self.target,self.started,self.until,self.release_minutes=role,target,now,until,release_minutes
        self.status="holding"
        return True

    def apply(self,role,base,now,allowed=True):
        if self.role!=role or self.target is None:
            return base
        if self.until is not None and now>=self.until+self.release_minutes*60:
            self.clear("expired")
            return base
        if not allowed or base is None:
            self.status="paused"
            return base
        if self.until is None or now<self.until:
            self.status="holding"
            return self.target
        self.status="returning"
        f=min(1,max(0,(now-self.until)/(self.release_minutes*60)))
        return self.target+(base-self.target)*(f*f*(3-2*f))

    def snapshot(self):
        if self.role is None:
            return {}
        return {"role":self.role,"target":self.target,"started":self.started,
                "until":self.until,"release_minutes":self.release_minutes}

    def restore(self,data,now):
        if not isinstance(data,dict):
            return False
        role=data.get("role")
        target=finite_number(data.get("target"))
        started=finite_number(data.get("started"))
        until=data.get("until")
        release=data.get("release_minutes")
        if (role not in ("heat","cool") or target is None or not 5<=target<=40
                or started is None or started>now or type(release) is not int or not 0<=release<=120):
            return False
        if until is not None:
            until=finite_number(until)
            if until is None or until<=started or until+release*60<=now:
                return False
        self.role,self.target,self.started,self.until,self.release_minutes=role,target,started,until,release
        self.status="restored_disarmed"
        return True
