"""Global persistent write permission; never an equipment power switch."""
import asyncio
import logging
from homeassistant.components.switch import SwitchEntity
from homeassistant.components.switch.const import DATA_COMPONENT
from homeassistant.helpers.storage import Store
from homeassistant.exceptions import HomeAssistantError

KEY="thermal_rhythm_master"
_LOGGER=logging.getLogger(__name__)

def enabled(hass):
    manager=getattr(hass,"data",{}).get(KEY)
    return manager.enabled if manager is not None else False

class Master:
    def __init__(self,hass):
        self.hass=hass
        self.enabled=False
        self.zones=set()
        self.lock=asyncio.Lock()
        self.store=Store(hass,1,"thermal_rhythm.master")
        self.storage_ok=False
        self.entity=None
        self.started_entries=set()

    async def load(self):
        try:
            value=await self.store.async_load()
            if value is not None and (not isinstance(value,dict) or type(value.get("enabled")) is not bool):
                raise ValueError("Invalid master state")
            self.enabled=value["enabled"] if value is not None else True
            self.storage_ok=True
        except Exception:
            self.enabled=False
            _LOGGER.exception("Thermal Rhythm master state unavailable; control paused")

    def add(self,zone):
        self.zones.add(zone)
        return lambda:self.zones.discard(zone)

    async def set_enabled(self,value):
        async with self.lock:
            if not value:
                # Close the gate before any asynchronous storage or device work.
                self.enabled=False
                for zone in tuple(self.zones):
                    zone.pause_master()
                    restart=getattr(zone,"restart",None)
                    if restart is not None:
                        async with zone.lock:
                            await restart.revoke()
                    emergency=getattr(zone,"emergency",None)
                    if emergency is not None:
                        emergency.resume_authorized=False
                        emergency.resume_requested=False
                        if zone.options.get("emergency_fixed_heater") and emergency.store is not None:
                            await emergency.persist()
            try:
                await self.store.async_save({"enabled":value})
                self.storage_ok=True
                self.enabled=value
            except Exception as err:
                self.enabled=False
                self.storage_ok=False
                for zone in tuple(self.zones):
                    zone.pause_master()
                raise HomeAssistantError("Master state could not be saved; automatic control remains paused. Zones will not rearm on restart.") from err
            finally:
                if self.entity and self.entity.hass:
                    self.entity.async_write_ha_state()
                for zone in tuple(self.zones):
                    zone.request()

class MasterSwitch(SwitchEntity):
    _attr_name="Thermal Rhythm automatic control"
    _attr_unique_id="thermal_rhythm_global_master"
    _attr_should_poll=False
    _attr_icon="mdi:thermometer-auto"
    def __init__(self,master):
        self.master=master
        self.entity_id="switch.thermal_rhythm_automatic_control"

    @property
    def is_on(self):
        return self.master.enabled

    @property
    def extra_state_attributes(self):
        return {"storage_ok":self.master.storage_ok,"resume_requires_zone_arming":True}

    async def async_turn_on(self,**kwargs):
        await self.master.set_enabled(True)

    async def async_turn_off(self,**kwargs):
        await self.master.set_enabled(False)

async def async_setup_master(hass):
    manager=Master(hass)
    hass.data[KEY]=manager
    await manager.load()
    manager.entity=MasterSwitch(manager)
    await hass.data[DATA_COMPONENT].async_add_entities([manager.entity])
