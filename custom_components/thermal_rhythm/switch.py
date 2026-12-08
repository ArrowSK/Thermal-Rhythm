"""Explicit persistent Auto permission and separate runtime status."""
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
        restart=self.controller.restart
        return restart.auto_requested if restart.auto_mode else self.controller.active_guard.armed

    @property
    def extra_state_attributes(self):
        restart=self.controller.restart
        return {"automatic_permission":self.is_on,"runtime_armed":self.controller.active_guard.armed,
                "persistent_auto":restart.auto_mode,"control_status": self.controller.active_guard.status,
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
        restart=self.controller.restart
        async with self.controller.lock:
            if restart.auto_mode:
                if restart.auto_requested:
                    self.controller.request()
                    return
                if not await restart.begin_auto():
                    raise HomeAssistantError("Auto permission could not be saved; control remains paused.")
            armed=self.controller.arm()
            if armed and not await restart.checkpoint():
                self.controller.disarm()
                armed=False
                self.controller.last_arm_failure="Primary restart authorization could not be saved."
                if restart.auto_mode:
                    await restart.block_auto(restart.status)
            elif not armed and restart.auto_mode:
                # The initial request is saved. Equipment/policy readiness
                # is evaluated again on state changes and the periodic tick.
                restart.status="waiting_for_initial_arm"
                if fixed:
                    emergency.resume_requested=True
                self.async_write_ha_state()
                self.controller.request()
                return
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
        self.controller.restart.auto_requested=False
        self.controller.restart.awaiting_initial_arm=False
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
