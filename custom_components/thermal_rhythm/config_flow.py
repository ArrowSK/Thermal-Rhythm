"""Native setup and heating options; existing entries remain Observe-only."""
from __future__ import annotations

from datetime import datetime, time
from math import isfinite
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector

from .const import CONF_CLIMATE, CONF_REFERENCE_C, DEFAULT_REFERENCE_C, DOMAIN, DEFAULTS
from .boiler import setup_error as boiler_error
from .rhythm import smooth_target
from .coordination import scope_devices, standby_configuration_valid
from .coordinated import conflicts
from .resilience import backup_devices, backup_scope_issue
from .migration import preview_import
from .advanced import parse_adjustments
import json

def _equipment_selector():
    return selector.SelectSelector(selector.SelectSelectorConfig(options=[
        {"value":"heating","label":"Heating only"}, {"value":"cooling","label":"Cooling only"},
        {"value":"combined","label":"Separate heating and cooling devices"}, {"value":"reversible","label":"One device for heating and cooling"}]))

def _temperature():
    return selector.NumberSelector(selector.NumberSelectorConfig(
        min=5, max=40, step="any", mode=selector.NumberSelectorMode.BOX
    ))

def _reference_schema(default):
    return vol.Schema({vol.Required(CONF_REFERENCE_C, default=default): _temperature()})

def _entities(domains, multiple=False):
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domains, multiple=multiple))

def _options_schema(values,hass=None):
    fields = {
        vol.Required(CONF_REFERENCE_C, default=values[CONF_REFERENCE_C]): _temperature(),
        vol.Required("eco_temperature_c", default=values["eco_temperature_c"]): _temperature(),
        vol.Required("control_mode", default=values["control_mode"]): selector.SelectSelector(selector.SelectSelectorConfig(options=[
            {"value":"observe","label":"Monitoring only — no equipment commands"},
            {"value":"standalone","label":"Thermal Rhythm controls equipment after explicit arming"},
            {"value":"emergency_only","label":"Emergency backup heating only after explicit arming"},
            {"value":"compatibility","label":"Send recommendations to a verified existing controller"}])),
        vol.Required("profile", default=values["profile"]): vol.In(["auto", "comfort", "eco"]),
        vol.Required("daily_schedule", default=values["daily_schedule"]): selector.BooleanSelector(),
        vol.Required("comfort_start", default=values["comfort_start"]): selector.TimeSelector(),
        vol.Required("comfort_end", default=values["comfort_end"]): selector.TimeSelector(),
        vol.Optional("presence_entities", default=values["presence_entities"]): _entities(["person", "device_tracker"], True),
        vol.Optional("window_entities", default=values["window_entities"]): _entities("binary_sensor", True),
    }
    names=set(values["incident_mobile_services"])
    if hass is not None:
        names.update(k for k in hass.services.async_services().get("notify",{}) if k.startswith("mobile_app_"))
    fields[vol.Optional("incident_mobile_services",default=values["incident_mobile_services"])]=selector.SelectSelector(selector.SelectSelectorConfig(options=sorted(names),multiple=True))
    fields[vol.Optional("incident_telegram_entities",default=values["incident_telegram_entities"])]=_entities("notify",True)
    from .notification_preferences import KEYS
    from homeassistant.helpers import entity_registry as er
    destinations={"mobile:"+name for name in names}
    destinations.update("telegram:"+entity for entity in values["incident_telegram_entities"])
    if hass is not None:
        registry=er.async_get(hass)
        destinations.update("telegram:"+state.entity_id for state in hass.states.async_all("notify")
            if (registered:=registry.async_get(state.entity_id)) is not None and registered.platform=="telegram_bot")
    for key in KEYS:
        fields[vol.Optional(key,default=values[key])]=selector.SelectSelector(
            selector.SelectSelectorConfig(options=sorted(destinations),multiple=True))
    for key in ("incident_mobile_minimum","incident_telegram_minimum"):
        fields[vol.Required(key,default=values[key])]=vol.In(["off","critical","warning","advisory"])
    for key in ("incident_quiet","incident_recovery","incident_digest","incident_group_related"):
        fields[vol.Required(key,default=values[key])]=selector.BooleanSelector()
    for key in ("incident_quiet_start","incident_quiet_end"):
        fields[vol.Required(key,default=values[key])]=selector.TimeSelector()
    for key in ("incident_breach_seconds","incident_sensor_seconds","incident_recovery_seconds"):
        fields[vol.Required(key,default=values[key])]=vol.All(vol.Coerce(int),vol.Range(min=0,max=1800))
    fields[vol.Optional("fan_entities",default=values["fan_entities"])]=_entities("fan",True)
    fields[vol.Required("fan_mode",default=values["fan_mode"])]=vol.In(["off","comfort","follow","balance"])
    for key in ("fan_verified","fan_allow_empty","fan_quiet_enabled"):
        fields[vol.Required(key,default=values[key])]=selector.BooleanSelector()
    for key in ("fan_quiet_start","fan_quiet_end"):
        fields[vol.Required(key,default=values[key])]=selector.TimeSelector()
    fields[vol.Required("fan_comfort_c",default=values["fan_comfort_c"])]=_temperature()
    for key,lo,hi in (("fan_gradient_c",0.5,10),("fan_hysteresis_c",0.1,5)):
        fields[vol.Required(key,default=values[key])]=vol.All(vol.Coerce(float),vol.Range(min=lo,max=hi))
    fields[vol.Required("fan_max_minutes",default=values["fan_max_minutes"])]=vol.All(vol.Coerce(int),vol.Range(min=5,max=120))
    for key in ("dependency_review_confirmed","calibration_verified","maintenance_enabled","maintenance_native","maintenance_verified","valve_control","valve_verified","away_schedule_offset","away_room_offset","away_room_ignore_people","frost_always_enabled"):
        fields[vol.Required(key,default=values[key])]=selector.BooleanSelector()
    fields[vol.Required("calibration_mode",default=values["calibration_mode"])]=vol.In(["off","generic","native"])
    fields[vol.Required("compatibility_transport",default=values["compatibility_transport"])]=vol.In(["helper","native_climate"])
    fields[vol.Optional("compatibility_underlying_entities",default=values["compatibility_underlying_entities"])]=_entities("climate",True)
    fields[vol.Required("compatibility_controller",default=values["compatibility_controller"])]=vol.In(["generic","ahc","better_thermostat","versatile_thermostat"])
    fields[vol.Required("valve_curve",default=values["valve_curve"])]=vol.In(["off","regular","optimistic","pessimistic"])
    fields[vol.Required("calibration_sign",default=values["calibration_sign"])]=vol.In([1,-1])
    fields[vol.Required("maintenance_time",default=values["maintenance_time"])]=selector.TimeSelector()
    for key,lo,hi in (("calibration_limit_c",0.5,5),("calibration_threshold_c",0.1,5),("valve_full_difference_c",0.1,10),("valve_max_percent",1,100),("valve_step_percent",1,100)):
        fields[vol.Required(key,default=values[key])]=vol.All(vol.Coerce(float),vol.Range(min=lo,max=hi))
    for key,lo,hi in (("calibration_interval_minutes",5,120),("valve_interval_minutes",2,120),("maintenance_duration_minutes",1,15),("maintenance_weekday",0,6)):
        fields[vol.Required(key,default=values[key])]=vol.All(vol.Coerce(int),vol.Range(min=lo,max=hi))
    fields[vol.Required("force_max_temperature_c",default=values["force_max_temperature_c"])]=_temperature()
    fields[vol.Required("backup_outlet_delta_c",default=values["backup_outlet_delta_c"])]=vol.All(vol.Coerce(float),vol.Range(min=0.1,max=30))
    key="room_temperature_fallback_entity"
    fields[vol.Optional(key,default=values[key]) if values.get(key) else vol.Optional(key)]=_entities(["sensor"])
    key="backup_outlet_temperature_entity"
    fields[vol.Optional(key,default=values[key]) if values.get(key) else vol.Optional(key)]=_entities(["sensor"])
    for key in ("compatibility_verified","season_invert","dynamic_fallback","migration_review_confirmed"):
        fields[vol.Required(key,default=values[key])]=selector.BooleanSelector()
    fields[vol.Optional("weekly_adjustments_text",default=json.dumps(values["weekly_adjustments"],ensure_ascii=False))]=selector.TextSelector(selector.TextSelectorConfig(multiline=True))
    for key,domains in (("schedule_entities",["schedule"]),("room_presence_entities",["binary_sensor","input_boolean","switch"]),("party_entities",["input_boolean","binary_sensor","timer","switch"]),("force_eco_entities",["input_boolean","binary_sensor","switch"])):
        fields[vol.Optional(key,default=values[key])]=_entities(domains,True)
    for key in ("party_temperature_c","frost_temperature_c"):
        fields[vol.Required(key,default=values[key])]=_temperature()
    for key in ("presence_on_seconds","presence_off_seconds","window_on_seconds","window_off_seconds","proximity_seconds","proximity_off_seconds","room_on_seconds","room_off_seconds"):
        fields[vol.Required(key,default=values[key])]=vol.All(vol.Coerce(int),vol.Range(min=0,max=7200))
    fields[vol.Required("frost_after_hours",default=values["frost_after_hours"])]=vol.All(vol.Coerce(int),vol.Range(min=0,max=720))
    for key,low,high in (("away_offset_c",0,10),("responsive_offset_c",0,5),("responsive_threshold_c",0.1,10),("proximity_distance_km",0.1,100)):
        fields[vol.Required(key,default=values[key])]=vol.All(vol.Coerce(float),vol.Range(min=low,max=high))
    fields[vol.Required("failover_policy",default=values["failover_policy"])] = vol.In(["notify","manual","automatic"])
    for key in ("backup_heat_approved","backup_cool_approved","transfer_interlock_verified","parallel_heat_pump","parallel_load_verified","emergency_ir_unverified","emergency_fixed_heater","fixed_backup_reported_activity","resilience_notifications"):
        fields[vol.Required(key,default=values[key])] = selector.BooleanSelector()
    fields[vol.Required("equipment_mode",default=values["equipment_mode"])] = _equipment_selector()
    marker = vol.Optional("primary_step_c", default=values["primary_step_c"]) if values.get("primary_step_c") is not None else vol.Optional("primary_step_c", description={"suggested_value": 0.5})
    fields[marker] = vol.All(vol.Coerce(float), vol.Range(min=0.1, max=5))
    fields[vol.Required("season_strategy",default=values["season_strategy"])] = vol.In(["auto","heating","cooling","year_round","suspended"])
    fields[vol.Required("activation_policy",default=values["activation_policy"])]=selector.SelectSelector(
        selector.SelectSelectorConfig(options=[
            {"value":"off","label":"Use normal climate demand"},
            {"value":"outdoor","label":"Outdoor temperature threshold"},
            {"value":"room","label":"Room temperature threshold"},
            {"value":"both","label":"Both thresholds"}]))
    fields[vol.Required("activation_outdoor_threshold_c",default=values["activation_outdoor_threshold_c"])]=vol.All(vol.Coerce(float),vol.Range(min=-10,max=40))
    fields[vol.Required("activation_room_threshold_c",default=values["activation_room_threshold_c"])]=vol.All(vol.Coerce(float),vol.Range(min=5,max=40))
    fields[vol.Required("activation_weather_fallback",default=values["activation_weather_fallback"])]=selector.BooleanSelector()
    fields[vol.Required("season_gate_mode",default=values["season_gate_mode"])]=vol.In(["legacy","automatic"])
    fields[vol.Required("manual_override_policy",default=values["manual_override_policy"])]=vol.In(["duration_or_bed","duration","bedtime","next_period","nightly","permanent"])
    for key in ("manual_override_enabled","manual_override_verified","manual_override_cancel_away"):
        fields[vol.Required(key,default=values[key])]=selector.BooleanSelector()
    fields[vol.Required("manual_override_minutes",default=values["manual_override_minutes"])]=vol.All(vol.Coerce(int),vol.Range(min=1,max=1440))
    fields[vol.Required("manual_override_return_minutes",default=values["manual_override_return_minutes"])]=vol.All(vol.Coerce(int),vol.Range(min=0,max=120))
    fields[vol.Required("manual_override_reset_time",default=values["manual_override_reset_time"])]=selector.TimeSelector()
    fields[vol.Optional("shared_heat_room_entities",default=values["shared_heat_room_entities"])]=_entities("climate",True)
    fields[vol.Required("shared_heat_verified",default=values["shared_heat_verified"])]=selector.BooleanSelector()
    for role in ("heat","cool"):
        key=role+"_standby_policy"
        fields[vol.Required(key,default=values[key])]=selector.SelectSelector(
            selector.SelectSelectorConfig(options=[
                {"value":"off","label":"Switch off when satisfied (existing behaviour)"},
                {"value":"scheduled","label":"Maintain scheduled target — verified native thermostat"},
                {"value":"protected","label":"Maintain Pet Guard boundary — verified native thermostat"}]))
    for key in ("modulating_boiler","heating_demand_control","off_when_away"):
        fields[vol.Required(key,default=values[key])]=selector.BooleanSelector()
    fields[vol.Required("window_open_action",default=values["window_open_action"])]=vol.In(["default","setback","off"])
    fields[vol.Required("window_setback_c",default=values["window_setback_c"])]=vol.All(vol.Coerce(float),vol.Range(min=0,max=40))
    fields[vol.Required("startup_delay_seconds",default=values["startup_delay_seconds"])]=vol.All(vol.Coerce(int),vol.Range(min=0,max=7200))
    fields[vol.Required("resume_after_restart",default=values["resume_after_restart"])]=selector.BooleanSelector()
    fields[vol.Required("allow_heat_only_recovery",default=values["allow_heat_only_recovery"])]=selector.BooleanSelector()
    fields[vol.Required("allow_reported_emergency_recovery",default=values["allow_reported_emergency_recovery"])]=selector.BooleanSelector()
    fields[vol.Required("allow_reported_cooling_recovery",default=values["allow_reported_cooling_recovery"])]=selector.BooleanSelector()
    fields[vol.Required("allow_heat_resume_after_ac_off",default=values["allow_heat_resume_after_ac_off"])]=selector.BooleanSelector()
    key="calibration_enable_entity"
    fields[vol.Optional(key,default=values[key]) if values.get(key) else vol.Optional(key)]=_entities(["binary_sensor","input_boolean","switch"])
    for key in ("additional_heating_entities","additional_cooling_entities"):
        fields[vol.Optional(key,default=values[key])] = _entities("climate",True)
    for key in ("profile_preset","profile_fan","profile_swing"):
        fields[vol.Optional(key,default=values[key])] = str
    for key in ("space_heating_off_safe","profile_reapply_script","profile_script_verified"):
        fields[vol.Required(key,default=values[key])] = selector.BooleanSelector()
    for key in ("rhythm_enabled", "pet_guard", "pet_guard_cross_season", "temperature_notifications", "thermal_window_detection"):
        fields[vol.Required(key, default=values[key])] = selector.BooleanSelector()
    for key in ("sleep_temperature_c", "protected_min_c", "protected_max_c", "cool_comfort_c", "cool_sleep_c", "cool_eco_c", "backup_heat_target_c", "backup_cool_target_c"):
        fields[vol.Required(key, default=values[key])] = _temperature()
    for key, low, high in (("window_drop_c",0.2,3.0), ("window_outdoor_gap_c",1.0,20.0), ("heat_below_c",-10.0,30.0), ("cool_above_c",5.0,40.0), ("hvac_deadband_c",1.0,10.0), ("demand_tolerance_c",0.1,2.0), ("opposite_season_margin_c",0.0,3.0)):
        fields[vol.Required(key, default=values[key])] = vol.All(vol.Coerce(float),vol.Range(min=low,max=high))
    for key in ("wake_time", "bed_time"):
        fields[vol.Required(key, default=values[key])] = selector.TimeSelector()
    for key, low, high in (("rise_minutes", 0, 360), ("fall_minutes", 0, 360), ("sensor_max_age_minutes", 1, 1440), ("outdoor_max_age_minutes", 1, 1440), ("window_period_minutes", 3, 30), ("window_max_minutes", 5, 120), ("changeover_minutes", 1, 120), ("compressor_off_minutes", 3, 120), ("compressor_run_minutes", 1, 120), ("activity_max_age_minutes", 1, 120), ("shutdown_timeout_minutes", 2, 120), ("fault_grace_minutes", 1, 120), ("failed_start_minutes", 2, 120), ("fixed_backup_delay_minutes", 1, 120), ("recovery_observation_minutes", 5, 120), ("restoration_grace_minutes", 1, 120)):
        fields[vol.Required(key, default=values[key])] = vol.All(vol.Coerce(int), vol.Range(min=low,max=high))
    for key, domains in (("fan_secondary_sensor", ["sensor"]), ("compatibility_automation_entity", ["automation"]), ("valve_entity", ["number"]), ("maintenance_button_entity", ["button"]), ("calibration_entity", ["number"]), ("force_max_entity", ["binary_sensor","input_boolean","switch"]), ("comfort_fallback_entity", ["input_number","number","sensor"]), ("eco_fallback_entity", ["input_number","number","sensor"]), ("custom_enable_entity", ["binary_sensor","input_boolean","switch"]), ("compatibility_target_entity", ["input_number"]), ("comfort_temperature_entity", ["input_number","number","sensor"]), ("eco_temperature_entity", ["input_number","number","sensor"]), ("party_temperature_entity", ["input_number","number","sensor"]), ("window_temperature_entity", ["input_number","number","sensor"]), ("guest_entity", ["input_boolean","binary_sensor","timer","switch"]), ("schedule_selector_entity", ["input_boolean","binary_sensor","input_text","input_select","sensor","input_number"]), ("room_presence_schedule", ["schedule"]), ("proximity_distance_entity", ["sensor"]), ("proximity_direction_entity", ["sensor"]), ("proximity_second_distance_entity", ["sensor"]), ("proximity_second_direction_entity", ["sensor"]), ("backup_heat_entity", ["climate"]), ("backup_cool_entity", ["climate"]), ("backup_heat_activity_entity", ["binary_sensor"]), ("backup_cool_activity_entity", ["binary_sensor"]), ("heat_fault_entity", ["binary_sensor"]), ("cool_fault_entity", ["binary_sensor"]), ("backup_heat_fault_entity", ["binary_sensor"]), ("backup_cool_fault_entity", ["binary_sensor"]), ("mains_power_entity", ["binary_sensor"]), ("backup_transfer_entity", ["binary_sensor"]), ("primary_recovery_entity", ["binary_sensor"]), ("heat_activity_entity", ["binary_sensor"]), ("cool_activity_entity", ["binary_sensor"]), ("profile_device", ["climate"]), ("profile_script", ["script"]), ("wake_entity", ["input_datetime"]), ("bed_entity", ["input_datetime"]), ("room_temperature_entity", ["sensor"]), ("outdoor_temperature_entity", ["sensor"]), ("cooling_peer_entity", ["climate"]), ("schedule_entity", ["schedule"]), ("season_entity", ["input_boolean", "binary_sensor", "switch"]), ("hold_entity", ["input_boolean", "binary_sensor", "switch"])):
        # Suggested values remain visible while allowing an optional selector
        # to be cleared instead of silently restoring its previous value.
        if key in ("comfort_temperature_entity","heat_activity_entity","cool_activity_entity") and values.get(key):
            marker=vol.Optional(key,description={"suggested_value":values[key]})
        else:
            marker=vol.Optional(key, default=values[key]) if values.get(key) else vol.Optional(key)
        fields[marker] = _entities(domains)
    return vol.Schema(fields)

SETTINGS_GROUPS = {
    "notifications": ["incident_mobile_services","incident_telegram_entities","incident_mobile_minimum","incident_telegram_minimum","incident_recipient_off","incident_recipient_critical","incident_recipient_warning","incident_recipient_advisory","incident_quiet","incident_quiet_start","incident_quiet_end","incident_recovery","incident_digest","incident_group_related","incident_breach_seconds","incident_sensor_seconds","incident_recovery_seconds"],
    "equipment": [
        "control_mode",
        "equipment_mode",
        "modulating_boiler",
        "primary_step_c",
        "additional_heating_entities",
        "shared_heat_room_entities",
        "shared_heat_verified",
        "heating_demand_control",
        "heat_standby_policy",
        "cool_standby_policy",
        "startup_delay_seconds",
        "resume_after_restart",
        "allow_heat_only_recovery",
        "allow_reported_emergency_recovery",
        "allow_reported_cooling_recovery",
        "allow_heat_resume_after_ac_off",
        "additional_cooling_entities",
        "room_temperature_entity",
        "room_temperature_fallback_entity",
        "outdoor_temperature_entity",
        "cooling_peer_entity",
        "space_heating_off_safe",
        "heat_activity_entity",
        "cool_activity_entity",
        "dependency_review_confirmed",
        "migration_review_confirmed",
        "compatibility_controller",
        "compatibility_transport",
        "compatibility_verified",
        "compatibility_target_entity",
        "compatibility_automation_entity",
        "compatibility_underlying_entities"
    ],
    "comfort": [
        "reference_temperature_c",
        "eco_temperature_c",
        "sleep_temperature_c",
        "cool_comfort_c",
        "cool_sleep_c",
        "cool_eco_c",
        "profile",
        "rhythm_enabled",
        "wake_time",
        "bed_time",
        "rise_minutes",
        "fall_minutes",
        "wake_entity",
        "bed_entity",
        "daily_schedule",
        "comfort_start",
        "comfort_end",
        "schedule_entity",
        "schedule_entities",
        "schedule_selector_entity",
        "weekly_adjustments_text",
        "manual_override_enabled",
        "manual_override_verified",
        "manual_override_policy",
        "manual_override_minutes",
        "manual_override_return_minutes",
        "manual_override_reset_time",
        "manual_override_cancel_away"
    ],
    "household": [
        "presence_entities",
        "room_presence_entities",
        "room_presence_schedule",
        "guest_entity",
        "party_entities",
        "party_temperature_c",
        "party_temperature_entity",
        "force_eco_entities",
        "force_max_entity",
        "force_max_temperature_c",
        "presence_on_seconds",
        "presence_off_seconds",
        "room_on_seconds",
        "room_off_seconds",
        "proximity_distance_entity",
        "proximity_direction_entity",
        "proximity_second_distance_entity",
        "proximity_second_direction_entity",
        "proximity_seconds",
        "proximity_off_seconds",
        "proximity_distance_km",
        "away_offset_c",
        "off_when_away",
        "away_schedule_offset",
        "away_room_offset",
        "away_room_ignore_people"
    ],
    "protection": [
        "pet_guard",
        "pet_guard_cross_season",
        "protected_min_c",
        "protected_max_c",
        "sensor_max_age_minutes",
        "temperature_notifications",
        "window_entities",
        "window_on_seconds",
        "window_off_seconds",
        "window_temperature_entity",
        "window_open_action",
        "window_setback_c",
        "thermal_window_detection",
        "window_drop_c",
        "window_period_minutes",
        "window_outdoor_gap_c",
        "window_max_minutes",
        "frost_temperature_c",
        "frost_always_enabled",
        "frost_after_hours",
        "hold_entity",
        "custom_enable_entity",
        "season_entity",
        "season_invert"
    ],
    "climate": [
        "season_strategy",
        "activation_policy",
        "activation_outdoor_threshold_c",
        "activation_room_threshold_c",
        "activation_weather_fallback",
        "season_gate_mode",
        "heat_below_c",
        "cool_above_c",
        "outdoor_max_age_minutes",
        "hvac_deadband_c",
        "demand_tolerance_c",
        "opposite_season_margin_c",
        "changeover_minutes",
        "compressor_off_minutes",
        "compressor_run_minutes",
        "activity_max_age_minutes",
        "shutdown_timeout_minutes",
        "profile_device",
        "profile_preset",
        "profile_fan",
        "profile_swing",
        "profile_script",
        "profile_reapply_script",
        "profile_script_verified"
    ],
    "resilience": [
        "failover_policy",
        "backup_heat_entity",
        "backup_cool_entity",
        "backup_heat_target_c",
        "backup_cool_target_c",
        "backup_outlet_temperature_entity",
        "backup_outlet_delta_c",
        "backup_heat_approved",
        "backup_cool_approved",
        "transfer_interlock_verified",
        "parallel_heat_pump",
        "parallel_load_verified",
        "emergency_ir_unverified",
        "emergency_fixed_heater",
        "fixed_backup_reported_activity",
        "backup_heat_activity_entity",
        "backup_cool_activity_entity",
        "heat_fault_entity",
        "cool_fault_entity",
        "backup_heat_fault_entity",
        "backup_cool_fault_entity",
        "mains_power_entity",
        "backup_transfer_entity",
        "primary_recovery_entity",
        "fault_grace_minutes",
        "failed_start_minutes",
        "fixed_backup_delay_minutes",
        "recovery_observation_minutes",
        "restoration_grace_minutes",
        "resilience_notifications"
    ],
    "circulation": [
        "fan_entities",
        "fan_mode",
        "fan_verified",
        "fan_allow_empty",
        "fan_quiet_enabled",
        "fan_quiet_start",
        "fan_quiet_end",
        "fan_comfort_c",
        "fan_gradient_c",
        "fan_hysteresis_c",
        "fan_max_minutes",
        "fan_secondary_sensor"
    ],
    "advanced": [
        "dynamic_fallback",
        "comfort_temperature_entity",
        "eco_temperature_entity",
        "comfort_fallback_entity",
        "eco_fallback_entity",
        "responsive_offset_c",
        "responsive_threshold_c",
        "calibration_mode",
        "calibration_entity",
        "calibration_enable_entity",
        "calibration_verified",
        "calibration_sign",
        "calibration_limit_c",
        "calibration_threshold_c",
        "calibration_interval_minutes",
        "valve_curve",
        "valve_full_difference_c",
        "valve_max_percent",
        "valve_step_percent",
        "valve_control",
        "valve_verified",
        "valve_entity",
        "valve_interval_minutes",
        "maintenance_enabled",
        "maintenance_native",
        "maintenance_verified",
        "maintenance_button_entity",
        "maintenance_weekday",
        "maintenance_time",
        "maintenance_duration_minutes"
    ]
}

QUICK_SETUP_FIELDS = (
    "equipment_mode", "modulating_boiler", "additional_heating_entities", "additional_cooling_entities", "primary_step_c", "room_temperature_entity", "room_temperature_fallback_entity",
    "outdoor_temperature_entity", "reference_temperature_c", "cool_comfort_c", "rhythm_enabled", "wake_time", "wake_entity",
    "presence_entities", "pet_guard", "protected_min_c", "protected_max_c", "frost_always_enabled", "frost_temperature_c",
)

def _section_fields(section):
    return QUICK_SETUP_FIELDS if section == "quick_setup" else SETTINGS_GROUPS[section]

def _section_schema(values,section,hass=None):
    fields=_options_schema(values,hass).schema
    keys=_section_fields(section)
    return vol.Schema({key:validator for name in keys for key,validator in fields.items() if key.schema == name})

def _merge_section(values,section,submitted):
    # Clearing an optional selector removes its prior value, not other sections.
    result={k:v for k,v in values.items() if k not in _section_fields(section) and k not in ("climate_entity","_import_rollback","migration_review")}
    result.update(submitted)
    result.setdefault("weekly_adjustments_text",json.dumps([] if section=="comfort" else values.get("weekly_adjustments",[])))
    return result

class ThermalRhythmConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            entity_id = user_input[CONF_CLIMATE]
            state = self.hass.states.get(entity_id)
            value = user_input[CONF_REFERENCE_C]
            if not entity_id.startswith("climate.") or state is None:
                errors[CONF_CLIMATE] = "invalid_climate"
            elif not isfinite(value):
                errors[CONF_REFERENCE_C] = "invalid_temperature"
            else:
                await self.async_set_unique_id(entity_id)
                self._abort_if_unique_id_configured()
                self._initial={CONF_CLIMATE:entity_id,CONF_REFERENCE_C:value}
                self._title=state.name
                return await self.async_step_equipment()
        schema = vol.Schema({vol.Required(CONF_CLIMATE): _entities("climate")}).extend(
            _reference_schema(DEFAULT_REFERENCE_C).schema)
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_equipment(self,user_input=None):
        errors={}
        if user_input is not None:
            mode=user_input["equipment_mode"]
            if issue := boiler_error(user_input):
                errors["modulating_boiler"]=issue
            elif mode=="combined" and not user_input.get("additional_cooling_entities"):
                errors["additional_cooling_entities"]="cooling_required"
            elif mode!="heating" and not user_input.get("room_temperature_entity"):
                errors["room_temperature_entity"]="monitor_required"
            elif (mode!="combined" and user_input.get("additional_cooling_entities")) or self._initial[CONF_CLIMATE] in user_input.get("additional_cooling_entities",[]) or len(set(user_input.get("additional_cooling_entities",[])))!=len(user_input.get("additional_cooling_entities",[])):
                errors["additional_cooling_entities"]="invalid_scope"
            elif any(self.hass.states.get(user_input[k]) is None or self.hass.states.get(user_input[k]).attributes.get("device_class")!="temperature" for k in ("room_temperature_entity","outdoor_temperature_entity") if user_input.get(k)):
                errors["base"]="invalid_monitor"
            elif user_input.get("room_temperature_entity") and user_input.get("room_temperature_entity")==user_input.get("outdoor_temperature_entity"):
                errors["outdoor_temperature_entity"]="invalid_outdoor"
            else:
                self._initial.update(user_input)
                self._initial["control_mode"]="observe"
                return await self.async_step_household()
        schema=vol.Schema({
            vol.Required("equipment_mode",default=(user_input or {}).get("equipment_mode","heating")):_equipment_selector(),
            vol.Required("modulating_boiler",default=(user_input or {}).get("modulating_boiler",False)):selector.BooleanSelector(),
            vol.Optional("additional_cooling_entities",default=(user_input or {}).get("additional_cooling_entities",[])):_entities("climate",True),
            vol.Optional("primary_step_c",description={"suggested_value":0.5}):vol.All(vol.Coerce(float),vol.Range(min=0.1,max=5)),
            vol.Optional("room_temperature_entity"):_entities("sensor"),
            vol.Optional("outdoor_temperature_entity"):_entities("sensor")})
        return self.async_show_form(step_id="equipment",
            data_schema=self.add_suggested_values_to_schema(schema,user_input or {}),errors=errors)

    async def async_step_household(self,user_input=None):
        errors={}
        if user_input is not None:
            if (user_input["pet_guard"] or user_input["frost_always_enabled"]) and not self._initial.get("room_temperature_entity"):
                errors["pet_guard"]="monitor_required"
            elif user_input["frost_always_enabled"] and self._initial["equipment_mode"]=="cooling":
                errors["frost_always_enabled"]="frost_heating_required"
            elif user_input["protected_min_c"]>=user_input["protected_max_c"]:
                errors["protected_max_c"]="invalid_protection"
            else:
                options={**self._initial,**user_input}
                data={k:options.pop(k) for k in (CONF_CLIMATE,CONF_REFERENCE_C)}
                options["eco_temperature_c"]=min(data[CONF_REFERENCE_C],DEFAULTS["eco_temperature_c"])
                options["sleep_temperature_c"]=min(data[CONF_REFERENCE_C],DEFAULTS["sleep_temperature_c"])
                return self.async_create_entry(title=self._title,data=data,options=options)
        return self.async_show_form(step_id="household",data_schema=vol.Schema({
            vol.Optional("presence_entities",default=[]):_entities(["person","device_tracker"],True),
            vol.Optional("rhythm_enabled",default=False):selector.BooleanSelector(),
            vol.Optional("wake_time",default=DEFAULTS["wake_time"]):selector.TimeSelector(),
            vol.Optional("wake_entity"):_entities("input_datetime"),
            vol.Required("pet_guard",default=False):selector.BooleanSelector(),
            vol.Required("frost_always_enabled",default=False):selector.BooleanSelector(),
            vol.Required("frost_temperature_c",default=7):_temperature(),
            vol.Required("protected_min_c",default=19.5):_temperature(),
            vol.Required("protected_max_c",default=27):_temperature()}),errors=errors)

    @staticmethod
    def async_get_options_flow(config_entry):
        return ThermalRhythmOptionsFlow()

class ThermalRhythmOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        return self.async_show_menu(step_id="init",menu_options=["quick_setup","primary_device","import_ahc","rollback_import","more_options"])

    async def async_step_quick_setup(self,user_input=None):
        return await self.async_step_settings(user_input,section="quick_setup")

    async def async_step_primary_device(self,user_input=None):
        """Change the source only while monitoring, without replacing the zone."""
        entry=self.config_entry
        values={**DEFAULTS,**entry.data,**entry.options}
        if not hasattr(self,"_primary_baseline"):
            self._primary_baseline=(dict(entry.data),dict(entry.options),entry.unique_id)
        errors={}
        if user_input is not None:
            entity_id=user_input[CONF_CLIMATE]
            state=self.hass.states.get(entity_id)
            zone=getattr(entry,"runtime_data",None)
            if self._primary_baseline!=(dict(entry.data),dict(entry.options),entry.unique_id):
                errors["base"]="primary_changed"
            elif values["control_mode"]!="observe" or zone is None or zone.closed or not zone.configuration_current or zone.active_guard.armed or zone.circulation.armed:
                errors["base"]="primary_monitoring_required"
            elif not entity_id.startswith("climate.") or state is None:
                errors[CONF_CLIMATE]="invalid_primary"
            elif entity_id==entry.data[CONF_CLIMATE]:
                errors[CONF_CLIMATE]="primary_unchanged"
            elif not user_input["confirm"]:
                errors["confirm"]="primary_confirmation_required"
            elif entry.options.get("_import_rollback"):
                errors["base"]="primary_import_snapshot"
            else:
                from .coordinated import _claims
                rest={**values,CONF_CLIMATE:None}
                try:
                    claimed_elsewhere=any(other.entry_id!=entry.entry_id and
                        (other.unique_id==entity_id or other.data.get(CONF_CLIMATE)==entity_id or
                         entity_id in _claims({**DEFAULTS,**other.data,**other.options}))
                        for other in self.hass.config_entries.async_entries(DOMAIN))
                    reserved={values.get(key) for key in ("profile_device","backup_heat_entity","backup_cool_entity","cooling_peer_entity")}
                    for key in ("shared_heat_room_entities","compatibility_underlying_entities"):
                        reserved.update(values.get(key,[]))
                    in_use=entity_id in _claims(rest) or entity_id in reserved or claimed_elsewhere
                except (AttributeError,RuntimeError,ValueError,TypeError):
                    in_use=True
                if in_use:
                    errors[CONF_CLIMATE]="primary_in_use"
                else:
                    updated=dict(entry.options)
                    updated.pop(CONF_CLIMATE,None)
                    # Explicit None also overrides a fallback in legacy entry data.
                    updated["primary_step_c"]=None
                    updated["modulating_boiler"]=False
                    updated["heat_standby_policy"]="off"
                    updated["cool_standby_policy"]="off"
                    updated["allow_heat_only_recovery"]=False
                    updated["allow_reported_emergency_recovery"]=False
                    updated["allow_reported_cooling_recovery"]=False
                    updated["allow_heat_resume_after_ac_off"]=False
                    # These acknowledgements were made for the old equipment.
                    for key in ("dependency_review_confirmed","migration_review_confirmed",
                                "manual_override_verified","shared_heat_verified","calibration_verified",
                                "valve_verified","maintenance_verified","compatibility_verified",
                                "space_heating_off_safe","backup_heat_approved","backup_cool_approved",
                                "transfer_interlock_verified","profile_script_verified","fan_verified"):
                        updated[key]=False
                    self.hass.config_entries.async_update_entry(entry,
                        data={**entry.data,CONF_CLIMATE:entity_id},options=updated,unique_id=entity_id)
                    return self.async_abort(reason="primary_updated")
        return self.async_show_form(step_id="primary_device",data_schema=vol.Schema({
            vol.Required(CONF_CLIMATE,default=entry.data[CONF_CLIMATE]):_entities("climate"),
            vol.Required("confirm",default=False):selector.BooleanSelector()}),errors=errors)

    async def async_step_more_options(self,user_input=None):
        return self.async_show_menu(step_id="more_options",menu_options=[*SETTINGS_GROUPS,"settings","rollback_import"])

    async def _read_selected_automation(self, entity_id):
        """Read the same UI-editable automation configuration as HA's editor."""
        from homeassistant.config import AUTOMATION_CONFIG_PATH
        from homeassistant.helpers import entity_registry as er
        from homeassistant.util.yaml import load_yaml
        registry = er.async_get(self.hass)
        registered = registry.async_get(entity_id)
        if not registered or not registered.entity_id.startswith("automation.") or registered.platform != "automation" or not registered.unique_id:
            raise ValueError("Automation is not available in the editor")
        path = self.hass.config.path(AUTOMATION_CONFIG_PATH)
        try:
            configs = await self.hass.async_add_executor_job(load_yaml, path)
        except (OSError, UnicodeError, HomeAssistantError) as err:
            raise ValueError("Automation configuration could not be read") from err
        if not isinstance(configs, list):
            raise ValueError("Automation configuration is not editable")
        matches = [item for item in configs if isinstance(item, dict) and str(item.get("id", "")) == registered.unique_id]
        if len(matches) != 1:
            raise ValueError("Automation was not found uniquely")
        try:
            document = json.dumps(matches[0], ensure_ascii=False, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError, OverflowError) as err:
            raise ValueError("Automation contains unsupported data") from err
        if len(document) > 100000:
            raise ValueError("Automation is too large")
        return document

    async def async_step_import_ahc(self,user_input=None):
        errors={}
        if user_input is not None:
            selected=user_input.get("ahc_automation")
            pasted=user_input.get("ahc_json", "").strip()
            if bool(selected)==bool(pasted):
                errors["base"]="select_import_source"
            else:
                try:
                    document=await self._read_selected_automation(selected) if selected else pasted
                    self._import_preview=preview_import(document,self.config_entry.data[CONF_CLIMATE])
                    self._import_baseline=(dict(self.config_entry.data),dict(self.config_entry.options))
                    self._import_source=(selected,document) if selected else None
                    return await self.async_step_review_import()
                except ValueError:
                    errors["base"]="automation_import_unavailable" if selected else "invalid_ahc_json"
        return self.async_show_form(step_id="import_ahc",data_schema=vol.Schema({
            vol.Optional("ahc_automation"):_entities("automation"),
            vol.Optional("ahc_json"):selector.TextSelector(selector.TextSelectorConfig(multiline=True))}),errors=errors)

    async def async_step_review_import(self,user_input=None):
        preview=self._import_preview
        if user_input is not None and user_input.get("confirm"):
            if self._import_baseline!=(dict(self.config_entry.data),dict(self.config_entry.options)):
                return self.async_abort(reason="import_changed")
            if self._import_source:
                try:
                    if await self._read_selected_automation(self._import_source[0]) != self._import_source[1]:
                        return self.async_abort(reason="import_changed")
                except ValueError:
                    return self.async_abort(reason="import_changed")
                if self._import_baseline!=(dict(self.config_entry.data),dict(self.config_entry.options)):
                    return self.async_abort(reason="import_changed")
            current=dict(self.config_entry.options)
            snapshot={k:v for k,v in current.items() if k!="_import_rollback"}
            result={**current,**preview.options,"control_mode":"observe","_import_rollback":snapshot,
                "migration_review":list(preview.review),"migration_review_confirmed":False}
            return self.async_create_entry(title="",data=result)
        return self.async_show_form(step_id="review_import",data_schema=vol.Schema({
            vol.Required("confirm",default=False):selector.BooleanSelector()}),
            description_placeholders={"mapped":"; ".join(
                key.replace("_", " ").capitalize()+": "+(", ".join(map(str,value)) if isinstance(value,list) else str(value))
                for key,value in preview.options.items() if key != "control_mode") or "None",
                "review":"; ".join(item.replace("_", " ") for item in preview.review) or "None"})

    async def async_step_rollback_import(self,user_input=None):
        snapshot=self.config_entry.options.get("_import_rollback")
        if not isinstance(snapshot,dict):
            return self.async_abort(reason="no_import_snapshot")
        if user_input is not None and user_input.get("confirm"):
            if getattr(self,"_rollback_baseline",None)!=(dict(self.config_entry.data),dict(self.config_entry.options)):
                return self.async_abort(reason="import_changed")
            return self.async_create_entry(title="",data={**snapshot,"control_mode":"observe"})
        self._rollback_baseline=(dict(self.config_entry.data),dict(self.config_entry.options))
        return self.async_show_form(step_id="rollback_import",data_schema=vol.Schema({
            vol.Required("confirm",default=False):selector.BooleanSelector()}))

    async def async_step_equipment(self,user_input=None):
        return await self.async_step_settings(user_input,section="equipment")

    async def async_step_comfort(self,user_input=None):
        return await self.async_step_settings(user_input,section="comfort")

    async def async_step_household(self,user_input=None):
        return await self.async_step_settings(user_input,section="household")

    async def async_step_protection(self,user_input=None):
        return await self.async_step_settings(user_input,section="protection")

    async def async_step_climate(self,user_input=None):
        return await self.async_step_settings(user_input,section="climate")

    async def async_step_resilience(self,user_input=None):
        return await self.async_step_settings(user_input,section="resilience")

    async def async_step_circulation(self,user_input=None):
        return await self.async_step_settings(user_input,section="circulation")

    async def async_step_advanced(self,user_input=None):
        return await self.async_step_settings(user_input,section="advanced")

    async def async_step_notifications(self,user_input=None):
        return await self.async_step_settings(user_input,section="notifications")

    async def async_step_settings(self, user_input=None, *, section=None):
        entry = self.config_entry
        values = {**DEFAULTS, **entry.data, **entry.options}
        if "eco_temperature_c" not in entry.options:
            values["eco_temperature_c"] = min(values[CONF_REFERENCE_C], values["eco_temperature_c"])
        if "sleep_temperature_c" not in entry.options:
            values["sleep_temperature_c"] = min(values[CONF_REFERENCE_C], values["sleep_temperature_c"])
        errors = {}
        if user_input is not None:
            if section:
                user_input=_merge_section(values,section,user_input)
                # Legacy entries may store the helper in data instead of options.
                # An explicit null prevents the old value from returning on reload.
                if section == "advanced" and "comfort_temperature_entity" not in user_input:
                    user_input["comfort_temperature_entity"] = None
                if section == "equipment":
                    for key in ("heat_activity_entity","cool_activity_entity"):
                        if key not in user_input:
                            user_input[key]=None
            try:
                user_input["weekly_adjustments"]=parse_adjustments(user_input.pop("weekly_adjustments_text","[]"))
            except (ValueError,TypeError,KeyError,OverflowError):
                errors["weekly_adjustments_text"]="invalid_adjustments"
            c, e = user_input[CONF_REFERENCE_C], user_input["eco_temperature_c"]
            if not isfinite(c) or not isfinite(e) or e > c:
                errors["eco_temperature_c"] = "invalid_eco"
            try:
                for key in ("comfort_start", "comfort_end", "wake_time", "bed_time", "maintenance_time", "manual_override_reset_time"):
                    time.fromisoformat(user_input[key])
            except (TypeError, ValueError):
                errors["base"] = "invalid_time"
            if not errors and user_input["rhythm_enabled"]:
                if smooth_target(datetime(2026,1,1,12), c, user_input["sleep_temperature_c"],
                    time.fromisoformat(user_input["wake_time"]), time.fromisoformat(user_input["bed_time"]),
                    user_input["rise_minutes"],user_input["fall_minutes"]) is None:
                    errors["base"] = "invalid_rhythm"
            lo, hi = user_input["protected_min_c"], user_input["protected_max_c"]
            if not isfinite(lo) or not isfinite(hi) or lo >= hi:
                errors["protected_max_c"] = "invalid_protection"
            if user_input["pet_guard"] and user_input["control_mode"] == "standalone" and not user_input.get("room_temperature_entity"):
                errors["room_temperature_entity"] = "monitor_required"
            if user_input.get("room_temperature_entity"):
                sensor_state = self.hass.states.get(user_input["room_temperature_entity"])
                if sensor_state is None or sensor_state.attributes.get("device_class") != "temperature":
                    errors["room_temperature_entity"] = "invalid_monitor"
            if user_input.get("room_temperature_fallback_entity"):
                fallback=self.hass.states.get(user_input["room_temperature_fallback_entity"])
                if (fallback is None or fallback.attributes.get("device_class")!="temperature"
                        or not user_input.get("room_temperature_entity")
                        or user_input["room_temperature_fallback_entity"] in (user_input.get("room_temperature_entity"),user_input.get("outdoor_temperature_entity"))):
                    errors["room_temperature_fallback_entity"]="invalid_fallback_monitor"
            if user_input["thermal_window_detection"]:
                for key in ("room_temperature_entity","outdoor_temperature_entity"):
                    if not user_input.get(key):
                        errors[key] = "window_sensor_required"
            if user_input.get("outdoor_temperature_entity"):
                outdoor = self.hass.states.get(user_input["outdoor_temperature_entity"])
                if outdoor is None or outdoor.attributes.get("device_class") != "temperature" or user_input["outdoor_temperature_entity"] == user_input.get("room_temperature_entity"):
                    errors["outdoor_temperature_entity"] = "invalid_outdoor"
            if user_input.get("backup_outlet_temperature_entity"):
                outlet=self.hass.states.get(user_input["backup_outlet_temperature_entity"])
                if (outlet is None or outlet.attributes.get("device_class")!="temperature"
                        or not user_input.get("room_temperature_entity")
                        or user_input["backup_outlet_temperature_entity"]==user_input.get("room_temperature_entity")):
                    errors["backup_outlet_temperature_entity"]="invalid_outlet_sensor"
            if user_input.get("cooling_peer_entity") == entry.data[CONF_CLIMATE]:
                errors["cooling_peer_entity"] = "same_climate"
            mode=user_input["equipment_mode"]
            if user_input["frost_always_enabled"] and not user_input.get("room_temperature_entity"):
                errors["frost_always_enabled"]="monitor_required"
            if user_input["frost_always_enabled"] and mode=="cooling":
                errors["frost_always_enabled"]="frost_heating_required"
            candidate={**entry.data,**user_input}
            if issue := boiler_error(candidate):
                errors["modulating_boiler"]=issue
            candidate["curve_points"]=entry.options.get("curve_points",[])
            candidate["continuous_curve"]=entry.options.get("continuous_curve",False)
            if candidate["curve_points"] and user_input["rhythm_enabled"]:
                from .curve_editor import validate_curve
                try:
                    # Monitoring and emergency-only backup do not run the
                    # combined heating/cooling schedule. Keep the saved
                    # seasonal curve editable; active combined control retains
                    # the stricter validation below and at dispatch.
                    warnings=[] if user_input["control_mode"] in ("observe","emergency_only") else None
                    validate_curve(candidate,{},preview_warnings=warnings)
                except (ValueError,TypeError,KeyError):
                    errors["base"]="invalid_rhythm"
            if user_input["cool_eco_c"] < user_input["cool_comfort_c"]:
                errors["cool_eco_c"]="invalid_cool_eco"
            if user_input["cool_above_c"]-user_input["heat_below_c"]<4:
                errors["cool_above_c"]="invalid_season_thresholds"
            demand_control=user_input["heating_demand_control"]
            coordinated=mode!="heating" or demand_control or bool(user_input["shared_heat_room_entities"]) or bool(user_input.get("backup_heat_entity") or user_input.get("backup_cool_entity"))
            from .activation import configuration_valid
            try:
                if not standby_configuration_valid(candidate,scope_devices(candidate)):
                    errors["base"]="native_standby_configuration"
            except (ValueError,TypeError):
                errors["equipment_mode"]="invalid_scope"
            # A different appliance must not silently inherit an opt-in made
            # for the old thermostat. Require off before reselecting standby.
            if any(user_input.get(k)!=values.get(k) for k in ("equipment_mode","additional_heating_entities","additional_cooling_entities")):
                for key in ("heat_standby_policy","cool_standby_policy"):
                    if values.get(key,"off")!="off" and user_input[key]!="off":
                        errors[key]="native_standby_reconfirm"
            if values.get("allow_heat_only_recovery") and user_input.get("allow_heat_only_recovery") and any(
                    user_input.get(k)!=values.get(k) for k in ("equipment_mode","additional_heating_entities",
                    "additional_cooling_entities","backup_heat_entity","backup_cool_entity","cooling_peer_entity")):
                errors["base"]="heat_only_recovery_reconfirm"
            if any(values.get(key) and user_input.get(key) for key in ("allow_reported_emergency_recovery","allow_reported_cooling_recovery","allow_heat_resume_after_ac_off")) and any(
                    user_input.get(k)!=values.get(k) for k in ("equipment_mode","additional_heating_entities",
                    "additional_cooling_entities","backup_heat_entity","backup_cool_entity","cooling_peer_entity",
                    "heat_activity_entity","cool_activity_entity","backup_heat_activity_entity","fixed_backup_reported_activity")):
                errors["base"]="heat_only_recovery_reconfirm"
            if not configuration_valid(candidate,coordinated):
                errors["activation_policy"]="activation_configuration"
            if demand_control and (mode!="heating" or user_input["control_mode"]=="compatibility"
                    or user_input["calibration_mode"]!="off" or user_input["valve_control"] or user_input["maintenance_native"]
                    or user_input["responsive_offset_c"]>0):
                errors["heating_demand_control"]="demand_control_configuration"
            if user_input["off_when_away"] and (not coordinated or not user_input["presence_entities"]):
                errors["off_when_away"]="away_shutdown_configuration"
            if user_input["window_open_action"]=="off" and not coordinated or user_input["window_open_action"]=="setback" and mode!="heating":
                errors["window_open_action"]="demand_control_configuration"
            if not isfinite(user_input["window_setback_c"]) or not 0<=user_input["window_setback_c"]<=c or 0<user_input["window_setback_c"]<5:
                errors["window_setback_c"]="invalid_window_setback"
            if mode!="heating" or demand_control:
                if not user_input.get("room_temperature_entity"):
                    errors["room_temperature_entity"]="monitor_required"
                if user_input["control_mode"]!="emergency_only" and user_input["season_strategy"]=="auto" and not user_input.get("outdoor_temperature_entity"):
                    errors["outdoor_temperature_entity"]="outdoor_required"
                if mode=="combined" and not user_input.get("additional_cooling_entities"):
                    errors["additional_cooling_entities"]="cooling_required"
                if mode=="reversible" and (user_input.get("additional_heating_entities") or user_input.get("additional_cooling_entities")):
                    errors["equipment_mode"]="invalid_scope"
                if mode=="cooling" and user_input.get("additional_heating_entities") or mode=="heating" and user_input.get("additional_cooling_entities"):
                    errors["equipment_mode"]="invalid_scope"
                all_equipment=[entry.data[CONF_CLIMATE],*user_input.get("additional_heating_entities",[]),*user_input.get("additional_cooling_entities",[])]
                if len(all_equipment)!=len(set(all_equipment)):
                    errors["equipment_mode"]="invalid_scope"
                try:
                    roles=scope_devices(candidate)
                    required=set().union(*roles.values())
                    peer=user_input.get("cooling_peer_entity")
                    if peer and (peer not in roles or "cool" not in roles[peer]):
                        errors["cooling_peer_entity"]="invalid_scope"
                    if user_input["control_mode"]=="standalone":
                        reported_only=(user_input["fixed_backup_reported_activity"] and user_input["emergency_fixed_heater"]
                            and user_input["parallel_load_verified"] and user_input["backup_heat_approved"]
                            and user_input.get("backup_heat_entity") not in roles)
                        for role in required:
                            if not user_input.get(role+"_activity_entity") and not reported_only:
                                errors[role+"_activity_entity"]="activity_required"
                        if (required=={"heat","cool"} and user_input.get("heat_activity_entity")
                                and user_input.get("heat_activity_entity")==user_input.get("cool_activity_entity")):
                            errors["cool_activity_entity"]="distinct_activity"
                        if "heat" in required and not user_input["space_heating_off_safe"]:
                            errors["space_heating_off_safe"]="space_heat_confirmation"
                    if user_input.get("profile_device") and "cool" not in roles.get(user_input["profile_device"],()):
                        errors["profile_device"]="invalid_profile_device"
                    if any(user_input.get(k) for k in ("profile_preset","profile_fan","profile_swing","profile_script")) and not user_input.get("profile_device"):
                        errors["profile_device"]="profile_device_required"
                    if user_input.get("profile_script") and not user_input["profile_script_verified"]:
                        errors["profile_script_verified"]="verify_script"
                except (ValueError,TypeError):
                    errors["equipment_mode"]="invalid_scope"
                # Schedules are independent across seasons. When both roles
                # are enabled the coordinator checks the actual rounded targets
                # at arm time and on each evaluation; an unsafe band cannot run.
            elif user_input.get("additional_heating_entities") or user_input.get("additional_cooling_entities"):
                errors["equipment_mode"]="invalid_scope"
            if user_input["shared_heat_room_entities"]:
                from .shared_heat import compatible as shared_heat_compatible
                if not shared_heat_compatible(candidate):
                    errors["shared_heat_room_entities"]="shared_heat_configuration"
                if user_input["season_strategy"]=="auto" and not user_input.get("outdoor_temperature_entity"):
                    errors["outdoor_temperature_entity"]="outdoor_required"
            backup={}
            try:
                primary=scope_devices(candidate)
                backup=backup_devices(candidate)
                roles=set().union(*primary.values())
                backup_roles=set().union(*backup.values()) if backup else set()
                parallel=user_input["parallel_heat_pump"] and user_input["parallel_load_verified"]
                fixed_parallel=(user_input["control_mode"]=="standalone" and user_input["emergency_fixed_heater"]
                    and user_input["parallel_load_verified"] and user_input["backup_heat_approved"]
                    and user_input["pet_guard"] and user_input["failover_policy"]=="automatic"
                    and user_input.get("backup_heat_entity") not in primary
                    and user_input.get("backup_heat_entity") in backup
                    and not user_input.get("backup_cool_entity"))
                if user_input["control_mode"]!="observe" and user_input.get("allow_heat_only_recovery") and (not fixed_parallel
                        or mode!="combined" or not user_input["resume_after_restart"]
                        or user_input["heat_standby_policy"]!="protected"):
                    errors["allow_heat_only_recovery"]="heat_only_recovery_configuration"
                for recovery_key in ("allow_reported_emergency_recovery","allow_reported_cooling_recovery","allow_heat_resume_after_ac_off"):
                    if user_input["control_mode"]!="observe" and user_input.get(recovery_key) and (
                        not user_input.get("allow_heat_only_recovery") or not fixed_parallel
                        or not user_input["fixed_backup_reported_activity"] or not user_input["pet_guard_cross_season"]
                        or user_input.get("cool_activity_entity")
                        or sum(rs==frozenset(("cool",)) for rs in primary.values())!=1
                        or any(user_input.get(k) for k in ("profile_script","profile_fan","profile_swing","profile_preset"))):
                        errors[recovery_key]="reported_emergency_recovery_configuration"
                if user_input["control_mode"]=="standalone" and user_input["emergency_fixed_heater"] and not fixed_parallel:
                    errors["emergency_fixed_heater"]="emergency_setup_required"
                if user_input["parallel_heat_pump"] and (not parallel or user_input.get("backup_cool_entity")
                        or primary.get(user_input.get("backup_heat_entity"))!=frozenset(("cool",))
                        or not any("heat" in rs for entity,rs in primary.items() if entity!=user_input.get("backup_heat_entity"))):
                    errors["parallel_heat_pump"]="invalid_backup_scope"
                scope_issue=backup_scope_issue(primary,backup,user_input.get("cooling_peer_entity"),parallel_heat_pump=parallel)
                if scope_issue:
                    errors["failover_policy"]=scope_issue
                if user_input["control_mode"]=="emergency_only" and (not user_input.get("backup_heat_entity")
                        or user_input["backup_heat_entity"]==candidate.get("climate_entity")
                        or user_input.get("backup_cool_entity") or not user_input["parallel_load_verified"]
                        or not any("heat" in rs for rs in primary.values()) or not (user_input["emergency_ir_unverified"] or user_input["emergency_fixed_heater"])
                        or not user_input["backup_heat_approved"] or not user_input["pet_guard"]
                        or not user_input.get("room_temperature_entity") or user_input["failover_policy"]!="automatic"):
                    errors["control_mode"]="emergency_setup_required"
                if user_input["failover_policy"]!="notify" and not backup:
                    errors["failover_policy"]="backup_required"
                if backup and user_input["control_mode"]=="standalone" and not fixed_parallel:
                    keys=["mains_power_entity"] + ([] if parallel else ["backup_transfer_entity"])
                    keys += [r+"_activity_entity" for r in roles]
                    keys += ["backup_"+r+"_activity_entity" for r in backup_roles]
                    values_proof=[]
                    for key in keys:
                        if not user_input.get(key):
                            errors[key]="backup_proof_required"
                        else:
                            values_proof.append(user_input[key])
                    values_proof += [user_input[k] for k in ("heat_fault_entity","cool_fault_entity","backup_heat_fault_entity","backup_cool_fault_entity","primary_recovery_entity") if user_input.get(k)]
                    if len(values_proof)!=len(set(values_proof)):
                        errors["backup_transfer_entity"]="distinct_backup_proof"
                    if not parallel and not user_input["transfer_interlock_verified"]:
                        errors["transfer_interlock_verified"]="verify_transfer"
                    if not user_input.get("room_temperature_entity"):
                        errors["room_temperature_entity"]="monitor_required"
                    if user_input["season_strategy"]=="auto" and not user_input.get("outdoor_temperature_entity"):
                        errors["outdoor_temperature_entity"]="outdoor_required"
                    if "heat" in roles and not user_input["space_heating_off_safe"]:
                        errors["space_heating_off_safe"]="space_heat_confirmation"
                    if user_input["failover_policy"]!="notify":
                        for role in backup_roles:
                            if not user_input["backup_"+role+"_approved"]:
                                errors["backup_"+role+"_approved"]="backup_safety_required"
            except (ValueError,TypeError):
                heat=user_input.get("backup_heat_entity")
                cool=user_input.get("backup_cool_entity")
                errors["failover_policy"]=("backup_roles_duplicate" if heat and heat==cool else "invalid_backup_scope")
            if user_input["control_mode"]=="compatibility":
                target=user_input.get("compatibility_target_entity")
                native=user_input["compatibility_transport"]=="native_climate"
                if not user_input["compatibility_verified"] or not native and not target:
                    errors["compatibility_verified"]="compatibility_required"
                if native:
                    from .compatibility import registered_platform,NATIVE_PLATFORMS
                    expected=NATIVE_PLATFORMS.get(user_input["compatibility_controller"])
                    underlying=user_input.get("compatibility_underlying_entities",[])
                    if not expected or registered_platform(self.hass,entry.data[CONF_CLIMATE])!=expected:
                        errors["compatibility_transport"]="invalid_native_controller"
                    if not underlying or entry.data[CONF_CLIMATE] in underlying or len(underlying)!=len(set(underlying)):
                        errors["compatibility_underlying_entities"]="underlying_required"
                elif user_input["compatibility_controller"]=="ahc" and not user_input.get("compatibility_automation_entity"):
                    errors["compatibility_automation_entity"]="ahc_automation_required"
                if mode!="heating" or user_input.get("backup_heat_entity") or user_input.get("backup_cool_entity"):
                    errors["control_mode"]="compatibility_heating_only"
                if target and target in [user_input.get(k) for k in ("comfort_temperature_entity","eco_temperature_entity","party_temperature_entity","window_temperature_entity","schedule_selector_entity","comfort_fallback_entity","eco_fallback_entity")]:
                    errors["compatibility_target_entity"]="feedback_loop"
                if user_input["pet_guard"] and not user_input.get("room_temperature_entity"):
                    errors["room_temperature_entity"]="monitor_required"
            for distance_key,direction_key in (("proximity_distance_entity","proximity_direction_entity"),
                                                ("proximity_second_distance_entity","proximity_second_direction_entity")):
                if bool(user_input.get(distance_key))!=bool(user_input.get(direction_key)):
                    errors[distance_key]="proximity_pair_required"
            selected=[user_input.get(k) for k in ("proximity_distance_entity","proximity_direction_entity",
                "proximity_second_distance_entity","proximity_second_direction_entity") if user_input.get(k)]
            if len(selected)!=len(set(selected)):
                field="proximity_second_distance_entity" if user_input.get("proximity_second_distance_entity") else "proximity_distance_entity"
                errors[field]="proximity_duplicate"
            if user_input["responsive_offset_c"]>0 and not user_input.get("room_temperature_entity"):
                errors["room_temperature_entity"]="monitor_required"
            if user_input["calibration_mode"]!="off":
                if not user_input.get("room_temperature_entity"):
                    errors["room_temperature_entity"]="monitor_required"
                if mode!="heating" or backup or demand_control or user_input["shared_heat_room_entities"]:
                    errors["calibration_mode"]="calibration_heating_only"
                if user_input["calibration_mode"]=="native":
                    if not user_input.get("calibration_entity") or not user_input["calibration_verified"]:
                        errors["calibration_verified"]="calibration_verification"
                    if user_input["control_mode"]=="compatibility":
                        errors["calibration_mode"]="calibration_heating_only"
                    if user_input.get("calibration_entity") in [user_input.get(k) for k in ("comfort_temperature_entity","eco_temperature_entity","party_temperature_entity","window_temperature_entity","comfort_fallback_entity","eco_fallback_entity")]:
                        errors["calibration_entity"]="feedback_loop"
            if user_input["valve_control"] or user_input["maintenance_native"]:
                if mode!="heating" or backup or demand_control or user_input["shared_heat_room_entities"] or user_input["control_mode"]=="compatibility":
                    errors["valve_control" if user_input["valve_control"] else "maintenance_native"]="auxiliary_heating_only"
                if not user_input.get("room_temperature_entity"):
                    errors["room_temperature_entity"]="monitor_required"
                if user_input["calibration_mode"]!="off" or user_input["valve_control"] and user_input["maintenance_native"]:
                    errors["calibration_mode"]="exclusive_auxiliary"
            if user_input["valve_control"]:
                if user_input["valve_curve"]=="off" or not user_input.get("valve_entity") or not user_input["valve_verified"]:
                    errors["valve_verified"]="valve_verification"
                if user_input.get("valve_entity") in [user_input.get(k) for k in ("comfort_temperature_entity","eco_temperature_entity","party_temperature_entity","window_temperature_entity","comfort_fallback_entity","eco_fallback_entity")]:
                    errors["valve_entity"]="feedback_loop"
            if user_input["maintenance_native"] and (not user_input["maintenance_enabled"] or not user_input.get("maintenance_button_entity") or not user_input["maintenance_verified"]):
                errors["maintenance_verified"]="maintenance_verification"
            if user_input["fan_mode"]!="off":
                if not user_input["fan_entities"] or not user_input["fan_verified"]:
                    errors["fan_verified"]="fan_verification"
                if not user_input.get("room_temperature_entity"):
                    errors["room_temperature_entity"]="monitor_required"
                if not (user_input["presence_entities"] or user_input["room_presence_entities"]):
                    errors["fan_mode"]="fan_presence_required"
                if user_input["fan_mode"]=="balance":
                    secondary=user_input.get("fan_secondary_sensor")
                    sensor=self.hass.states.get(secondary) if secondary else None
                    if not sensor or secondary in (user_input.get("room_temperature_entity"),user_input.get("room_temperature_fallback_entity")) or sensor.attributes.get("device_class")!="temperature":
                        errors["fan_secondary_sensor"]="fan_sensor_required"
                if user_input["fan_hysteresis_c"]>=user_input["fan_gradient_c"]:
                    errors["fan_hysteresis_c"]="fan_hysteresis_invalid"
            if user_input["manual_override_enabled"]:
                if not user_input["manual_override_verified"]:
                    errors["manual_override_verified"]="manual_verification"
                if user_input["control_mode"]=="compatibility" or user_input["calibration_mode"]!="off" or user_input["valve_control"] or user_input["maintenance_native"]:
                    errors["manual_override_enabled"]="manual_incompatible"
            from homeassistant.helpers import entity_registry as er
            mobile=user_input.get("incident_mobile_services",[])
            telegram=user_input.get("incident_telegram_entities",[])
            if len(mobile)>10 or any(not k.startswith("mobile_app_") or not self.hass.services.has_service("notify",k) for k in mobile):
                errors["incident_mobile_services"]="invalid_mobile_targets"
            if telegram:
                registry=er.async_get(self.hass)
                if len(telegram)>10 or any((e:=registry.async_get(k)) is None or e.platform!="telegram_bot" for k in telegram):
                    errors["incident_telegram_entities"]="invalid_telegram_targets"
            from .notification_preferences import KEYS, preferences
            for key in KEYS:
                user_input.setdefault(key,[])
            try:
                preferences(user_input)
            except ValueError:
                errors["incident_recipient_off"]="invalid_recipient_preferences"
            if entry.options.get("migration_review") and user_input["control_mode"] in ("standalone","compatibility") and not user_input["migration_review_confirmed"]:
                errors["migration_review_confirmed"]="migration_review_required"
            if user_input["control_mode"] in ("standalone","compatibility","emergency_only") and conflicts(self.hass,entry,candidate):
                errors["equipment_mode"]="ownership_conflict"
            if not errors:
                # The visual editor owns these structured points; ordinary
                # options forms must retain them even though they omit the field.
                user_input["curve_points"]=entry.options.get("curve_points",[])
                user_input["continuous_curve"]=entry.options.get("continuous_curve",False)
                return self.async_create_entry(title="", data={**user_input,**{k:entry.options[k] for k in ("_import_rollback","migration_review") if k in entry.options}})
            values.update(user_input)
        if section=="quick_setup" and any(k not in _section_fields(section) and k!="base" for k in errors):
            errors={k:v for k,v in errors.items() if k in _section_fields(section) or k=="base"}
            errors["base"]="other_settings_require_review"
        z=getattr(entry,"runtime_data",None)
        placeholders={"maintenance_notice":z.maintenance_notice() if z is not None and not z.closed else ""}
        if section and (not errors or all(k in _section_fields(section) or k=="base" for k in errors)):
            return self.async_show_form(step_id=section,data_schema=_section_schema(values,section,self.hass),errors=errors,description_placeholders=placeholders)
        return self.async_show_form(step_id="settings", data_schema=_options_schema(values,self.hass), errors=errors,description_placeholders=placeholders)
