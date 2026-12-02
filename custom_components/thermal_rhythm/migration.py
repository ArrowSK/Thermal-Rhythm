"""Read-only, version-pinned AHC import preview. Never edits upstream automation."""
import json
from dataclasses import dataclass
from .engine import finite_number

UPSTREAM_VERSION = "5.5.10"
UPSTREAM_COMMIT = "ae5100c30d80825524650cbc80579c63da058ba8"
INVENTORY = {
    "input_trvs": {
        "status": "review_required",
        "note": "Selected climate retained; additional devices need review."
    },
    "input_temperature_sensor": {
        "status": "supported_mapping",
        "target": "room_temperature_entity",
        "kind": "entity",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_temperature_comfort_static": {
        "status": "supported_mapping",
        "target": "reference_temperature_c",
        "kind": "temperature",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_temperature_comfort_static_entity": {
        "status": "review_required",
        "note": "Dynamic fallback chain not imported; unknown input suspends."
    },
    "input_temperature_comfort": {
        "status": "supported_mapping",
        "target": "comfort_temperature_entity",
        "kind": "entity",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_hvac_mode_comfort": {
        "status": "review_required",
        "note": "Review explicit equipment ownership and HVAC modes."
    },
    "input_temperature_eco_static": {
        "status": "supported_mapping",
        "target": "eco_temperature_c",
        "kind": "temperature",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_temperature_eco_static_entity": {
        "status": "review_required",
        "note": "Dynamic fallback chain not imported; unknown input suspends."
    },
    "input_temperature_eco": {
        "status": "supported_mapping",
        "target": "eco_temperature_entity",
        "kind": "entity",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_hvac_mode_eco": {
        "status": "review_required",
        "note": "Review explicit equipment ownership and HVAC modes."
    },
    "input_schedulers": {
        "status": "partial_mapping",
        "target": "schedule_entities",
        "kind": "list",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_scheduler_selector": {
        "status": "supported_mapping",
        "target": "schedule_selector_entity",
        "kind": "entity",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_persons": {
        "status": "partial_mapping",
        "target": "presence_entities",
        "kind": "list",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_people_entering_home_duration": {
        "status": "partial_mapping",
        "target": "presence_on_seconds",
        "kind": "duration",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_people_leaving_home_duration": {
        "status": "partial_mapping",
        "target": "presence_off_seconds",
        "kind": "duration",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_mode_guest": {
        "status": "supported_mapping",
        "target": "guest_entity",
        "kind": "entity",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_proximity": {
        "status": "review_required",
        "note": "Select explicit distance and direction sensors instead of a device ID."
    },
    "input_proximity_duration": {
        "status": "review_required",
        "note": "Review timing with explicit proximity sensors."
    },
    "input_proximity_distance": {
        "status": "review_required",
        "note": "Review distance units with explicit proximity sensors."
    },
    "input_presence_sensor": {
        "status": "partial_mapping",
        "target": "room_presence_entities",
        "kind": "list",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_scheduler_presence": {
        "status": "partial_mapping",
        "target": "room_presence_schedule",
        "kind": "entity",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_presence_reaction_on_time": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_presence_reaction_off_time": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_adjustments": {
        "status": "review_required",
        "note": "Per-day/time modifiers not yet implemented."
    },
    "input_sync_adjustments_with_entities": {
        "status": "review_required",
        "note": "No automatic helper synchronization."
    },
    "input_force_max_temperature": {
        "status": "review_required",
        "note": "No direct force-max valve operation."
    },
    "input_force_eco_temperature": {
        "status": "supported_mapping",
        "target": "force_eco_entities",
        "kind": "list",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_mode_party": {
        "status": "partial_mapping",
        "target": "party_entities",
        "kind": "list",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_temperature_party": {
        "status": "partial_mapping",
        "target": "party_temperature_entity",
        "kind": "entity",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_party_legacy_restore": {
        "status": "review_required",
        "note": "Normal policy resumes after party."
    },
    "input_min_instead_of_off": {
        "status": "review_required",
        "note": "Protected setpoint or confirmed shutdown semantics differ."
    },
    "input_fahrenheit": {
        "status": "review_required",
        "note": "Static temperatures converted; HA units used at runtime."
    },
    "input_reset_temperature": {
        "status": "review_required",
        "note": "No automatic resetting of external helpers."
    },
    "input_off_if_above_room_temperature": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_off_if_nobody_home": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_off_if_nobody_home_and_window_open_temp": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_ui_change": {
        "status": "review_required",
        "note": "Manual setpoint change disarms control."
    },
    "input_physical_change": {
        "status": "review_required",
        "note": "Manual setpoint change disarms control."
    },
    "input_away_offset": {
        "status": "partial_mapping",
        "target": "away_offset_c",
        "kind": "delta",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_away_scheduler_mode": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_away_presence_mode": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_away_presence_ignor_people": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_windows": {
        "status": "supported_mapping",
        "target": "window_entities",
        "kind": "list",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_windows_reaction_time_open": {
        "status": "supported_mapping",
        "target": "window_on_seconds",
        "kind": "duration",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_windows_reaction_time_close": {
        "status": "supported_mapping",
        "target": "window_off_seconds",
        "kind": "duration",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_window_open_temperature": {
        "status": "review_required",
        "note": "Zero/off semantics not imported; protected Eco default."
    },
    "input_window_open_temperature_number": {
        "status": "partial_mapping",
        "target": "window_temperature_entity",
        "kind": "entity",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_window_legacy_restore": {
        "status": "review_required",
        "note": "Normal policy recalculated."
    },
    "input_is_calibration_enabled": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_calibration_key_word": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_calibration_timeout": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_calibration_delta": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_calibration_step_size": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_calibration_generic": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_generic_calibration_offset": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_aggressive_mode_range": {
        "status": "partial_mapping",
        "target": "responsive_threshold_c",
        "kind": "delta",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_aggressive_mode_offset": {
        "status": "partial_mapping",
        "target": "responsive_offset_c",
        "kind": "delta",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_aggressive_mode_calibration": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_frost_protection_temp": {
        "status": "partial_mapping",
        "target": "frost_temperature_c",
        "kind": "temperature",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_frost_protection_duration": {
        "status": "partial_mapping",
        "target": "frost_after_hours",
        "kind": "hours",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_liming_protection": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_liming_protection_day": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_liming_protection_time": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_liming_protection_duration": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_liming_in_winter": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_mode_winter": {
        "status": "supported_mapping",
        "target": "season_entity",
        "kind": "entity",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_invert_winter_mode_value": {
        "status": "supported_mapping",
        "target": "season_invert",
        "kind": "boolean",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_mode_outside_temperature": {
        "status": "partial_mapping",
        "target": "outdoor_temperature_entity",
        "kind": "entity",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_mode_outside_temperature_threshold": {
        "status": "review_required",
        "note": "Outdoor preference differs from hard enable threshold."
    },
    "input_fallback_outside_temperature_unavailable": {
        "status": "review_required",
        "note": "Unknown outdoor state suspends automatic coordinated demand."
    },
    "input_temperature_off": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_mode_room_temperature": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_mode_room_temperature_threshold": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_valve_positioning_mode": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_fully_open_difference": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_valve_positioning_step_size": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_valve_positioning_max_opening": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_valve_positioning_timeout": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_valve_opening_keyword": {
        "status": "review_required",
        "note": "Device-specific control deferred; use external verified controller."
    },
    "input_action_call_delay": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_startup_delay": {
        "status": "review_required",
        "note": "No automatic equivalent; review before migration."
    },
    "input_custom_action": {
        "status": "review_required",
        "note": "Imported arbitrary actions never executed."
    },
    "input_custom_condition": {
        "status": "review_required",
        "note": "Use a reviewed external gate."
    },
    "input_custom_condition_calibration": {
        "status": "review_required",
        "note": "No imported arbitrary conditions."
    },
    "input_log_level": {
        "status": "review_required",
        "note": "Use native HA logger."
    }
}

@dataclass(frozen=True)
class ImportPreview:
    options: dict
    mapped: tuple
    review: tuple

def _entity(value):
    if isinstance(value,list) and len(value)==1:
        value=value[0]
    if not isinstance(value,str) or "." not in value or any(c.isspace() for c in value):
        raise ValueError("invalid entity")
    return value

def _convert(value,kind,fahrenheit):
    if kind=="entity":
        return _entity(value)
    if kind=="list":
        return [_entity(v) for v in (value if isinstance(value,list) else [value])]
    if kind=="boolean":
        if not isinstance(value,bool):
            raise ValueError("invalid boolean")
        return value
    if kind in ("duration","hours"):
        if not isinstance(value,dict) or set(value)-{"days","hours","minutes","seconds"}:
            raise ValueError("invalid duration")
        total=0
        for key,mult in (("days",86400),("hours",3600),("minutes",60),("seconds",1)):
            n=finite_number(value.get(key,0))
            if n is None or n<0:
                raise ValueError("invalid duration")
            total+=n*mult
        n=total/3600 if kind=="hours" else total
        if n!=int(n) or n>(720 if kind=="hours" else 7200):
            raise ValueError("duration requires manual review")
        return int(n)
    n=finite_number(value)
    if n is None:
        raise ValueError("invalid temperature")
    if kind=="temperature":
        n=(n-32)*5/9 if fahrenheit else n
        if not 5<=n<=40:
            raise ValueError("temperature outside supported range")
    elif kind=="delta":
        n=n*5/9 if fahrenheit else n
        if not 0<=n<=10:
            raise ValueError("invalid offset")
    return round(n,4)

def _load(text):
    try:
        return json.loads(text)
    except (ValueError,RecursionError):
        pass
    # Home Assistant includes PyYAML. Reject tags, aliases and anchors.
    try:
        import yaml
        from yaml.tokens import AliasToken, AnchorToken, TagToken
    except ImportError as err:
        raise ValueError("invalid JSON; YAML parser unavailable") from err
    try:
        if any(isinstance(token,(AliasToken,AnchorToken,TagToken)) for token in yaml.scan(text)):
            raise ValueError("YAML aliases, anchors and tags are not supported")
        class UniqueLoader(yaml.SafeLoader):
            pass
        def mapping(loader,node):
            result={}
            for key_node,value_node in node.value:
                key=loader.construct_object(key_node)
                if not isinstance(key,str) or key in result:
                    raise ValueError("invalid or duplicate key")
                result[key]=loader.construct_object(value_node)
            return result
        UniqueLoader.add_constructor("tag:yaml.org,2002:map",mapping)
        return yaml.load(text,Loader=UniqueLoader)
    except (yaml.YAMLError,TypeError,RecursionError) as err:
        raise ValueError("invalid YAML") from err

def preview_import(text,source):
    if not isinstance(text,str) or len(text)>100000:
        raise ValueError("invalid import size")
    raw=_load(text)
    if not isinstance(raw,dict):
        raise ValueError("expected object")
    if "use_blueprint" in raw:
        wrapper=raw["use_blueprint"]
        if not isinstance(wrapper,dict) or not str(wrapper.get("path","")).endswith("advanced_heating_control.yaml"):
            raise ValueError("not AHC")
        raw=wrapper.get("input",{})
    if not isinstance(raw,dict):
        raise ValueError("expected AHC input object")
    fahrenheit=raw.get("input_fahrenheit") is True
    options={"control_mode":"observe"}
    mapped=[]
    review=[]
    for key,value in raw.items():
        spec=INVENTORY.get(key)
        if spec is None:
            review.append(str(key)[:100]+": unknown upstream input")
            continue
        if key=="input_trvs":
            try:
                ids=_convert(value,"list",False)
                if ids!=[source]:
                    review.append(key+": selected climate retained; additional devices need review")
                else:
                    mapped.append(key)
            except ValueError:
                review.append(key+": invalid climate selection")
            continue
        if value is None or value==[] or value=="":
            continue
        if "target" not in spec:
            review.append(key+": "+spec["note"])
            continue
        try:
            converted=_convert(value,spec["kind"],fahrenheit)
            if spec["status"]!="supported_mapping":
                review.append(key+": "+spec["note"])
                continue
            options[spec["target"]]=converted
            mapped.append(key)
        except (ValueError,TypeError,OverflowError):
            review.append(key+": invalid or unsupported value")
    if options.get("eco_temperature_c",5)>options.get("reference_temperature_c",40):
        options.pop("eco_temperature_c",None)
        options.pop("reference_temperature_c",None)
        review.append("Static Comfort/Eco conflict; temperatures were not imported")
    return ImportPreview(options,tuple(mapped),tuple(review))
