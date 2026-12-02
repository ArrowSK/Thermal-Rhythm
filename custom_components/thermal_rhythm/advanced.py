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
    if None in values or role not in ("heat","cool"):
        return None
    target,actual,offset,threshold=values
    if offset<0 or threshold<=0:
        return None
    delta=(target-actual)*(1 if role=="heat" else -1)
    if delta>=threshold:
        return target+offset*(1 if role=="heat" else -1)
    return target

def parse_adjustments(value):
    """Restricted declarative weekly rules; no templates or arbitrary actions."""
    from .input_limits import strict_json,check_structure
    from datetime import time
    if isinstance(value,str):
        if len(value)>20000:
            raise ValueError("adjustments too large")
        value=strict_json(value or "[]")
    check_structure(value)
    if not isinstance(value,list) or len(value)>100:
        raise ValueError("invalid rules")
    result=[]
    for rule in value:
        if not isinstance(rule,dict) or set(rule)-{"days","time","comfort","eco"}:
            raise ValueError("invalid rule")
        days=rule.get("days",list(range(7)))
        if not isinstance(days,list) or not 1<=len(days)<=7 or any(type(d) is not int or not 0<=d<=6 for d in days):
            raise ValueError("invalid weekdays")
        clock=time.fromisoformat(rule["time"])
        if clock.tzinfo is not None or not any(k in rule for k in ("comfort","eco")):
            raise ValueError("invalid rule time or target")
        output={"days":sorted(set(days)),"time":clock.isoformat()}
        for key in ("comfort","eco"):
            if key in rule:
                n=finite_number(rule[key])
                if n is None or not 5<=n<=40:
                    raise ValueError("invalid rule temperature")
                output[key]=n
        result.append(output)
    return result

def adjusted_temperatures(now,comfort,eco,rules):
    """Rules apply from their local start time until midnight. Last matching rule wins."""
    from datetime import time
    for rule in sorted(rules,key=lambda r:r["time"]):
        if now.weekday() in rule["days"] and now.time()>=time.fromisoformat(rule["time"]):
            comfort=rule.get("comfort",comfort)
            eco=rule.get("eco",eco)
    if comfort is None or eco is None or not 5<=eco<=comfort<=40:
        return None,None
    return comfort,eco
