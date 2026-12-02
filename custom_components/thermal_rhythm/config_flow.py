"""Native setup and heating options; existing entries remain Observe-only."""
from __future__ import annotations

from datetime import time
from math import isfinite
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import CONF_CLIMATE, CONF_REFERENCE_C, DEFAULT_REFERENCE_C, DOMAIN, DEFAULTS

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
    for key, domains in (("schedule_entity", ["schedule"]), ("season_entity", ["input_boolean", "binary_sensor", "switch"]), ("hold_entity", ["input_boolean", "binary_sensor", "switch"])):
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
        errors = {}
        if user_input is not None:
            c, e = user_input[CONF_REFERENCE_C], user_input["eco_temperature_c"]
            if not isfinite(c) or not isfinite(e) or e > c:
                errors["eco_temperature_c"] = "invalid_eco"
            try:
                for key in ("comfort_start", "comfort_end"):
                    time.fromisoformat(user_input[key])
            except (TypeError, ValueError):
                errors["base"] = "invalid_time"
            if not errors:
                return self.async_create_entry(title="", data=user_input)
            values.update(user_input)
        return self.async_show_form(step_id="init", data_schema=_options_schema(values), errors=errors)
