"""Thermal Rhythm integration."""
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

async def async_setup(hass,config):
    from .master import async_setup_master
    await async_setup_master(hass)
    from .panel import async_setup_panel
    await async_setup_panel(hass)
    return True

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    from homeassistant.const import Platform
    from .controller import ZoneController
    from .const import MODE_STANDALONE

    controller = ZoneController(hass, entry)
    entry.runtime_data = controller
    await controller.trv.async_load()
    await controller.manual.load()
    await controller.incidents.load()
    from .master import KEY
    entry.async_on_unload(hass.data[KEY].add(controller))
    entry.async_on_unload(controller.stop)
    platforms = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]
    if controller.manual.request_entity("heat") or controller.manual.request_entity("cool"):
        platforms.append(Platform.NUMBER)
    if controller.options["control_mode"] in (MODE_STANDALONE,"compatibility"):
        platforms.append(Platform.SWITCH)

    await hass.config_entries.async_forward_entry_setups(entry, platforms)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    controller.start()
    return True

async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    from homeassistant.const import Platform
    from .const import MODE_STANDALONE
    controller = entry.runtime_data
    controller.disarm()
    platforms = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]
    if controller.manual.request_entity("heat") or controller.manual.request_entity("cool"):
        platforms.append(Platform.NUMBER)
    if controller.options["control_mode"] in (MODE_STANDALONE,"compatibility"):
        platforms.append(Platform.SWITCH)

    return await hass.config_entries.async_unload_platforms(entry, platforms)

async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove only this deleted zone's integration-owned private state."""
    from homeassistant.helpers.storage import Store
    for kind in ("manual","maintenance","incidents"):
        await Store(hass,1,f"thermal_rhythm.{kind}.{entry.entry_id}").async_remove()
