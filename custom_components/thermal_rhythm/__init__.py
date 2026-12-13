"""Thermal Rhythm integration."""
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

def _config_entry_schema(config):
    """Use HA's config-entry-only validator without importing HA in pure modules."""
    from homeassistant.helpers import config_validation as cv
    from .const import DOMAIN
    return cv.config_entry_only_config_schema(DOMAIN)(config)


CONFIG_SCHEMA = _config_entry_schema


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
    from .master import KEY
    manager=hass.data[KEY]
    first_setup=entry.entry_id not in manager.started_entries
    manager.started_entries.add(entry.entry_id)
    await controller.trv.async_load()
    await controller.manual.load()
    await controller.incidents.load()
    await controller.restart.load(first_setup)
    controller.initial_recovery = first_setup and controller.restart.auto_requested
    if controller.restart.store is not None:
        from homeassistant.core import HassJob
        entry.async_on_unload(hass.async_add_shutdown_job(HassJob(controller.restart.capture)))
    if (controller.options["control_mode"]=="emergency_only" or
            controller.options["control_mode"]==MODE_STANDALONE and controller.options["emergency_fixed_heater"]):
        await controller.emergency.load()
        if (first_setup or controller.restart.auto_requested) and controller.options["emergency_fixed_heater"]:
            controller.emergency.resume_requested=controller.emergency.resume_authorized
    entry.async_on_unload(hass.data[KEY].add(controller))
    entry.async_on_unload(controller.stop)
    platforms = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]
    if controller.manual.request_entity("heat") or controller.manual.request_entity("cool"):
        platforms.append(Platform.NUMBER)
    if controller.options["control_mode"] in (MODE_STANDALONE,"compatibility","emergency_only"):
        platforms.append(Platform.SWITCH)

    await hass.config_entries.async_forward_entry_setups(entry, platforms)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    controller.start()
    return True

async def _async_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    from .const import CONF_CLIMATE
    zone=getattr(entry,"runtime_data",None)
    if zone is not None and zone.configuration_current:
        # Validated household preferences have already been applied in place.
        return
    previous=getattr(zone,"source",None)
    current=entry.options.get(CONF_CLIMATE,entry.data.get(CONF_CLIMATE))
    if await hass.config_entries.async_reload(entry.entry_id) and previous and previous!=current:
        # Refresh only views the integration recognizes as unmodified. User
        # customizations remain untouched and may need a manual review.
        from .dashboard_update import async_refresh_dashboard
        await async_refresh_dashboard(hass)

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    from homeassistant.const import Platform
    from .const import MODE_STANDALONE
    controller = entry.runtime_data
    controller.disarm(preserve_restart=controller.restart.stopping)
    platforms = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]
    if controller.manual.request_entity("heat") or controller.manual.request_entity("cool"):
        platforms.append(Platform.NUMBER)
    if controller.options["control_mode"] in (MODE_STANDALONE,"compatibility","emergency_only"):
        platforms.append(Platform.SWITCH)

    return await hass.config_entries.async_unload_platforms(entry, platforms)

async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove only this deleted zone's integration-owned private state."""
    from homeassistant.helpers.storage import Store
    for kind in ("manual","maintenance","incidents","emergency_ir","restart"):
        await Store(hass,1,f"thermal_rhythm.{kind}.{entry.entry_id}").async_remove()
