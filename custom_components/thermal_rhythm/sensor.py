"""Recommendation sensor preserving the v0.1 identity."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import callback
from .incidents import describe_incident

async def async_setup_entry(hass, entry, async_add_entities):
    entities=[ReferenceTemperatureSensor(entry), EquipmentHealthSensor(entry), IncidentSensor(entry), HouseholdStatusSensor(entry)]
    if entry.runtime_data.coordinator:
        entities.append(HVACDecisionSensor(entry))
        if entry.runtime_data.options["equipment_mode"]!="cooling":
            entities.append(CoolingRecommendationSensor(entry))
    async_add_entities(entities)

class ReferenceTemperatureSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_should_poll = False

    def __init__(self, entry):
        self.controller = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_recommended_temperature"
        self._attr_name = f"{entry.title} recommended temperature"

    @property
    def native_value(self):
        return self.controller.value

    @property
    def native_unit_of_measurement(self):
        return self.controller.unit

    @property
    def available(self):
        return self.controller.value is not None

    @property
    def extra_state_attributes(self):
        return self.controller.attrs

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.controller.subscribe(self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()

class HVACDecisionSensor(SensorEntity):
    """Requested mode, distinct from physical equipment status."""
    _attr_should_poll = False

    def __init__(self,entry):
        self.controller=entry.runtime_data
        self._attr_unique_id=f"{entry.entry_id}_requested_hvac_mode"
        self._attr_name=f"{entry.title} requested HVAC mode"

    @property
    def native_value(self):
        return self.controller.attrs.get("requested_hvac_mode")

    @property
    def extra_state_attributes(self):
        return {key:self.controller.attrs.get(key) for key in
            ("hvac_decision_reason","control_status","armed","scope_valid","weather_season_preference","profile_status")}

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.controller.subscribe(self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()

class CoolingRecommendationSensor(ReferenceTemperatureSensor):
    def __init__(self,entry):
        super().__init__(entry)
        self._attr_unique_id=f"{entry.entry_id}_recommended_cooling_temperature"
        self._attr_name=f"{entry.title} recommended cooling temperature"

    @property
    def native_value(self):
        targets=list(self.controller.attrs.get("cooling_targets",{}).values())
        return min(targets) if targets and None not in targets else None

    @property
    def available(self):
        return self.native_value is not None

class EquipmentHealthSensor(SensorEntity):
    """Health remains available even when the thermostat is unavailable."""
    _attr_should_poll=False
    def __init__(self,entry):
        self.controller=entry.runtime_data
        self._attr_unique_id=f"{entry.entry_id}_equipment_health"
        self._attr_name=f"{entry.title} equipment health"

    @property
    def native_value(self):
        return self.controller.attrs.get("resilience_severity")

    @property
    def extra_state_attributes(self):
        return {key:self.controller.attrs.get(key) for key in
            ("resilience_reason","equipment_health","equipment_evidence","power_status","failover_phase","selected_backup","control_status","armed","restart_resume_status","heat_only_recovery","reported_cooling_recovery","backup_outlet_heat_evidence")}

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.controller.subscribe(self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()

class IncidentSensor(EquipmentHealthSensor):
    def __init__(self,entry):
        super().__init__(entry)
        self._attr_unique_id=f"{entry.entry_id}_incident"
        self._attr_name=f"{entry.title} climate incident"

    @property
    def native_value(self):
        return self.controller.incidents.incident.severity

    @property
    def extra_state_attributes(self):
        return self.controller.incidents.details()

# These are explanations of existing guard results, not a second climate policy.
_CONTROL_EXPLANATIONS={
    "external_change":"A device setting changed outside Thermal Rhythm. Review the equipment and re-enable automatic control if appropriate.",
    "external_hvac_conflict":"Conflicting equipment modes were reported. Check equipment before re-enabling control.",
    "physical_activity_conflict":"Equipment activity conflicts with the reported modes. Check equipment before re-enabling control.",
    "physical_shutdown_timeout":"Physical shutdown was not confirmed. Check equipment before re-enabling control.",
    "ack_timeout":"The equipment did not acknowledge the last request. Check its actual state; the command will not be blindly repeated.",
    "command_failed":"The equipment request failed or its outcome is uncertain. Check the equipment before re-enabling control.",
    "scope_suspended":"Required climate inputs or safety checks are unavailable. Review Health before re-enabling control.",
    "sensor_unavailable":"The room sensor is unavailable. Check the sensors before re-enabling control.",
    "sensor_stale":"Room temperature is too old to use. Check the sensors before re-enabling control.",
    "external_controller_active":"The existing controller is active or unavailable. Check ownership before re-enabling control.",
    "new_external_dependency":"A new possible equipment controller was detected. Review dependencies before re-enabling control.",
    "configuration_changed":"Settings changed. Review the configuration before re-enabling control.",
    "manual_hold":"An external pause switch is on or unavailable.",
    "custom_condition_blocked":"An external control permission is off or unavailable.",
    "primary_recovered_rearm_required":"Primary equipment reports recovery. Review its state before re-enabling control.",
    "primary_recovery_ready_rearm_required":"The backup handover is ready for review. Re-enable control only after checking equipment.",
    "equipment_health_suspended":"Equipment or power checks prevent automatic control.",
    "health_evidence_unknown":"Required equipment feedback is unavailable.",
    "not_in_heat_mode":"The heating equipment is no longer in its expected mode. Check the equipment before re-enabling control.",
    "compatibility_suspended":"The existing controller or its required inputs are unavailable.",
    "changeover_wait":"Waiting for the configured safe changeover and compressor delay.",
    "waiting_physical_shutdown":"Waiting for equipment shutdown evidence; no opposite mode is being started.",
    "minimum_run":"Waiting for the configured minimum cooling run time.",
    "rate_limited":"Waiting for the minimum interval between equipment requests.",
    "awaiting_ack":"Waiting for reported acknowledgement of the last equipment request.",
    "starting_heat":"Heating requested; awaiting equipment acknowledgement.",
    "starting_cool":"Cooling requested; awaiting equipment acknowledgement.",
    "updating_heat":"Heating target requested; awaiting equipment acknowledgement.",
    "updating_cool":"Cooling target requested; awaiting equipment acknowledgement.",
    "stopping_heat":"Heating shutdown requested; awaiting equipment acknowledgement.",
    "stopping_cool":"Cooling shutdown requested; awaiting equipment acknowledgement.",
}
_RESTART_EXPLANATIONS={
    "waiting_for_ac_off":"AC activity interrupted heating. Waiting for a fresh OFF report. Check the actual appliance.",
    "waiting_for_ac_settlement":"AC reports OFF. Waiting for stable inactivity and fresh heating and backup evidence. IR cannot confirm physical shutdown.",
    "heat_only_cooling_conflict":"An AC mode interrupted heating-only control. Confirm the AC is physically off, then switch zone Auto off and on. Restarting Home Assistant does not clear this block.",
    "waiting_for_initial_arm":"Auto is enabled. Waiting for equipment, sensors and safety checks before starting.",
    "auto_review_required":"Auto is enabled but manual safety review is required. Turn Auto off and on after resolving the issue.",
    "evaluation_failed":"Automatic control stopped after an evaluation error. Review Health before turning Auto off and on.",
    "disabled":"Automatic restart recovery is disabled.",
    "unsupported":"This equipment configuration does not support automatic restart recovery.",
    "no_checkpoint":"No saved automatic control authorization was found. Arm the zone once after configuring recovery.",
    "waiting_for_fresh_evidence":"Waiting for fresh equipment and room sensor reports, matching ownership and startup checks.",
    "waiting_for_cooling_reconciliation":"Waiting for cooling activity reconciliation. An assumed OFF state is not physical proof.",
    "waiting_for_command_reconciliation":"Waiting for a fresh settled report of an interrupted native heating command.",
    "waiting_for_checkpoint_match":"Waiting for equipment or ownership reports to settle; automatic writes remain blocked.",
    "waiting_for_ownership":"An equipment dependency differs from the authorised ownership record. Recovery retries automatically while writes remain blocked.",
    "checkpoint_changed":"Current equipment or ownership reports do not match the saved state. Review the reported difference before rearming.",
    "checkpoint_rejected":"Saved recovery authorization is no longer valid for this configuration.",
    "unresolved_command":"An interrupted command could not safely be reconciled.",
    "unresolved_recovery":"An interrupted recovery could not safely be reconciled.",
    "storage_unavailable":"Recovery authorization storage is unavailable.",
    "checkpoint_evidence_unavailable":"Required equipment or ownership evidence could not be saved.",
    "revoked":"Saved authorization was revoked.",
    "cancelled":"Automatic recovery was cancelled.",
}
_WAITING_STATUS={
    "changeover_wait":"Waiting for safe changeover",
    "waiting_physical_shutdown":"Waiting for shutdown confirmation",
    "minimum_run":"Waiting for minimum cooling run time",
    "rate_limited":"Waiting between equipment requests",
    "awaiting_ack":"Waiting for equipment acknowledgement",
    "starting_heat":"Heating requested — awaiting acknowledgement",
    "starting_cool":"Cooling requested — awaiting acknowledgement",
    "updating_heat":"Heating target requested — awaiting acknowledgement",
    "updating_cool":"Cooling target requested — awaiting acknowledgement",
    "stopping_heat":"Heating shutdown requested",
    "stopping_cool":"Cooling shutdown requested",
}
_BLOCKED_PHASES={
    "suspect":"Waiting for equipment recovery or fault confirmation",
    "power_off":"Waiting for mains power",
    "power_unknown":"Power availability unknown",
    "startup_grace":"Waiting after power restoration",
    "waiting_for_confirmation":"Waiting for backup safety checks",
    "waiting_for_cooling_confirmation":"Waiting for cooling shutdown confirmation",
    "backup_ineligible":"Backup cannot be started safely",
    "backup_failed":"Backup needs attention",
    "transfer_lost":"Backup transfer needs attention",
    "manual_intervention":"Equipment needs attention",
    "approval_required":"Backup approval required",
    "notify_only":"Equipment needs attention — notify only",
    "failed_no_demand":"Equipment fault — no backup demand",
    "recovery_ready":"Backup handover ready for review",
}

def household_context(z):
    """Describe existing permissions and configured controller, never grant authority."""
    mode=z.options["control_mode"]
    legacy=z.options.get("compatibility_automation_entity")
    state=z.hass.states.get(legacy) if legacy else None
    legacy_state=state.state if state is not None and state.state in ("on","off") else "unknown"
    source=z.attrs.get("independent_temperature_source") or z.options.get("room_temperature_entity")
    reading=z.hass.states.get(source) if source else None
    sensor_name=getattr(reading,"attributes",{}).get("friendly_name") or source
    backup_permission=None
    if mode=="emergency_only" or mode=="standalone" and z.options.get("backup_heat_entity") and z.options.get("emergency_fixed_heater"):
        backup_permission=("disabled" if not z.emergency.armed else
                           "permitted" if z.dispatch_permitted else "blocked")
    return {"legacy_controller_name":(getattr(state,"attributes",{}).get("friendly_name") or legacy),
            "legacy_controller_state":legacy_state,
            "room_sensor_name":sensor_name,
            "backup_permission_state":backup_permission,
            "schedule_authorized":mode in ("standalone","compatibility") and z.active_guard.armed and z.dispatch_permitted,
            "manual_override_policy":z.options["manual_override_policy"] if z.manual.enabled else None,
            "manual_override_minutes":z.options["manual_override_minutes"] if z.manual.enabled else None,
            "manual_override_return_minutes":z.options["manual_override_return_minutes"] if z.manual.enabled else None}


class HouseholdStatusSensor(EquipmentHealthSensor):
    """Plain-language status; no actuator or raw configuration exposed."""
    def __init__(self,entry):
        super().__init__(entry)
        self._attr_unique_id=f"{entry.entry_id}_household_status"
        self._attr_name=f"{entry.title} climate status"

    @property
    def native_value(self):
        z=self.controller
        if not z.master_enabled:
            return "Automatic control paused"
        if z.options["control_mode"]=="observe":
            return "Monitoring only"
        backup=z.attrs.get("emergency_backup_status")
        if backup=="heat_attempt_unconfirmed":
            return "Backup requested — heating unconfirmed"
        if backup=="stop_attempt_unconfirmed":
            return "Backup shutdown requested — awaiting confirmation"
        if backup in ("inputs_unknown","emergency_external_change","emergency_conditions_unavailable",
                      "emergency_command_failed","storage_unavailable","unsupported_backup_target",
                      "previous_attempt_unconfirmed"):
            return "Backup needs attention"
        if backup=="waiting_for_boiler":
            return "Boiler unavailable — waiting for backup"
        if backup=="waiting_for_cold":
            return "Boiler unavailable — room above backup threshold"
        if z.options["control_mode"]=="emergency_only":
            return "Emergency backup armed" if z.emergency.armed else "Emergency backup not armed"
        if not z.active_guard.armed:
            if z.restart.auto_requested:
                return "Auto enabled — waiting for safety checks" if z.restart.status.startswith("waiting_for_") else "Auto enabled — review required"
            if z.restart.status.startswith("waiting_for_"):
                return "Waiting for safe restart checks"
            return "Automatic control not active"
        if not z.dispatch_permitted:
            return "Automatic control paused"
        phase=z.attrs.get("failover_phase")
        if phase in _BLOCKED_PHASES:
            return _BLOCKED_PHASES[phase]
        status=z.active_guard.status
        if status in _WAITING_STATUS:
            return _WAITING_STATUS[status]
        if z.attrs.get("hvac_decision_reason") in ("protection_unserved_low","protection_unserved_high"):
            return "Pet Guard — protection demand blocked"
        if z.attrs.get("scope_valid") is False:
            return "Climate inputs or safety checks unavailable"
        if z.attrs.get("reason") in ("frost_protection","pet_protection_low","pet_protection_high"):
            return {"frost_protection":"Frost protection requested",
                    "pet_protection_low":"Pet Guard — heating requested",
                    "pet_protection_high":"Pet Guard — cooling requested"}[z.attrs["reason"]]
        if z.manual.hold.role:
            return {"holding":"Temporary temperature hold","returning":"Returning to schedule","paused":"Temperature hold paused"}.get(z.manual.hold.status,"Temporary temperature hold")
        if phase in ("backup_active","recovery_verification"):
            return "Backup selected — checking recovery" if phase=="recovery_verification" else "Backup selected"
        if z.attrs.get("hvac_decision_reason") in ("protected_low","protected_high"):
            return "Pet Guard — heating requested" if z.attrs["hvac_decision_reason"]=="protected_low" else "Pet Guard — cooling requested"
        if z.attrs.get("native_standby_policy") and status in ("maintaining_heat","maintaining_cool"):
            if z.attrs.get("reason")=="away":
                return "Standby · Away"
            return "Heating thermostat on standby" if status=="maintaining_heat" else "Cooling thermostat on standby"
        return {"away":"Away — saving energy","eco_schedule":"Eco","window_open":"Window open","suspected_ventilation":"Possible open window","manual_override":"Temporary temperature hold","manual_return":"Returning to schedule","forced_comfort":"Comfort override","party":"Party mode"}.get(z.attrs.get("reason"),"Following climate schedule")

    def control_explanation(self):
        z=self.controller
        a=z.attrs
        if not z.master_enabled:
            return "Automatic requests are paused. This does not turn equipment off."
        if z.options["control_mode"]=="observe":
            return "Recommendations only; Thermal Rhythm does not send equipment commands."
        if z.options["control_mode"]=="emergency_only":
            return "Only the separately configured emergency backup is managed."
        if not z.active_guard.armed and z.restart.enabled and z.restart.status in _RESTART_EXPLANATIONS:
            return _RESTART_EXPLANATIONS[z.restart.status]+(" Last rearm attempt: "+z.last_arm_failure if z.last_arm_failure else "")
        if not z.active_guard.armed and z.active_guard.status in _CONTROL_EXPLANATIONS:
            return _CONTROL_EXPLANATIONS[z.active_guard.status]
        if a.get("hvac_decision_reason") in ("protection_unserved_low","protection_unserved_high"):
            return "The protected temperature is breached, but the necessary role is unavailable or restricted. Check season and equipment settings."
        if z.active_guard.status in _CONTROL_EXPLANATIONS:
            return _CONTROL_EXPLANATIONS[z.active_guard.status]
        if a.get("failover_phase") in _BLOCKED_PHASES:
            return describe_incident(a["failover_phase"]) if a["failover_phase"] in ("waiting_for_confirmation","waiting_for_cooling_confirmation","notify_only","failed_no_demand") else _BLOCKED_PHASES[a["failover_phase"]]+". Check Health."
        if not z.active_guard.armed:
            return "Automatic requests are not authorised for this zone. Review Health and re-enable control if appropriate."
        if not z.dispatch_permitted:
            return "A current permission or safety gate prevents automatic requests."
        if a.get("scope_valid") is False:
            return "Required inputs or the configured equipment scope are invalid. Review Health."
        if a.get("native_standby_policy"):
            return "The selected thermostat retains its "+("Pet Guard boundary" if a["native_standby_policy"]=="protected" else "scheduled target")+". Native regulation may continue without Home Assistant; physical activity and outage protection are not guaranteed."
        return None

    @property
    def extra_state_attributes(self):
        z=self.controller
        a=z.attrs
        hold=z.manual.hold
        # Resolve the current registry identity even for a user-edited dashboard
        # whose saved card predates the zone-control configuration field.
        from homeassistant.helpers import entity_registry as er
        try:
            registry=er.async_get(z.hass)
            control_entity=registry.async_get_entity_id("switch","thermal_rhythm",f"{z.entry.entry_id}_heating_control")
            resume_entity=registry.async_get_entity_id("button","thermal_rhythm",f"{z.entry.entry_id}_resume_adaptive")
            target_controls={role:registry.async_get_entity_id("number","thermal_rhythm",f"{z.entry.entry_id}_temporary_target_{role}") for role in ("heat","cool")}
        except (AttributeError,KeyError,TypeError):
            control_entity=resume_entity=None
            target_controls={}
        from .household_preferences import preferences
        comfort=a.get("comfort_targets",{})
        def boundary(role):
            values=list(comfort.get(role,{}).values())
            if not values or None in values:
                return None
            return max(values) if role=="heat" else min(values)
        return {**household_context(z),"zone_control_entity":control_entity,
            "resume_entity":resume_entity,"target_controls":target_controls,
            "preferences_entry_id":z.entry.entry_id,"household_preferences":preferences(z.options),
            "effective_season":z.coordinator._season()[0] if z.coordinator else ("winter" if z.options["season_strategy"] not in ("cooling","suspended") else "unknown"),
            "frost_always_enabled":z.options["frost_always_enabled"],
            "comfort_heat_target":boundary("heat"),"comfort_cool_target":boundary("cool"),
            "comfort_roles":a.get("comfort_roles",[]),"comfort_unit":str(z.unit),
            "target_context":{"away":"away","eco_schedule":"eco","frost_protection":"frost",
                "frost_after_absence":"frost","pet_protection_low":"protection","pet_protection_high":"protection",
                "window_open":"setback","suspected_ventilation":"setback"}.get(a.get("reason"),"comfort"),
            "current_health":a.get("resilience_severity"),"current_health_reason":a.get("resilience_reason"),
            "incident_clearing":z.incidents.incident.clear_since is not None,
            "startup_phase":a.get("startup_phase"),
            "restart_wait_detail":z.restart.wait_detail(),
            "restart_resume_status":z.restart.status,"restart_explanation":_RESTART_EXPLANATIONS.get(z.restart.status) or ("Auto is enabled but automatic control is blocked. Review Health and resolve the reported problem before turning Auto off and on." if z.restart.auto_requested and not z.active_guard.armed else None),
            "auto_requested":z.restart.auto_requested if z.restart.auto_mode else z.active_guard.armed,
            "persistent_auto":z.restart.auto_mode,
            "heat_only_recovery":a.get("heat_only_recovery",False),
            "reported_cooling_recovery":a.get("reported_cooling_recovery",False),
            "reported_cooling_policy":z.restart.reported_cooling_allowed,
            "native_continuity_attention":z.native_continuity() if not z.active_guard.armed or not z.dispatch_permitted else [],
            "presence_waits":a.get("presence_waits",[]),"last_arm_failure":z.last_arm_failure,
            "temporary_target_c":hold.target,"temporary_role":hold.role,"hold_until":hold.until,
            "hold_status":z.manual.details()["manual_override_status"],
            "hold_return_until":hold.until+hold.release_minutes*60 if hold.until is not None else None,
            "automatic_control":z.active_guard.armed and z.master_enabled and z.options["control_mode"]!="emergency_only",
            "dispatch_permission":z.dispatch_permitted and z.active_guard.armed and z.options["control_mode"]!="observe",
            "control_explanation":self.control_explanation(),
            "requested_hvac_mode":a.get("requested_hvac_mode"),
            "temperature_demand_mode":a.get("temperature_demand_mode"),
            "heat_start_threshold_c":a.get("heat_start_threshold_c"),
            "boiler_control":a.get("boiler_control"),
            "native_standby_policy":a.get("native_standby_policy"),
            "next_schedule_point":a.get("next_schedule_point"),
            "next_schedule_targets_c":a.get("next_schedule_targets_c",{}),
            "independent_temperature_c":a.get("independent_temperature_c"),
            "monitor_status":a.get("monitor_status"),
            "using_fallback_temperature":a.get("using_fallback_temperature"),
            "pet_guard":z.options["pet_guard"],"pet_guard_cross_season":z.options["pet_guard_cross_season"],
            "protected_min_c":z.options["protected_min_c"],"protected_max_c":z.options["protected_max_c"],
            "control_mode":z.options["control_mode"],"control_status":z.attrs.get("control_status"),
            "control_reason":z.attrs.get("hvac_decision_reason"),"failover_phase":z.attrs.get("failover_phase"),
            "backup_status":z.attrs.get("emergency_backup_status"),"backup_wait_seconds":z.attrs.get("backup_wait_seconds"),
            "backup_requested_target":z.attrs.get("backup_requested_target"),
            "backup_trigger":"boiler_unavailable" if z.options.get("emergency_fixed_heater") else "sustained_cold",
            "activity_evidence":"reported_unverified" if z.options.get("fixed_backup_reported_activity") else "independent_when_configured",
            "incident":z.incidents.incident.severity,
            "incident_reason":z.incidents.incident.reason,"incident_summary":describe_incident(z.incidents.incident.reason),
            "notification_status":z.incidents.delivery_summary(),
            "notification_summary":z.incidents.delivery_explanation(),
            "incident_opened":z.incidents.incident.opened or None,
            "incident_acknowledged":z.incidents.details()["acknowledged"],
            "incident_snooze_until":z.incidents.incident.snooze_until or None,
            "recommendation_reason":z.attrs.get("reason"),
            "recommendation_input_issues":z.attrs.get("input_issues",[]),
            "device_limit_reason":z.attrs.get("device_limit_reason")}
