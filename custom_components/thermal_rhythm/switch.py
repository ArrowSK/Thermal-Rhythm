"""Explicit, non-restoring authorization to write heating setpoints."""
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError

async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([HeatingControlSwitch(entry)])

class HeatingControlSwitch(SwitchEntity):
    _attr_should_poll = False

    def __init__(self, entry):
        self.controller = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_heating_control"
        self._attr_name = f"{entry.title} heating control"

    @property
    def is_on(self):
        return self.controller.guard.armed

    @property
    def extra_state_attributes(self):
        return {"control_status": self.controller.guard.status}

    async def async_turn_on(self, **kwargs):
        if not self.controller.arm():
            raise HomeAssistantError("Heating control cannot be armed while the device is not in heat mode, a safety input is invalid, or an evaluation is in progress.")
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        self.controller.disarm()
        self.async_write_ha_state()

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.controller.subscribe(self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()
