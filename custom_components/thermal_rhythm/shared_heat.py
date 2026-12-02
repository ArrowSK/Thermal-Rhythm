"""Read-only room demand aggregation; the existing coordinator owns the boiler."""
from dataclasses import dataclass
from .engine import finite_number
from .coordination import demand
from .environment import HVACAdvice

@dataclass(frozen=True)
class Room:
    temperature: float
    target: float | None
    enabled: bool

def aggregate_heat(rooms, target, season, previous, *, tolerance, margin, lower=None, upper=None, ventilating=False):
    """Common schedule caps local demand; independent local valves remain authoritative."""
    target=finite_number(target)
    if lower is not None or upper is not None:
        lower,upper=finite_number(lower),finite_number(upper)
        if lower is None or upper is None or lower>=upper:
            return HVACAdvice("idle","invalid_protection"),False
    if target is None or not rooms or season not in ("winter","summer","transition"):
        return HVACAdvice("idle","shared_room_inputs_unknown"),False
    if any(finite_number(r.temperature) is None or type(r.enabled) is not bool
           or r.enabled and finite_number(r.target) is None for r in rooms):
        return HVACAdvice("idle","shared_room_inputs_unknown"),False
    if upper is not None and any(r.temperature>=upper for r in rooms):
        return HVACAdvice("idle","shared_room_upper_limit"),True
    decisions=[]
    for room in rooms:
        if not room.enabled:
            continue
        local=min(target,room.target)
        if lower is not None:
            local=max(lower,min(upper,local))
        decisions.append(demand(room.temperature,local,None,season,previous,
            tolerance=tolerance,margin=margin,lower=lower,upper=upper,
            ventilating=ventilating,heat_enabled=True,cool_enabled=False))
    if any(a.reason=="protected_low" for a in decisions):
        return HVACAdvice("heat","protected_low"),True
    if any(a.mode=="heat" for a in decisions):
        return HVACAdvice("heat","shared_room_heat_demand"),True
    return HVACAdvice("idle","shared_rooms_satisfied"),True

def compatible(options):
    """Explicit supported topology; no new actuator path or automatic valve control."""
    rooms=options.get("shared_heat_room_entities",[])
    return (isinstance(rooms,list) and 1<=len(rooms)<=20
        and all(isinstance(e,str) and e.startswith("climate.") for e in rooms)
        and len(set(rooms))==len(rooms)
        and options.get("climate_entity") not in rooms
        and options.get("equipment_mode")=="heating"
        and options.get("control_mode")!="compatibility"
        and not any(options.get(k) for k in ("additional_heating_entities","additional_cooling_entities",
            "backup_heat_entity","backup_cool_entity","cooling_peer_entity","manual_override_enabled",
            "valve_control","maintenance_native"))
        and options.get("calibration_mode")=="off"
        and options.get("responsive_offset_c",0)==0
        and bool(options.get("room_temperature_entity")) and bool(options.get("heat_activity_entity"))
        and options.get("space_heating_off_safe") is True
        and options.get("shared_heat_verified") is True)
