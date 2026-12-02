"""UI setup for read-only observation zones."""
from __future__ import annotations

from math import isfinite

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import CONF_CLIMATE, CONF_REFERENCE_C, DEFAULT_REFERENCE_C, DOMAIN


def _reference_schema(default: float) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_REFERENCE_C, default=default):
            vol.All(vol.Coerce(float), vol.Range(min=5, max=40)),
    })


class ThermalRhythmConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Select one existing climate entity per observation zone."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Create an Observe-only config entry."""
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
                return self.async_create_entry(
                    title=state.name,
                    data={CONF_CLIMATE: entity_id, CONF_REFERENCE_C: value},
                )
        schema = vol.Schema({
            vol.Required(CONF_CLIMATE): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="climate")
            ),
        }).extend(_reference_schema(DEFAULT_REFERENCE_C).schema)
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    def async_get_options_flow(config_entry):
        """Allow the reference temperature to change without reinstalling."""
        return ThermalRhythmOptionsFlow()


class ThermalRhythmOptionsFlow(config_entries.OptionsFlow):
    """Observe-mode options."""

    async def async_step_init(self, user_input=None):
        """Update reference temperature."""
        errors = {}
        if user_input is not None:
            if isfinite(user_input[CONF_REFERENCE_C]):
                return self.async_create_entry(title="", data=user_input)
            errors[CONF_REFERENCE_C] = "invalid_temperature"
        entry = self.config_entry
        default = entry.options.get(CONF_REFERENCE_C, entry.data[CONF_REFERENCE_C])
        return self.async_show_form(
            step_id="init", data_schema=_reference_schema(default), errors=errors
        )
