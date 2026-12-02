"""Independent temperature alerts, usable by native HA automations."""
from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import callback

async def async_setup_entry(hass, entry, async_add_entities):
    controller = entry.runtime_data
    if controller.options["maintenance_enabled"]:
        async_add_entities([MaintenanceDueSensor(entry)])
    if controller.options["thermal_window_detection"]:
        async_add_entities([VentilationSensor(entry)])
    if controller.options.get("room_temperature_entity") or controller.options["pet_guard"]:
        async_add_entities([TemperatureAlert(entry, key, title) for key,title in (
            ("low","temperature too low"), ("high","temperature too high"), ("fault","temperature monitor fault"))])

class TemperatureAlert(BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_should_poll = False

    def __init__(self, entry, key, title):
        self.controller = entry.runtime_data
        self.key = key
        self._attr_unique_id = f"{entry.entry_id}_temperature_{key}"
        self._attr_name = f"{entry.title} {title}"

    @property
    def available(self):
        return self.key == "fault" or self.controller.monitor.temperature_c is not None

    @property
    def is_on(self):
        monitor = self.controller.monitor
        if self.key == "fault":
            return monitor.status not in ("normal", "too_cold", "too_hot")
        return getattr(monitor, self.key)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.controller.subscribe(self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()

class VentilationSensor(BinarySensorEntity):
    """Inferred ventilation; intentionally not a window device class."""
    _attr_should_poll = False

    def __init__(self, entry):
        self.controller = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_suspected_ventilation"
        self._attr_name = f"{entry.title} suspected ventilation"

    @property
    def available(self):
        return self.controller.ventilation.reason not in ("disabled","insufficient_sensor_data","invalid_clock","cooling_possible","collecting_samples")

    @property
    def is_on(self):
        return self.controller.ventilation.suspected

    @property
    def extra_state_attributes(self):
        return {"reason":self.controller.ventilation.reason,"drop_c":self.controller.ventilation.drop_c}

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.controller.subscribe(self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()

class MaintenanceDueSensor(BinarySensorEntity):
    _attr_should_poll=False
    def __init__(self,entry):
        self.controller=entry.runtime_data
        self._attr_unique_id=f"{entry.entry_id}_valve_maintenance_due"
        self._attr_name=f"{entry.title} valve maintenance due"

    @property
    def is_on(self):
        return bool(self.controller.attrs.get("valve_maintenance_due"))

    @property
    def extra_state_attributes(self):
        return {"status":self.controller.attrs.get("valve_maintenance_status")}

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.controller.subscribe(self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()
