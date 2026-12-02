"""Bounded TRV recommendations. No implicit valve or maintenance actuation."""
from datetime import time, timedelta
from .engine import finite_number, reference_target
from .rhythm import protected_target

def calibration_offset(room, reported, existing, limit, threshold, sign=1):
    """Reported thermostat temperature must already include the existing offset."""
    room,reported,existing,limit,threshold=map(finite_number,(room,reported,existing,limit,threshold))
    if None in (room,reported,existing,limit,threshold) or not 0<limit<=5 or threshold<=0 or sign not in (-1,1):
        return None
    if abs(existing)>limit:
        return None
    error=room-reported
    if abs(error)<threshold:
        return existing
    return max(-limit,min(limit,existing+sign*error))

def compensated_target(target,room,reported,limit):
    target,room,reported,limit=map(finite_number,(target,room,reported,limit))
    if None in (target,room,reported,limit) or not 0<limit<=5:
        return None
    return target+max(-limit,min(limit,reported-room))

def valve_target(target,room,full_difference,maximum,step,curve):
    target,room,full_difference,maximum,step=map(finite_number,(target,room,full_difference,maximum,step))
    if None in (target,room,full_difference,maximum,step) or full_difference<=0 or not 0<maximum<=100 or step<=0 or curve not in ("regular","optimistic","pessimistic"):
        return None
    fraction=max(0,min(1,(target-room)/full_difference))
    exponent={"regular":1,"optimistic":2,"pessimistic":0.5}[curve]
    return reference_target(maximum*fraction**exponent,0,maximum,step).target

def maintenance_due(now,weekday,clock,allowed_minutes=15):
    """Calendar reminder, never a request to force open a valve."""
    if type(weekday) is not int or not 0<=weekday<=6 or not 1<=allowed_minutes<=60:
        return False
    try:
        start=now.replace(hour=0,minute=0,second=0,microsecond=0)
        t=time.fromisoformat(clock)
        if t.tzinfo is not None:
            return False
        start=start.replace(hour=t.hour,minute=t.minute,second=t.second)
    except (ValueError,TypeError):
        return False
    return now.weekday()==weekday and start<=now<start+timedelta(minutes=allowed_minutes)
