"""Guarded household setpoint requests; no direct appliance commands."""
from homeassistant.components.number import NumberEntity, NumberDeviceClass, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.unit_conversion import TemperatureConverter
from .engine import finite_number
from .rhythm import protected_target, resolve_primary_step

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

    def _grid(self):
        entity=self.z.manual.request_entity(self.role)
        state=self.z.hass.states.get(entity) if entity else None
        if state is None or state.state in ("unknown","unavailable"):
            return None
        a=state.attributes
        step=finite_number(resolve_primary_step(a.get("target_temp_step"),
            self.z.options.get("primary_step_c") if entity==self.z.source else None,self.z.unit))
        lower=self.convert(self.z.options["protected_min_c"] if self.z.options["pet_guard"] else 5)
        upper=self.convert(self.z.options["protected_max_c"] if self.z.options["pet_guard"] else 40)
        minimum=protected_target(lower,a.get("min_temp"),a.get("max_temp"),step,lower=lower,upper=upper).target
        maximum=protected_target(upper,a.get("min_temp"),a.get("max_temp"),step,lower=lower,upper=upper).target
        return (minimum,maximum,step) if minimum is not None and maximum is not None and minimum<maximum and step is not None else None

    @property
    def native_min_value(self):
        grid=self._grid()
        return grid[0] if grid else self.convert(self.z.options["protected_min_c"] if self.z.options["pet_guard"] else 5)

    @property
    def native_max_value(self):
        grid=self._grid()
        return grid[1] if grid else self.convert(self.z.options["protected_max_c"] if self.z.options["pet_guard"] else 40)

    @property
    def native_step(self):
        grid=self._grid()
        return grid[2] if grid else 1 if self.z.unit==UnitOfTemperature.FAHRENHEIT else .5

    @property
    def native_value(self):
        entity=self.z.manual.request_entity(self.role)
        return self.z.attrs.get("comfort_targets",{}).get(self.role,{}).get(entity)

    @property
    def available(self):
        return self.native_value is not None and self._grid() is not None and self.z.manual.request_available(self.role)

    async def async_set_native_value(self,value):
        if not await self.z.manual.request_target(self.role,value):
            raise HomeAssistantError("Temperature change not accepted. Check automatic control, equipment and protection status.")

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.z.subscribe(self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()
