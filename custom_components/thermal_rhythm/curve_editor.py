"""Server-side daily curve preview and strictly bounded editor inputs."""
from datetime import datetime,time,timedelta,timezone
from .engine import finite_number
from .rhythm import smooth_target, shifted_wake_point
from .heating import in_period
from .advanced import parse_adjustments, adjusted_temperatures, smooth_weekly_temperatures

CURVE_KEYS=("reference_temperature_c","sleep_temperature_c","eco_temperature_c",
    "cool_comfort_c","cool_sleep_c","cool_eco_c","wake_time","bed_time",
    "rise_minutes","fall_minutes","rhythm_enabled","weekly_adjustments","curve_points","continuous_curve")

def validate_curve(options,patch,preview_warnings=None):
    if not isinstance(patch,dict) or set(patch)-set(CURVE_KEYS):
        raise ValueError("Unsupported curve setting")
    result={k:options[k] for k in CURVE_KEYS if k not in ("curve_points","continuous_curve")}
    result["curve_points"]=options.get("curve_points",[])
    result["continuous_curve"]=options.get("continuous_curve",False)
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
    if type(result["continuous_curve"]) is not bool:
        raise ValueError("Invalid curve setting")
    points=result["curve_points"]
    if not isinstance(points,list) or len(points)>12:
        raise ValueError("Use at most 12 additional schedule points")
    normalized=[]
    for point in points:
        if not isinstance(point,dict) or set(point)!={"time","heat","cool","transition_minutes"}:
            raise ValueError("Each point needs a time, heating, cooling and transition duration")
        try:
            clock=time.fromisoformat(point["time"])
            heat,cool=finite_number(point["heat"]),finite_number(point["cool"])
            duration=point["transition_minutes"]
            if clock.tzinfo is not None or heat is None or cool is None or not 5<=heat<=40 or not 5<=cool<=40 or type(duration) is not int or not 0<=duration<=360:
                raise ValueError()
        except (ValueError,TypeError):
            raise ValueError("Check point time, temperatures and transition duration") from None
        normalized.append({"time":clock.isoformat(),"heat":heat,"cool":cool,"transition_minutes":duration})
    result["curve_points"]=normalized
    if result["rhythm_enabled"]:
        for cooling in (False,True):
            if smooth_target(datetime(2026,1,1,12),result["cool_comfort_c"] if cooling else result["reference_temperature_c"],result["cool_sleep_c"] if cooling else result["sleep_temperature_c"],
                time.fromisoformat(result["wake_time"]),time.fromisoformat(result["bed_time"]),result["rise_minutes"],result["fall_minutes"],cooling=cooling,extra_points=normalized,continuous_curve=result["continuous_curve"]) is None:
                raise ValueError("Schedule points or transitions overlap; check their times and durations")
    try:
        result["weekly_adjustments"]=parse_adjustments(result["weekly_adjustments"])
    except (ValueError,TypeError,KeyError,OverflowError,RecursionError):
        raise ValueError("Invalid weekly temperature rules") from None
    if options["equipment_mode"] in ("combined","reversible"):
        clamp=lambda v:max(options["protected_min_c"],min(options["protected_max_c"],v)) if options["pet_guard"] else v
        pairs=[("Daytime",result["reference_temperature_c"],result["cool_comfort_c"]),("Eco",result["eco_temperature_c"],result["cool_eco_c"])]
        if result["rhythm_enabled"]:
            pairs.append(("Sleep",result["sleep_temperature_c"],result["cool_sleep_c"]))
            pairs.extend((f"Point {index + 1} ({point['time'][:5]})",point["heat"],point["cool"]) for index,point in enumerate(normalized))
        for label,h,c in pairs:
            if options.get("season_strategy") not in ("heating","cooling") and clamp(c)-clamp(h)<options["hvac_deadband_c"]-1e-8:
                message=f"{label}: heating and cooling must be at least {options['hvac_deadband_c']:g} °C apart after protection limits."
                if preview_warnings is None and (options.get("season_strategy")!="auto" or clamp(c)<=clamp(h)):
                    raise ValueError(message)
                if preview_warnings is not None:
                    preview_warnings.append(f"{label}: the requested temperatures are closer than the normal {options['hvac_deadband_c']:g} °C gap. Seasonal coordination selects one role at a time; year-round operation requires the full gap.")
    # Validate fixed weekly rule combinations at every boundary, not just today.
    for weekday in range(7):
        start=datetime(2026,1,5)+timedelta(days=weekday)
        times={time()}
        times.update(time.fromisoformat(r["time"]) for r in result["weekly_adjustments"] if weekday in r["days"])
        for clock in times:
            h,e=adjusted_temperatures(datetime.combine(start.date(),clock),result["reference_temperature_c"],result["eco_temperature_c"],result["weekly_adjustments"])
            if h is None or e is None or result["rhythm_enabled"] and result["sleep_temperature_c"]>h:
                raise ValueError("Weekly rules conflict with Comfort, Eco or Sleep")
            if result["weekly_adjustments"] and options["equipment_mode"] in ("combined","reversible") and options.get("season_strategy") not in ("heating","cooling") and any(clamp(c)-clamp(v)<options["hvac_deadband_c"]-1e-8 for v,c in ((h,result["cool_comfort_c"]),(e,result["cool_eco_c"]))):
                message="A weekly rule leaves too little space between heating and cooling."
                if preview_warnings is None and (options.get("season_strategy")!="auto" or any(clamp(c)<=clamp(v) for v,c in ((h,result["cool_comfort_c"]),(e,result["cool_eco_c"])) )):
                    raise ValueError(message)
                if preview_warnings is not None and message not in preview_warnings:
                    preview_warnings.append(message)
    return result

def preview_curve(options,patch,day, wake_override=None, timezone_info=None, strict_dated_overrides=False):
    warnings=[]
    curve=validate_curve(options,patch,preview_warnings=warnings)
    points=[]
    # Include exact anchor times as well as regular samples. A time field can
    # contain any minute, so a regular grid alone can miss a point entirely.
    anchors=[curve["wake_time"],curve["bed_time"],*(p["time"] for p in curve["curve_points"])]
    if wake_override is not None:
        anchors.append(wake_override.clock.isoformat())
    anchor_minutes={t.hour*60+t.minute+t.second/60 for t in map(time.fromisoformat,anchors)}
    shifted_points=[]
    if wake_override is not None:
        wake=time.fromisoformat(curve["wake_time"])
        for offset in (-1,0,1):
            source_day=day+timedelta(days=offset)
            for point in curve["curve_points"]:
                original=time.fromisoformat(point["time"])
                shifted=shifted_wake_point(source_day,original,wake,wake_override)
                if shifted.date()==day and shifted!=datetime.combine(source_day,original):
                    anchor_minutes.add(shifted.hour*60+shifted.minute+shifted.second/60)
                    shifted_points.append({"from":original.isoformat(),"to":shifted.time().isoformat()})
    if timezone_info is not None:
        for anchor in map(time.fromisoformat,anchors):
            local=datetime.combine(day,anchor,tzinfo=timezone_info)
            resolved=local.astimezone(timezone.utc).astimezone(timezone_info)
            if resolved.date()==day:
                anchor_minutes.add(resolved.hour*60+resolved.minute+resolved.second/60)
    for minute in sorted(set(range(0,1441,15))|anchor_minutes):
        stamp=datetime.combine(day,time())+timedelta(minutes=minute)
        if timezone_info is not None:
            local=stamp.replace(tzinfo=timezone_info,fold=0)
            # A skipped wall time does not exist on a spring transition day.
            if local.astimezone(timezone.utc).astimezone(timezone_info).replace(tzinfo=None)!=stamp:
                points.append({"minute":minute,"heat":None,"cool":None,"skipped":True})
                continue
            stamp=local
        adjust=smooth_weekly_temperatures if curve["rhythm_enabled"] and curve["continuous_curve"] and curve["curve_points"] else adjusted_temperatures
        heat,eco=adjust(stamp,curve["reference_temperature_c"],curve["eco_temperature_c"],curve["weekly_adjustments"])
        cool=curve["cool_comfort_c"]
        if curve["rhythm_enabled"]:
            args=(time.fromisoformat(curve["wake_time"]),time.fromisoformat(curve["bed_time"]),curve["rise_minutes"],curve["fall_minutes"],wake_override)
            heat=smooth_target(stamp,heat,curve["sleep_temperature_c"],*args,extra_points=curve["curve_points"],continuous_curve=curve["continuous_curve"],strict_dated_overrides=strict_dated_overrides)
            cool=smooth_target(stamp,cool,curve["cool_sleep_c"],*args,cooling=True,extra_points=curve["curve_points"],continuous_curve=curve["continuous_curve"],strict_dated_overrides=strict_dated_overrides)
        elif options["daily_schedule"]:
            if not in_period(stamp.time(),time.fromisoformat(options["comfort_start"]),time.fromisoformat(options["comfort_end"])):
                heat,cool=eco,curve["cool_eco_c"]
        if options["pet_guard"]:
            clamp=lambda v:max(options["protected_min_c"],min(options["protected_max_c"],v)) if v is not None else None
            heat,cool=clamp(heat),clamp(cool)
        mode=options["equipment_mode"]
        points.append({"minute":minute,"heat":round(heat,3) if heat is not None and mode!="cooling" else None,
            "cool":round(cool,3) if cool is not None and mode!="heating" else None})
    result={"settings":curve,"points":points,"warnings":warnings}
    if shifted_points:
        result["alarm_shifted_points"]=shifted_points
    if timezone_info is not None:
        start=datetime.combine(day,time(),tzinfo=timezone_info).astimezone(timezone.utc)
        end=datetime.combine(day+timedelta(days=1),time(),tzinfo=timezone_info).astimezone(timezone.utc)
        hours=(end-start).total_seconds()/3600
        if hours<24:
            result["timeline_note"]="Clock change: the skipped local hour has no plotted values."
        elif hours>24:
            result["timeline_note"]="Clock change: the repeated local hour is shown only for its first occurrence."
    return result
