"""Privacy-conscious, explicitly allowlisted zone diagnostics."""
from __future__ import annotations

from typing import TYPE_CHECKING

from .const import DEFAULTS

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


def _choice(value, choices):
    return value if isinstance(value, str) and value in choices else "unknown"


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Report technical status without names, entity IDs, values or household data."""
    options={**DEFAULTS,**entry.data,**entry.options}
    zone=getattr(entry,"runtime_data",None)
    attributes=getattr(zone,"attrs",{}) if zone else {}
    if not isinstance(attributes,dict):
        attributes={}
    points=options.get("curve_points")
    return {
        "schema_version":1,
        "entry_version":entry.version,
        "configuration":{
            "control_mode":_choice(options.get("control_mode"),{"observe","standalone","compatibility","emergency_only"}),
            "equipment_mode":_choice(options.get("equipment_mode"),{"heating","cooling","combined","reversible"}),
            "rhythm_enabled":options.get("rhythm_enabled") is True,
            "continuous_curve":options.get("continuous_curve") is True,
            "additional_schedule_points":len(points) if isinstance(points,list) else None,
            "independent_room_sensor_configured":bool(options.get("room_temperature_entity")),
            "backup_room_sensor_configured":bool(options.get("room_temperature_fallback_entity")),
            "device_increment_configured":options.get("primary_step_c") is not None,
        },
        "status":{
            "zone_loaded":bool(zone and not getattr(zone,"closed",True)),
            "armed":attributes.get("armed") is True,
            "using_backup_room_sensor":attributes.get("using_fallback_temperature") is True,
            "monitor_status":_choice(attributes.get("monitor_status"),{"normal","too_cold","too_hot","sensor_unavailable","sensor_stale","invalid_monitor_limits"}),
            "equipment_health":_choice(attributes.get("resilience_severity"),{"normal","advisory","warning","critical"}),
        },
    }
