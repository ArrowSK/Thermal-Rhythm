"""Explicit authorization, with an opt-in clean-restart checkpoint."""
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError

async def async_setup_entry(hass, entry, async_add_entities):
    entities=[HeatingControlSwitch(entry)]
    if entry.runtime_data.options["fan_entities"]:
        entities.append(CirculationSwitch(entry))
    async_add_entities(entities)

class HeatingControlSwitch(SwitchEntity):
    _attr_should_poll = False

    def __init__(self, entry):
        self.controller = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_heating_control"
        self._attr_name = f"{entry.title} " + ("emergency backup control" if self.controller.options["control_mode"]=="emergency_only" else "compatibility control" if self.controller.bridge else "climate control" if self.controller.coordinator else "heating control")

    @property
    def is_on(self):
        return self.controller.active_guard.armed

    @property
    def extra_state_attributes(self):
        return {"control_status": self.controller.active_guard.status,
                "restart_resume_status":self.controller.restart.status,
                "last_arm_failure":self.controller.last_arm_failure}

    async def async_turn_on(self, **kwargs):
        emergency=self.controller.emergency
        fixed=self.controller.options.get("emergency_fixed_heater") is True
        if fixed:
            emergency.resume_authorized=True
            if not await emergency.persist():
                emergency.resume_authorized=False
                raise HomeAssistantError("Backup authorization could not be saved; control remains paused.")
        async with self.controller.lock:
            armed=self.controller.arm()
            if armed and not await self.controller.restart.checkpoint():
                self.controller.disarm()
                armed=False
                self.controller.last_arm_failure="Primary restart authorization could not be saved."
        if not armed:
            if fixed:
                emergency.resume_authorized=False
                await emergency.persist()
            self.async_write_ha_state()
            self.controller.request()
            if self.controller.last_arm_failure:
                raise HomeAssistantError(self.controller.last_arm_failure)
            if self.controller.options["control_mode"]=="emergency_only":
                raise HomeAssistantError("Emergency backup cannot be armed. Check the room sensor, fixed heat-pump and electrical confirmations, and other automations or scripts that can control the backup device.")
            raise HomeAssistantError("Climate control cannot be armed. Review device capabilities, ownership, activity confirmation, safety inputs and current operating mode.")
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        emergency=self.controller.emergency
        emergency.resume_authorized=False
        emergency.resume_requested=False
        self.controller.disarm()
        async with self.controller.lock:
            if not await self.controller.restart.revoke():
                raise HomeAssistantError("Control is disarmed but its restart checkpoint could not be revoked.")
            if self.controller.options.get("emergency_fixed_heater") is True and not await emergency.persist():
                raise HomeAssistantError("Backup was disarmed but its saved authorization could not be updated.")
        self.async_write_ha_state()

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.controller.subscribe(self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()

class CirculationSwitch(HeatingControlSwitch):
    def __init__(self,entry):
        super().__init__(entry)
        self._attr_unique_id=f"{entry.entry_id}_circulation_control"
        self._attr_name=f"{entry.title} circulation control"

    @property
    def is_on(self):
        return self.controller.circulation.armed

    @property
    def extra_state_attributes(self):
        return {"fan_status":self.controller.attrs.get("fan_status",{})}

    async def async_turn_on(self,**kwargs):
        if not self.controller.circulation.arm():
            raise HomeAssistantError("Circulation cannot be armed. Review occupancy, sensors, fan ownership and safety verification.")
        self.controller.request()
        self.async_write_ha_state()

    async def async_turn_off(self,**kwargs):
        self.controller.circulation.stop()
        self.controller.request()
        self.async_write_ha_state()
