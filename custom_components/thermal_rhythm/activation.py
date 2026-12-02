"""Optional activation thresholds, separate from normal comfort demand."""
from .engine import finite_number
from .environment import HVACAdvice

POLICIES=("off","outdoor","room","both")

def configuration_valid(o,coordinated):
    mode=o.get("activation_policy","off")
    if mode=="off":
        return True
    outside=finite_number(o.get("activation_outdoor_threshold_c"))
    room=finite_number(o.get("activation_room_threshold_c"))
    return (mode in POLICIES and coordinated and o.get("control_mode")!="compatibility"
        and bool(o.get("room_temperature_entity")) and outside is not None and -10<=outside<=40
        and room is not None and 5<=room<=40
        and (mode not in ("outdoor","both") or bool(o.get("outdoor_temperature_entity")))
        and (mode not in ("room","both") or not o.get("shared_heat_room_entities"))
        and type(o.get("activation_weather_fallback")) is bool
        and (not o["activation_weather_fallback"] or (mode in ("outdoor","both")
            and o.get("season_strategy") in ("heating","cooling","year_round"))))

def restrict_demand(advice,indoor,outdoor,previous,options,*,essential=False):
    """Thresholds restrict demand, never create it or grant authorization."""
    mode=options.get("activation_policy","off")
    if mode=="off":
        return advice,True
    if not configuration_valid(options,True):
        return HVACAdvice("idle","activation_configuration_invalid"),False
    indoor,outdoor=finite_number(indoor),finite_number(outdoor)
    if indoor is None:
        return HVACAdvice("idle","activation_room_unknown"),False
    if mode in ("outdoor","both") and outdoor is None and not options["activation_weather_fallback"]:
        return HVACAdvice("idle","activation_outdoor_unknown"),False
    if essential or advice.reason in ("protected_low","protected_high") or advice.mode=="idle":
        return advice,True
    tolerance=finite_number(options.get("demand_tolerance_c"))
    if tolerance is None or tolerance<0:
        return HVACAdvice("idle","activation_configuration_invalid"),False
    # Retain active demand across a small hysteresis band. New demand needs
    # the configured threshold; protection and ordinary demand are unchanged.
    margin=tolerance if previous==advice.mode else 0
    def allowed(value,threshold):
        return value<threshold+margin if advice.mode=="heat" else value>threshold-margin
    if mode in ("outdoor","both") and outdoor is not None and not allowed(outdoor,finite_number(options["activation_outdoor_threshold_c"])):
        return HVACAdvice("idle","outdoor_activation_threshold"),True
    if mode in ("room","both") and not allowed(indoor,finite_number(options["activation_room_threshold_c"])):
        return HVACAdvice("idle","room_activation_threshold"),True
    return advice,True
