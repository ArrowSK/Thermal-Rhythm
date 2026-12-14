"""Bounded household preferences, using the existing config entry and guards.

No new entities, actuator services or independent settings store.
"""
from copy import deepcopy
from .engine import finite_number
from .curve_editor import validate_curve
from .coordination import standby_configuration_valid
from .activation import configuration_valid

KEYS=("season_strategy","pet_guard","protected_min_c","protected_max_c",
      "pet_guard_cross_season","rhythm_enabled","frost_temperature_c")
BOOL_KEYS={"pet_guard","pet_guard_cross_season","rhythm_enabled"}
TEMPERATURE_KEYS={"protected_min_c","protected_max_c","frost_temperature_c"}

def preferences(options):
    return {key:options[key] for key in KEYS}

def validate_preferences(z,patch):
    if not isinstance(patch,dict) or not patch or set(patch)-set(KEYS):
        raise ValueError("Unsupported household setting")
    clean={}
    for key,value in patch.items():
        if key in BOOL_KEYS:
            if type(value) is not bool:
                raise ValueError("Expected a boolean setting")
        elif key in TEMPERATURE_KEYS:
            if type(value) not in (int,float) or finite_number(value) is None or not 5<=value<=40:
                raise ValueError("Temperature must be between 5 and 40 °C")
            value=float(value)
        elif value not in ("auto","heating","cooling","year_round","suspended"):
            raise ValueError("Unknown seasonal strategy")
        clean[key]=value
    o={**z.options,**clean}
    if o["protected_min_c"]>=o["protected_max_c"]:
        raise ValueError("Pet Guard minimum must be below its maximum")
    if (o["pet_guard"] or o["frost_always_enabled"]) and not o.get("room_temperature_entity"):
        raise ValueError("Configure a room temperature sensor first")
    if o["pet_guard"] and o["frost_temperature_c"]>o["protected_min_c"]:
        raise ValueError("Frost protection cannot exceed the Pet Guard minimum")
    if o["frost_temperature_c"]!=z.options["frost_temperature_c"] and o["equipment_mode"]=="cooling":
        raise ValueError("Frost protection requires heating equipment")
    if not o["pet_guard"] and (o["control_mode"]=="emergency_only" or o["emergency_fixed_heater"]
            or o["allow_heat_only_recovery"] or o["allow_reported_emergency_recovery"] or o["allow_reported_cooling_recovery"] or o.get("allow_heat_resume_after_ac_off")
            or any(o[role+"_standby_policy"]=="protected" for role in ("heat","cool"))):
        raise ValueError("Pet Guard is required by the configured reserve, recovery or standby policy. Review advanced settings first.")
    if (o["allow_reported_emergency_recovery"] or o["allow_reported_cooling_recovery"] or o.get("allow_heat_resume_after_ac_off")) and not o["pet_guard_cross_season"]:
        raise ValueError("Cross-season Pet Guard is required by reported-state emergency recovery")
    if o["season_strategy"]=="auto" and (o["equipment_mode"]!="heating" or o["heating_demand_control"]
            or o["shared_heat_room_entities"]) and o["control_mode"]!="emergency_only" and not o.get("outdoor_temperature_entity"):
        raise ValueError("Configure an outdoor temperature sensor before selecting Auto season")
    if not configuration_valid(o,z.coordinator is not None):
        raise ValueError("The selected season conflicts with the configured activation policy")
    if z.coordinator and not standby_configuration_valid(o,z.coordinator.primary_roles):
        raise ValueError("The selected protection settings conflict with native standby")
    if o["season_strategy"]=="suspended" and (z.active_guard.armed or z.restart.auto_requested or z.emergency.armed):
        raise ValueError("Turn zone automatic control off before selecting suspended season")
    hold=z.manual.hold
    if o["pet_guard"] and hold.role and hold.target is not None and not o["protected_min_c"]<=hold.target<=o["protected_max_c"]:
        raise ValueError("Resume the schedule before changing limits outside the active temporary target")
    # Retain exactly the existing schedule and its validation rules.
    validate_curve(o,{},preview_warnings=[] if o["control_mode"] in ("observe","emergency_only") else None)
    return {k:v for k,v in clean.items() if z.options[k]!=v}

async def apply_preferences(z,original,patch):
    """Update ordinary preferences under the same lock as equipment evaluation.

    A successful edit keeps the existing guard and ownership. Rebind only a
    settled journal to the new exact fingerprint; interrupted writes never
    inherit permission. A storage error closes runtime authority.
    """
    async with z.lock:
        if z.closed or not z.configuration_current or z.restart.stopping:
            raise ValueError("Zone configuration changed; reopen the settings")
        if original!=preferences(z.options):
            raise ValueError("Settings changed elsewhere; reopen the settings")
        changes=validate_preferences(z,patch)
        if not changes:
            return preferences(z.options)
        await apply_validated_changes_locked(z,changes)
        return preferences(z.options)

async def apply_validated_changes_locked(z,changes):
    """Apply validated settings while the caller holds the zone lock."""
    restart=z.restart
    emergency=z.emergency
    scope=z.coordinator
    reserve=emergency.fixed_failover
    if (getattr(z.active_guard,"pending",None) is not None or restart.pending is not None or restart.journal_pending
            or restart.auto_requested and not z.active_guard.armed
            or emergency.attempt.attempt_recorded or reserve.owned or reserve.start_pending or reserve.stop_pending
            or z.circulation.armed or z.trv.guard.armed or z.bridge and z.active_guard.armed
            or scope and (scope.profile_pending or scope.machine.stopping_role or scope.failover.selected or scope.failover.waiting_fault)):
        raise ValueError("Wait for the current equipment/recovery operation to finish, or explicitly pause the zone before editing")
    if z.active_guard.armed and not z.dispatch_permitted:
        raise ValueError("Automatic control is currently blocked; resolve the safety condition before editing")
    # A previous stopped durable session may still have an old saved
    # journal; never rebind it as a new authorization.
    rebind=restart.auto_mode and z.active_guard.armed
    if rebind:
        evidence=restart._snapshot(baseline=True,heat_only=bool(scope and scope.heat_only))
        if evidence is None and restart.heat_only_allowed:
            evidence=restart._snapshot(baseline=True,heat_only=True)
        dependencies=restart._dependencies()
        if evidence is None or dependencies is None or dependencies and not z.options["dependency_review_confirmed"]:
            raise ValueError("Wait for fresh settled equipment and ownership reports before editing")
    generation=restart.generation
    # All existing adapters reference the same dictionary. The update
    # listener recognises this exact applied configuration and skips reload.
    new_options={**z.entry.options,**changes}
    previous_values={key:z.options[key] for key in changes}
    previous_configuration=z.loaded_configuration
    # HA may eagerly invoke an update listener inside async_update_entry.
    # Publish the exact intended snapshot first, with no intervening await.
    z.options.update(changes)
    z.loaded_configuration=(deepcopy(dict(z.entry.data)),deepcopy(new_options))
    try:
        z.hass.config_entries.async_update_entry(z.entry,options=new_options)
    except Exception:
        z.options.update(previous_values)
        z.loaded_configuration=previous_configuration
        raise
    ok=True
    if emergency.resume_authorized:
        ok=await emergency.persist()
    if ok and rebind:
        ok=(generation==restart.generation and z.dispatch_permitted and z.active_guard.armed
            and await restart.checkpoint())
    if rebind and not z.dispatch_permitted:
        ok=False
    if generation!=restart.generation or not z.configuration_current:
        # An OFF/master pause or an external configuration update won.
        await restart.revoke()
        emergency.resume_authorized=False
        emergency.resume_requested=False
        if emergency.store is not None:
            await emergency.persist()
        z.disarm()
        z.request()
        raise ValueError("Settings saved, but automatic permission changed during the save")
    if not ok:
        z.disarm()
        await restart.block_auto("storage_unavailable")
        emergency.resume_authorized=False
        emergency.resume_requested=False
        if emergency.store is not None:
            await emergency.persist()
        z.request()
        raise ValueError("Settings saved, but recovery storage failed; automatic control paused. Review Health.")
    z.request()
