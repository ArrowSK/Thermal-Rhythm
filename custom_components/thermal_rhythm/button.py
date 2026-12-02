"""Explicit, expiring backup approval; does not dispatch an equipment command."""
from time import monotonic
from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

async def async_setup_entry(hass,entry,async_add_entities):
    controller=entry.runtime_data
    entities=[IncidentAction(entry,"ack"),IncidentAction(entry,"snooze")]
    if controller.coordinator and controller.options["failover_policy"]=="manual":
        entities.extend(BackupApproval(entry,role) for role in ("heat","cool") if controller.options.get("backup_"+role+"_entity"))
    if controller.options["manual_override_enabled"]:
        entities.append(ResumeAdaptive(entry))
    async_add_entities(entities)

class BackupApproval(ButtonEntity):
    def __init__(self,entry,role):
        self.controller=entry.runtime_data
        self.role=role
        self._attr_unique_id=f"{entry.entry_id}_approve_backup_{role}"
        self._attr_name=f"{entry.title} approve backup {role}"

    async def async_press(self):
        if self.controller.closed or not self.controller.master_enabled or not self.controller.coordinator.failover.approve(self.role,monotonic()):
            raise HomeAssistantError("Backup approval requires a confirmed current primary fault and manual failover policy.")
        self.controller.request()

class ResumeAdaptive(ButtonEntity):
    """Cancel a hold, without granting new control authorization."""
    def __init__(self,entry):
        self.controller=entry.runtime_data
        self._attr_unique_id=f"{entry.entry_id}_resume_adaptive"
        self._attr_name=f"{entry.title} resume adaptive temperature"

    async def async_press(self):
        if self.controller.closed:
            raise HomeAssistantError("Zone unavailable")
        await self.controller.manual.resume()

class IncidentAction(ButtonEntity):
    def __init__(self,entry,action):
        self.controller=entry.runtime_data
        self.action=action
        self._attr_unique_id=f"{entry.entry_id}_incident_{action}"
        self._attr_name=f"{entry.title} "+("acknowledge climate incident" if action=="ack" else "snooze climate incident")

    async def async_press(self):
        if self.controller.closed:
            raise HomeAssistantError("Zone unavailable")
        await self.controller.incidents.action(self.action)
