"""Guarded household setpoint requests; no direct appliance commands."""
from homeassistant.components.number import NumberEntity, NumberDeviceClass, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.unit_conversion import TemperatureConverter

async def async_setup_entry(hass,entry,async_add_entities):
    async_add_entities([TemporaryTarget(entry,role) for role in ("heat","cool")
                        if entry.runtime_data.manual.request_entity(role)])

class TemporaryTarget(NumberEntity):
    _attr_should_poll=False
    _attr_device_class=NumberDeviceClass.TEMPERATURE
    _attr_mode=NumberMode.BOX

    def __init__(self,entry,role):
        self.z=entry.runtime_data
        self.role=role
        self._attr_unique_id=f"{entry.entry_id}_temporary_target_{role}"
        self._attr_name=f"{entry.title} temporary {'heating' if role=='heat' else 'cooling'} target"

    def convert(self,value):
        return TemperatureConverter.convert(value,UnitOfTemperature.CELSIUS,self.z.unit)

    @property
    def native_unit_of_measurement(self):
        return self.z.unit

    @property
    def native_min_value(self):
        return self.convert(self.z.options["protected_min_c"] if self.z.options["pet_guard"] else 5)

    @property
    def native_max_value(self):
        return self.convert(self.z.options["protected_max_c"] if self.z.options["pet_guard"] else 40)

    @property
    def native_step(self):
        return 1 if self.z.unit==UnitOfTemperature.FAHRENHEIT else .5

    @property
    def native_value(self):
        entity=self.z.manual.request_entity(self.role)
        return self.z.attrs.get("heating_targets" if self.role=="heat" else "cooling_targets",{}).get(entity)

    @property
    def available(self):
        return self.native_value is not None and self.z.manual.request_available(self.role)

    async def async_set_native_value(self,value):
        if not await self.z.manual.request_target(self.role,value):
            raise HomeAssistantError("Temperature change not accepted. Check automatic control, equipment and protection status.")

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.z.subscribe(self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()
