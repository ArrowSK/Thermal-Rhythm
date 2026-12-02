"""Read-only observation and explanation sensor."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfTemperature
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import CONF_CLIMATE, CONF_REFERENCE_C, MODE_OBSERVE
from .engine import finite_number, reference_target


async def async_setup_entry(hass, entry, async_add_entities):
    """Expose one recommendation per configured zone."""
    async_add_entities([ReferenceTemperatureSensor(entry)])


class ReferenceTemperatureSensor(SensorEntity):
    """Proposed single setpoint, independent of actual equipment control."""

    _attr_has_entity_name = True
    _attr_name = "Recommended temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_should_poll = False

    def __init__(self, entry):
        self._source = entry.data[CONF_CLIMATE]
        self._reference_c = entry.options.get(
            CONF_REFERENCE_C, entry.data[CONF_REFERENCE_C]
        )
        self._attr_unique_id = f"{entry.entry_id}_recommended_temperature"
        self._attr_name = f"{entry.title} recommended temperature"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_state_change_event(
                self.hass, [self._source], self._async_source_changed
            )
        )
        self._refresh()

    @callback
    def _async_source_changed(self, event):
        self._refresh()
        self.async_write_ha_state()

    @callback
    def _refresh(self):
        state = self.hass.states.get(self._source)
        attrs = state.attributes if state is not None else {}
        unit = self.hass.config.units.temperature_unit
        self._attr_native_unit_of_measurement = unit
        requested = TemperatureConverter.convert(
            self._reference_c, UnitOfTemperature.CELSIUS, unit
        )
        available = state is not None and state.state not in (
            STATE_UNAVAILABLE, STATE_UNKNOWN
        )
        decision = reference_target(
            requested, attrs.get("min_temp"), attrs.get("max_temp"),
            attrs.get("target_temp_step"), available=available
        )
        self._attr_native_value = decision.target
        self._attr_available = decision.target is not None
        self._attr_extra_state_attributes = {
            "control_mode": MODE_OBSERVE,
            "reason": decision.reason,
            "source_entity": self._source,
            "source_hvac_mode": state.state if state else None,
            "observed_target": finite_number(attrs.get("temperature")),
            "observed_target_low": finite_number(attrs.get("target_temp_low")),
            "observed_target_high": finite_number(attrs.get("target_temp_high")),
            "observed_room_temperature": finite_number(attrs.get("current_temperature")),
            "reference_temperature_c": self._reference_c,
        }
