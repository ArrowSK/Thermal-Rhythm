"""Advanced policy inputs, with conservative unknown-state handling."""
from dataclasses import dataclass
from .engine import finite_number

@dataclass
class DelayedState:
    stable: bool | None = None
    candidate: bool | None = None
    since: float = 0

    def update(self,value,now,on_delay=0,off_delay=0):
        if value is None:
            self.stable=self.candidate=None
            return None
        if value!=self.candidate:
            self.candidate=value
            self.since=now
        delay=on_delay if value else off_delay
        if now-self.since>=delay:
            self.stable=value
        return self.stable

def aggregate(values):
    """Known true wins; otherwise unknown prevents assuming false."""
    if True in values:
        return True
    if None in values:
        return None
    return False

def select_schedule(ids,states,names,choice=None):
    if not ids:
        return None
    if choice is None:
        return aggregate([{"on":True,"off":False}.get(states.get(e)) for e in ids])
    if choice in ("on","off"):
        index=1 if choice=="on" else 0
        if len(ids)!=2:
            return None
        entity=ids[index]
    else:
        number=finite_number(choice)
        if number is not None and number.is_integer():
            index=int(number)-1
            if not 0<=index<len(ids):
                return None
            entity=ids[index]
        else:
            query=str(choice).strip().casefold()
            if not query or query in ("unknown","unavailable"):
                return None
            exact=[e for e in ids if query in (e.casefold(),names.get(e,"").casefold())]
            match=exact or [e for e in ids if query in names.get(e,"").casefold()]
            if len(match)!=1:
                return None
            entity=match[0]
    return {"on":True,"off":False}.get(states.get(entity))

def proximity_home(distance,direction,threshold):
    value=finite_number(distance)
    limit=finite_number(threshold)
    if value is None or value<0 or limit is None or limit<0 or direction in (None,"unknown","unavailable"):
        return None
    return value<=limit and direction in ("towards","arrived")

def bounded_adjustment(target,actual,offset,threshold,role="heat"):
    """Optional responsive setpoint adjustment; never a direct valve command."""
    values=list(map(finite_number,(target,actual,offset,threshold)))
    if None in values or offset<0 or threshold<=0 or role not in ("heat","cool"):
        return None
    target,actual,offset,threshold=values
    delta=(target-actual)*(1 if role=="heat" else -1)
    if delta>=threshold:
        return target+offset*(1 if role=="heat" else -1)
    return target
