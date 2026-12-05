"""Recommendation sensor preserving the v0.1 identity."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import callback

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
            ("resilience_reason","equipment_health","equipment_evidence","power_status","failover_phase","selected_backup","control_status","armed","restart_resume_status","backup_outlet_heat_evidence")}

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
            if z.attrs.get("restart_resume_status")=="waiting_for_fresh_evidence":
                return "Waiting for safe restart checks"
            return "Automatic control not active"
        if z.attrs.get("reason") in ("frost_protection","pet_protection_low","pet_protection_high"):
            return {"frost_protection":"Frost protection requested",
                    "pet_protection_low":"Pet Guard — heating requested",
                    "pet_protection_high":"Pet Guard — cooling requested"}[z.attrs["reason"]]
        if z.manual.hold.role:
            return {"holding":"Temporary temperature hold","returning":"Returning to schedule","paused":"Hold paused by protection"}.get(z.manual.hold.status,"Temporary temperature hold")
        return {"away":"Away — saving energy","eco_schedule":"Eco","window_open":"Window open","suspected_ventilation":"Possible open window","manual_override":"Temporary temperature hold","manual_return":"Returning to schedule"}.get(z.attrs.get("reason"),"Following climate schedule")

    @property
    def extra_state_attributes(self):
        z=self.controller
        return {"temporary_target_c":z.manual.hold.target,"temporary_role":z.manual.hold.role,"hold_until":z.manual.hold.until,
            "automatic_control":z.active_guard.armed and z.master_enabled and z.options["control_mode"]!="emergency_only",
            "control_mode":z.options["control_mode"],"control_status":z.attrs.get("control_status"),
            "control_reason":z.attrs.get("hvac_decision_reason"),"failover_phase":z.attrs.get("failover_phase"),
            "backup_status":z.attrs.get("emergency_backup_status"),"backup_wait_seconds":z.attrs.get("backup_wait_seconds"),
            "backup_requested_target":z.attrs.get("backup_requested_target"),
            "backup_trigger":"boiler_unavailable" if z.options.get("emergency_fixed_heater") else "sustained_cold",
            "activity_evidence":"reported_unverified" if z.options.get("fixed_backup_reported_activity") else "independent_when_configured",
            "incident":z.incidents.incident.severity,
            "incident_reason":z.incidents.incident.reason,"incident_opened":z.incidents.incident.opened or None,
            "incident_acknowledged":z.incidents.details()["acknowledged"],
            "incident_snooze_until":z.incidents.incident.snooze_until or None,
            "recommendation_reason":z.attrs.get("reason"),
            "recommendation_input_issues":z.attrs.get("input_issues",[]),
            "device_limit_reason":z.attrs.get("device_limit_reason")}
