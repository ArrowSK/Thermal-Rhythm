"""Server-side daily curve preview and strictly bounded editor inputs."""
from datetime import datetime,time,timedelta
from .engine import finite_number
from .rhythm import smooth_target
from .heating import in_period
from .advanced import parse_adjustments, adjusted_temperatures

CURVE_KEYS=("reference_temperature_c","sleep_temperature_c","eco_temperature_c",
    "cool_comfort_c","cool_sleep_c","cool_eco_c","wake_time","bed_time",
    "rise_minutes","fall_minutes","rhythm_enabled","weekly_adjustments")

def validate_curve(options,patch):
    if not isinstance(patch,dict) or set(patch)-set(CURVE_KEYS):
        raise ValueError("Unsupported curve setting")
    result={k:options[k] for k in CURVE_KEYS}
    result.update(patch)
    for k in CURVE_KEYS[:6]:
        n=finite_number(result[k])
        if n is None or not 5<=n<=40:
            raise ValueError("Temperature must be between 5 and 40 °C")
        result[k]=n
    if not result["eco_temperature_c"]<=result["reference_temperature_c"] or result["cool_eco_c"]<result["cool_comfort_c"]:
        raise ValueError("Comfort and Eco temperatures conflict")
    for k in ("wake_time","bed_time"):
        try:
            t=time.fromisoformat(result[k])
            if t.tzinfo is not None:
                raise ValueError()
            result[k]=t.isoformat()
        except (ValueError,TypeError):
            raise ValueError("Invalid local time") from None
    for k in ("rise_minutes","fall_minutes"):
        if type(result[k]) is not int or not 0<=result[k]<=360:
            raise ValueError("Ramp duration must be 0–360 minutes")
    if type(result["rhythm_enabled"]) is not bool:
        raise ValueError("Invalid rhythm setting")
    if result["rhythm_enabled"]:
        if smooth_target(datetime(2026,1,1,12),result["reference_temperature_c"],result["sleep_temperature_c"],
            time.fromisoformat(result["wake_time"]),time.fromisoformat(result["bed_time"]),result["rise_minutes"],result["fall_minutes"]) is None:
            raise ValueError("Daily ramps overlap or heating sleep exceeds comfort")
    try:
        result["weekly_adjustments"]=parse_adjustments(result["weekly_adjustments"])
    except (ValueError,TypeError,KeyError,OverflowError,RecursionError):
        raise ValueError("Invalid weekly temperature rules") from None
    if options["equipment_mode"] in ("combined","reversible"):
        clamp=lambda v:max(options["protected_min_c"],min(options["protected_max_c"],v)) if options["pet_guard"] else v
        pairs=[(result["reference_temperature_c"],result["cool_comfort_c"]),(result["eco_temperature_c"],result["cool_eco_c"])]
        if result["rhythm_enabled"]:
            pairs.append((result["sleep_temperature_c"],result["cool_sleep_c"]))
        if any(clamp(c)-clamp(h)<options["hvac_deadband_c"]-1e-8 for h,c in pairs):
            raise ValueError("Heating and cooling deadband is too narrow")
    # Validate fixed weekly rule combinations at every boundary, not just today.
    for weekday in range(7):
        start=datetime(2026,1,5)+timedelta(days=weekday)
        times={time()}
        times.update(time.fromisoformat(r["time"]) for r in result["weekly_adjustments"] if weekday in r["days"])
        for clock in times:
            h,e=adjusted_temperatures(datetime.combine(start.date(),clock),result["reference_temperature_c"],result["eco_temperature_c"],result["weekly_adjustments"])
            if h is None or e is None or result["rhythm_enabled"] and result["sleep_temperature_c"]>h:
                raise ValueError("Weekly rules conflict with Comfort, Eco or Sleep")
            if options["equipment_mode"] in ("combined","reversible") and any(clamp(c)-clamp(v)<options["hvac_deadband_c"]-1e-8 for v,c in ((h,result["cool_comfort_c"]),(e,result["cool_eco_c"]))):
                raise ValueError("Weekly rule violates heating/cooling deadband")
    return result

def preview_curve(options,patch,day):
    curve=validate_curve(options,patch)
    points=[]
    for minute in range(0,1441,15):
        stamp=datetime.combine(day,time())+timedelta(minutes=minute)
        heat,eco=adjusted_temperatures(stamp,curve["reference_temperature_c"],curve["eco_temperature_c"],curve["weekly_adjustments"])
        cool=curve["cool_comfort_c"]
        if curve["rhythm_enabled"]:
            args=(time.fromisoformat(curve["wake_time"]),time.fromisoformat(curve["bed_time"]),curve["rise_minutes"],curve["fall_minutes"])
            heat=smooth_target(stamp,heat,curve["sleep_temperature_c"],*args)
            cool=smooth_target(stamp,cool,curve["cool_sleep_c"],*args,cooling=True)
        elif options["daily_schedule"]:
            if not in_period(stamp.time(),time.fromisoformat(options["comfort_start"]),time.fromisoformat(options["comfort_end"])):
                heat,cool=eco,curve["cool_eco_c"]
        if options["pet_guard"]:
            clamp=lambda v:max(options["protected_min_c"],min(options["protected_max_c"],v)) if v is not None else None
            heat,cool=clamp(heat),clamp(cool)
        mode=options["equipment_mode"]
        points.append({"minute":minute,"heat":round(heat,3) if heat is not None and mode!="cooling" else None,
            "cool":round(cool,3) if cool is not None and mode!="heating" else None})
    return {"settings":curve,"points":points}
