"""Native setup and heating options; existing entries remain Observe-only."""
from __future__ import annotations

from datetime import datetime, time
from math import isfinite
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import CONF_CLIMATE, CONF_REFERENCE_C, DEFAULT_REFERENCE_C, DOMAIN, DEFAULTS
from .rhythm import smooth_target

def _temperature():
    return vol.All(vol.Coerce(float), vol.Range(min=5, max=40))

def _reference_schema(default):
    return vol.Schema({vol.Required(CONF_REFERENCE_C, default=default): _temperature()})

def _entities(domains, multiple=False):
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domains, multiple=multiple))

def _options_schema(values):
    fields = {
        vol.Required(CONF_REFERENCE_C, default=values[CONF_REFERENCE_C]): _temperature(),
        vol.Required("eco_temperature_c", default=values["eco_temperature_c"]): _temperature(),
        vol.Required("control_mode", default=values["control_mode"]): vol.In(["observe", "standalone"]),
        vol.Required("profile", default=values["profile"]): vol.In(["auto", "comfort", "eco"]),
        vol.Required("daily_schedule", default=values["daily_schedule"]): selector.BooleanSelector(),
        vol.Required("comfort_start", default=values["comfort_start"]): selector.TimeSelector(),
        vol.Required("comfort_end", default=values["comfort_end"]): selector.TimeSelector(),
        vol.Optional("presence_entities", default=values["presence_entities"]): _entities(["person", "device_tracker"], True),
        vol.Optional("window_entities", default=values["window_entities"]): _entities("binary_sensor", True),
    }
    for key in ("rhythm_enabled", "pet_guard", "temperature_notifications", "thermal_window_detection"):
        fields[vol.Required(key, default=values[key])] = selector.BooleanSelector()
    for key in ("sleep_temperature_c", "protected_min_c", "protected_max_c"):
        fields[vol.Required(key, default=values[key])] = _temperature()
    for key, low, high in (("window_drop_c",0.2,3.0), ("window_outdoor_gap_c",1.0,20.0)):
        fields[vol.Required(key, default=values[key])] = vol.All(vol.Coerce(float),vol.Range(min=low,max=high))
    for key in ("wake_time", "bed_time"):
        fields[vol.Required(key, default=values[key])] = selector.TimeSelector()
    for key, low, high in (("rise_minutes", 0, 360), ("fall_minutes", 0, 360), ("sensor_max_age_minutes", 1, 1440), ("outdoor_max_age_minutes", 1, 1440), ("window_period_minutes", 3, 30), ("window_max_minutes", 5, 120)):
        fields[vol.Required(key, default=values[key])] = vol.All(vol.Coerce(int), vol.Range(min=low,max=high))
    for key, domains in (("wake_entity", ["input_datetime"]), ("bed_entity", ["input_datetime"]), ("room_temperature_entity", ["sensor"]), ("outdoor_temperature_entity", ["sensor"]), ("cooling_peer_entity", ["climate"]), ("schedule_entity", ["schedule"]), ("season_entity", ["input_boolean", "binary_sensor", "switch"]), ("hold_entity", ["input_boolean", "binary_sensor", "switch"])):
        fields[vol.Optional(key, default=values[key]) if values.get(key) else vol.Optional(key)] = _entities(domains)
    return vol.Schema(fields)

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
                return self.async_create_entry(title=state.name, data={
                    CONF_CLIMATE: entity_id, CONF_REFERENCE_C: value,
                })
        schema = vol.Schema({vol.Required(CONF_CLIMATE): _entities("climate")}).extend(
            _reference_schema(DEFAULT_REFERENCE_C).schema)
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    def async_get_options_flow(config_entry):
        return ThermalRhythmOptionsFlow()

class ThermalRhythmOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        entry = self.config_entry
        values = {**DEFAULTS, **entry.data, **entry.options}
        if "eco_temperature_c" not in entry.options:
            values["eco_temperature_c"] = min(values[CONF_REFERENCE_C], values["eco_temperature_c"])
        if "sleep_temperature_c" not in entry.options:
            values["sleep_temperature_c"] = min(values[CONF_REFERENCE_C], values["sleep_temperature_c"])
        errors = {}
        if user_input is not None:
            c, e = user_input[CONF_REFERENCE_C], user_input["eco_temperature_c"]
            if not isfinite(c) or not isfinite(e) or e > c:
                errors["eco_temperature_c"] = "invalid_eco"
            try:
                for key in ("comfort_start", "comfort_end", "wake_time", "bed_time"):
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
            if user_input["thermal_window_detection"]:
                for key in ("room_temperature_entity","outdoor_temperature_entity"):
                    if not user_input.get(key):
                        errors[key] = "window_sensor_required"
            if user_input.get("outdoor_temperature_entity"):
                outdoor = self.hass.states.get(user_input["outdoor_temperature_entity"])
                if outdoor is None or outdoor.attributes.get("device_class") != "temperature" or user_input["outdoor_temperature_entity"] == user_input.get("room_temperature_entity"):
                    errors["outdoor_temperature_entity"] = "invalid_outdoor"
            if user_input.get("cooling_peer_entity") == entry.data[CONF_CLIMATE]:
                errors["cooling_peer_entity"] = "same_climate"
            if not errors:
                return self.async_create_entry(title="", data=user_input)
            values.update(user_input)
        return self.async_show_form(step_id="init", data_schema=_options_schema(values), errors=errors)
