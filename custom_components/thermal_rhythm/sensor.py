"""Recommendation sensor preserving the v0.1 identity."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import callback

async def async_setup_entry(hass, entry, async_add_entities):
    entities=[ReferenceTemperatureSensor(entry)]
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
