"""Read-only, version-pinned AHC import preview. Never edits upstream automation."""
import json
import re
from dataclasses import dataclass
from .engine import finite_number
from .input_limits import strict_json,check_structure,MAX_DEPTH,MAX_NODES

UPSTREAM_VERSION = "5.5.10"
UPSTREAM_COMMIT = "ae5100c30d80825524650cbc80579c63da058ba8"
INVENTORY = {
    "input_trvs": {
        "status": "review_required",
        "note": "Selected source retained. Explicit verified multi-heating scope or shared boiler/room configuration is available; topology must be reviewed."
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
        "status": "partial_mapping",
        "note": "Optional Comfort fallback source is supported; enable dynamic fallback explicitly."
    },
    "input_temperature_comfort": {
        "status": "supported_mapping",
        "target": "comfort_temperature_entity",
        "kind": "entity",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_hvac_mode_comfort": {
        "status": "partial_mapping",
        "note": "Heating/cooling/combined/reversible coordinator uses verified supported modes; no arbitrary auto or heat_cool dispatch."
    },
    "input_temperature_eco_static": {
        "status": "supported_mapping",
        "target": "eco_temperature_c",
        "kind": "temperature",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_temperature_eco_static_entity": {
        "status": "partial_mapping",
        "note": "Optional Eco fallback source is supported; enable dynamic fallback explicitly."
    },
    "input_temperature_eco": {
        "status": "supported_mapping",
        "target": "eco_temperature_entity",
        "kind": "entity",
        "note": "Supported input mapping; review policy and protection differences."
    },
    "input_hvac_mode_eco": {
        "status": "partial_mapping",
        "note": "Eco targets and optional guarded demand/away shutdown; not an unrestricted per-profile HVAC mode selector."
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
        "note": "Select an explicit distance-and-direction pair for each person, up to two. AHC can evaluate more people; review extra devices, the threshold and the delay."
    },
    "input_proximity_duration": {
        "status": "review_required",
        "note": "Review the approach and clear delays with explicit proximity sensors; legacy AHC can delay both transitions."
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
        "status": "supported_mapping",
        "target": "room_on_seconds",
        "kind": "duration",
        "note": "Independent room presence delay is supported."
    },
    "input_presence_reaction_off_time": {
        "status": "supported_mapping",
        "target": "room_off_seconds",
        "kind": "duration",
        "note": "Independent room absence delay is supported."
    },
    "input_adjustments": {
        "status": "partial_mapping",
        "note": "Declarative weekday/time temperature rules are supported; AHC-specific modifier syntax still needs conversion."
    },
    "input_sync_adjustments_with_entities": {
        "status": "review_required",
        "note": "No automatic helper synchronization."
    },
    "input_force_max_temperature": {
        "status": "partial_mapping",
        "note": "Explicit bounded Force Max temperature input is supported; native safety and Pet Guard take precedence."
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
        "status": "partial_mapping",
        "note": "Party ends by recomputing the current schedule rather than restoring stale device state."
    },
    "input_min_instead_of_off": {
        "status": "partial_mapping",
        "note": "Heating window setback or verified shutdown; protected targets override unsafe minimums."
    },
    "input_fahrenheit": {
        "status": "review_required",
        "note": "Static temperatures converted; HA units used at runtime."
    },
    "input_reset_temperature": {
        "status": "review_required",
        "note": "Temporary manual hold expiry returns to policy without mutating external Comfort/Eco helpers; intentionally no automatic helper reset."
    },
    "input_off_if_above_room_temperature": {
        "status": "partial_mapping",
        "note": "Opt-in guarded heating demand control stops when room target is satisfied; cooling uses the existing demand arbiter."
    },
    "input_off_if_nobody_home": {
        "status": "partial_mapping",
        "note": "Optional coordinated away shutdown; verified off and known presence required; Pet Guard and configured frost demand take precedence."
    },
    "input_off_if_nobody_home_and_window_open_temp": {
        "status": "partial_mapping",
        "note": "Away shutdown also applies to known open-window policy, subject to protected demand."
    },
    "input_ui_change": {
        "status": "partial_mapping",
        "note": "Verified manual temperature holds with expiry and automatic return; no permanent synchronization to all external helpers."
    },
    "input_physical_change": {
        "status": "partial_mapping",
        "note": "Verified physical setpoint changes can create temporary holds; mode changes and ambiguous changes disarm."
    },
    "input_away_offset": {
        "status": "partial_mapping",
        "target": "away_offset_c",
        "kind": "delta",
        "note": "Away offset is available for combined and reversible systems, but a stored offset alone does not mean AHC enabled it. Review the original scheduler/presence away-mode selectors and protection limits before configuring it."
    },
    "input_away_scheduler_mode": {
        "status": "partial_mapping",
        "note": "Separate schedule-away offset is supported."
    },
    "input_away_presence_mode": {
        "status": "partial_mapping",
        "note": "Separate room-away offset is supported."
    },
    "input_away_presence_ignor_people": {
        "status": "partial_mapping",
        "note": "Optional room-away offset regardless of household absence is supported."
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
        "status": "partial_mapping",
        "note": "Optional fixed positive window setback; 0 in Thermal Rhythm means use Eco. Verified coordinator shutdown is a separate choice; do not auto-map AHC zero."
    },
    "input_window_open_temperature_number": {
        "status": "partial_mapping",
        "target": "window_temperature_entity",
        "kind": "entity",
        "note": "Related implementation exists; semantics differ, requires review."
    },
    "input_window_legacy_restore": {
        "status": "partial_mapping",
        "note": "Recompute live policy after window closure instead of restoring stale device targets."
    },
    "input_is_calibration_enabled": {
        "status": "partial_mapping",
        "note": "Generic or native calibration supported; requires explicit opt-in and device verification."
    },
    "input_calibration_key_word": {
        "status": "review_required",
        "note": "Select the actual native offset number entity; keyword guessing is intentionally not used."
    },
    "input_calibration_timeout": {
        "status": "partial_mapping",
        "note": "Configurable native calibration interval is supported; review timing semantics."
    },
    "input_calibration_delta": {
        "status": "partial_mapping",
        "note": "Configurable calibration error threshold is supported."
    },
    "input_calibration_step_size": {
        "status": "partial_mapping",
        "note": "Native number increment and bounded rounding are used rather than guessing a step."
    },
    "input_calibration_generic": {
        "status": "partial_mapping",
        "note": "Generic bounded target compensation is supported."
    },
    "input_generic_calibration_offset": {
        "status": "partial_mapping",
        "note": "Configurable maximum calibration offset is supported."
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
        "status": "partial_mapping",
        "note": "Responsive setpoints and calibration are separate; concurrent direct auxiliary modes are restricted."
    },
    "input_frost_protection_temp": {
        "status": "partial_mapping",
        "target": "frost_temperature_c",
        "kind": "temperature",
        "note": "Extended-absence heating target is available for combined and reversible systems; cooling retains its own Eco target. Independent protection limits still apply."
    },
    "input_frost_protection_duration": {
        "status": "partial_mapping",
        "target": "frost_after_hours",
        "kind": "hours",
        "note": "Extended-absence timing is available for combined and reversible systems. Review absence semantics, Eco and protection limits."
    },
    "input_liming_protection": {
        "status": "partial_mapping",
        "note": "Weekly reminder or verified manufacturer-native exercise button; never generic forced-open heating."
    },
    "input_liming_protection_day": {
        "status": "partial_mapping",
        "note": "Configurable local weekday for native exercise/reminder."
    },
    "input_liming_protection_time": {
        "status": "partial_mapping",
        "note": "Configurable local time for native exercise/reminder."
    },
    "input_liming_protection_duration": {
        "status": "partial_mapping",
        "note": "Native self-terminating exercise duration must be verified; configured quiet period is supported."
    },
    "input_liming_in_winter": {
        "status": "review_required",
        "note": "Native exercise is restricted to armed heating mode with valid policy; off-season exercise is not automated."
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
        "status": "partial_mapping",
        "note": "Optional independent outdoor activation threshold is supported for verified coordinated modes; review temperature source and policy."
    },
    "input_fallback_outside_temperature_unavailable": {
        "status": "review_required",
        "note": "Optional indoor-only fallback is supported with explicit Heating, Cooling or Year-round strategy; automatic seasons still suspend on unknown weather."
    },
    "input_temperature_off": {
        "status": "partial_mapping",
        "note": "Verified demand controller may idle with physical off; ordinary heating uses protected targets. Explicit suspension never sends a new shutdown command."
    },
    "input_mode_room_temperature": {
        "status": "partial_mapping",
        "note": "Optional independent room activation threshold is supported in coordinated scopes; review safety and topology."
    },
    "input_mode_room_temperature_threshold": {
        "status": "partial_mapping",
        "note": "Optional room activation threshold with hysteresis is supported; configure separately from the comfort target."
    },
    "input_valve_positioning_mode": {
        "status": "partial_mapping",
        "note": "Regular, optimistic and pessimistic curves supported; optional verified native valve number control."
    },
    "input_fully_open_difference": {
        "status": "partial_mapping",
        "note": "Configurable temperature deficit for maximum valve request is supported."
    },
    "input_valve_positioning_step_size": {
        "status": "partial_mapping",
        "note": "Configurable recommendation step and native device-grid rounding are supported."
    },
    "input_valve_positioning_max_opening": {
        "status": "partial_mapping",
        "note": "Configurable bounded maximum opening is supported."
    },
    "input_valve_positioning_timeout": {
        "status": "partial_mapping",
        "note": "Configurable command interval is supported; acknowledgement timeout remains fixed."
    },
    "input_valve_opening_keyword": {
        "status": "review_required",
        "note": "Explicit manufacturer-supported percentage number required; no keyword guessing."
    },
    "input_action_call_delay": {
        "status": "partial_mapping",
        "note": "Bounded acknowledged commands with built-in minimum dispatch spacing; no arbitrary inter-action sleep."
    },
    "input_startup_delay": {
        "status": "partial_mapping",
        "note": "Configurable startup grace before explicit zone arming; no automatic restart or uptime integration requirement."
    },
    "input_custom_action": {
        "status": "review_required",
        "note": "Use existing HA automations triggered by native recommendation, mode, reason or maintenance entities; arbitrary imported actions are never executed."
    },
    "input_custom_condition": {
        "status": "partial_mapping",
        "note": "Reviewed external boolean gate; arbitrary imported conditions are never executed."
    },
    "input_custom_condition_calibration": {
        "status": "partial_mapping",
        "note": "Dedicated existing boolean enable entity gates generic/native calibration independently of ordinary heating."
    },
    "input_log_level": {
        "status": "partial_mapping",
        "note": "Use HA native logger configuration rather than a second logging subsystem."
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
    if not isinstance(value,str) or re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+",value) is None:
        raise ValueError("invalid entity")
    return value

# Domain restrictions match native selectors. Existing unsupported mappings stay in review.
ENTITY_DOMAINS={
    "room_temperature_entity": ("sensor",),
    "comfort_temperature_entity": ("input_number","number","sensor"),
    "eco_temperature_entity": ("input_number","number","sensor"),
    "schedule_selector_entity": ("input_boolean","binary_sensor","input_text","input_select","sensor","input_number"),
    "guest_entity": ("input_boolean","binary_sensor","timer","switch"),
    "force_eco_entities": ("input_boolean","binary_sensor","switch"),
    "window_entities": ("binary_sensor",),
    "season_entity": ("input_boolean","binary_sensor","switch"),
}

def _validate_mapping(target,value):
    domains=ENTITY_DOMAINS.get(target)
    if domains:
        values=value if isinstance(value,list) else [value]
        if len(set(values))!=len(values) or any(v.split(".",1)[0] not in domains for v in values):
            raise ValueError("invalid entity domain or duplicate entity")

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
    if text.lstrip().startswith(("{","[")):
        try:
            return strict_json(text)
        except json.JSONDecodeError:
            pass
    # Home Assistant includes PyYAML. Reject tags, aliases and anchors.
    try:
        import yaml
        from yaml.events import AliasEvent, CollectionStartEvent, CollectionEndEvent, NodeEvent, ScalarEvent
    except ImportError as err:
        raise ValueError("invalid JSON; YAML parser unavailable") from err
    try:
        depth=count=0
        for event in yaml.parse(text,Loader=yaml.SafeLoader):
            if isinstance(event,AliasEvent) or isinstance(event,NodeEvent) and (event.anchor is not None or getattr(event,"tag",None) is not None):
                raise ValueError("YAML aliases, anchors and tags are not supported")
            if isinstance(event,CollectionStartEvent):
                depth+=1
                count+=1
            elif isinstance(event,CollectionEndEvent):
                depth-=1
            elif isinstance(event,ScalarEvent):
                count+=1
            if depth>MAX_DEPTH or count>MAX_NODES:
                raise ValueError("configuration structure too complex")
        # Inspect composed nodes before constructing Python values. YAML's
        # implicit key conversion must not merge distinct configuration fields.
        from yaml.nodes import MappingNode, SequenceNode, ScalarNode
        root=yaml.compose(text,Loader=yaml.SafeLoader)
        pending=[root] if root is not None else []
        while pending:
            node=pending.pop()
            if isinstance(node,MappingNode):
                keys=set()
                for key,value in node.value:
                    if not isinstance(key,ScalarNode) or key.tag!="tag:yaml.org,2002:str" or key.value in keys:
                        raise ValueError("invalid or duplicate key")
                    keys.add(key.value)
                    pending.append(value)
            elif isinstance(node,SequenceNode):
                pending.extend(node.value)
        result=yaml.safe_load(text)
        check_structure(result)
        return result
    except (yaml.YAMLError,TypeError,RecursionError) as err:
        raise ValueError("invalid YAML") from err

# Legacy AHC blueprint names for the same Eco inputs. The pinned upstream
# inventory remains unchanged; aliases are reviewed as input compatibility.
LEGACY_INPUT_ALIASES = {
    "input_temperature_minimum": "input_temperature_eco",
    "input_temperature_minimum_static": "input_temperature_eco_static",
}

def preview_import(text,source):
    if not isinstance(text,str) or len(text)>100000:
        raise ValueError("invalid import size")
    raw=_load(text)
    if not isinstance(raw,dict):
        raise ValueError("expected object")
    if "use_blueprint" in raw:
        wrapper=raw["use_blueprint"]
        if not isinstance(wrapper,dict) or not (str(wrapper.get("path","")).endswith("advanced_heating_control.yaml") or wrapper.get("path")=="panhans/heating_control.yaml"):
            raise ValueError("not AHC")
        raw=wrapper.get("input",{})
    if not isinstance(raw,dict):
        raise ValueError("expected AHC input object")
    fahrenheit=raw.get("input_fahrenheit") is True
    options={"control_mode":"observe"}
    mapped=[]
    review=[]
    for key,value in raw.items():
        if key=="input_away_options":
            if value not in (None,[],""):
                review.append(key+": review scheduler and presence away-mode selections; they are not imported automatically")
            continue
        canonical=LEGACY_INPUT_ALIASES.get(key,key)
        aliases=[name for name,target in LEGACY_INPUT_ALIASES.items() if target==canonical]
        if canonical in raw and any(alias in raw for alias in aliases):
            review.append(key+": duplicate Eco inputs; select the intended value manually")
            continue
        spec=INVENTORY.get(canonical)
        if spec is None:
            label=key if re.fullmatch(r"[a-zA-Z0-9_]{1,100}",key) else "Unrecognized field"
            review.append(label+": unknown upstream input")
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
            _validate_mapping(spec["target"],converted)
            options[spec["target"]]=converted
            mapped.append(key)
        except (ValueError,TypeError,OverflowError):
            review.append(key+": invalid or unsupported value")
    if options.get("eco_temperature_c",5)>options.get("reference_temperature_c",40):
        options.pop("eco_temperature_c",None)
        options.pop("reference_temperature_c",None)
        review.append("Static Comfort/Eco conflict; temperatures were not imported")
    return ImportPreview(options,tuple(mapped),tuple(review))
