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
            "pet_guard_enabled":options.get("pet_guard") is True,
            "pet_guard_cross_season":options.get("pet_guard_cross_season") is True,
            "frost_protection_enabled":options.get("frost_always_enabled") is True,
            "clean_restart_restore_enabled":options.get("resume_after_restart") is True,
            "heat_only_recovery_enabled":options.get("allow_heat_only_recovery") is True,
            "reported_emergency_recovery_enabled":options.get("allow_reported_emergency_recovery") is True,
        },
        "status":{
            "zone_loaded":bool(zone and not getattr(zone,"closed",True)),
            "armed":attributes.get("armed") is True,
            "using_backup_room_sensor":attributes.get("using_fallback_temperature") is True,
            "heat_only_recovery":attributes.get("heat_only_recovery") is True,
            "reported_cooling_recovery":attributes.get("reported_cooling_recovery") is True,
            "monitor_status":_choice(attributes.get("monitor_status"),{"normal","too_cold","too_hot","sensor_unavailable","sensor_stale","invalid_monitor_limits"}),
            "equipment_health":_choice(attributes.get("resilience_severity"),{"normal","advisory","information","warning","critical","emergency"}),
            "requested_hvac_mode":_choice(attributes.get("requested_hvac_mode"),{"idle","heat","cool"}),
            "restart_resume_status":_choice(attributes.get("restart_resume_status"),{"disabled","unsupported","no_checkpoint","waiting_for_fresh_evidence","checkpoint_rejected","storage_unavailable","cancelled","checkpoint_saved","checkpoint_changed","restored","restored_heat_only","waiting_for_cooling_reconciliation","unresolved_command","unresolved_recovery"}),
            "control_status":_choice(attributes.get("control_status"),{"armed","disarmed","master_paused","changeover_wait","waiting_physical_shutdown","minimum_run","rate_limited","awaiting_ack","acknowledged","starting_heat","starting_cool","updating_heat","updating_cool","stopping_heat","stopping_cool","maintaining_heat","maintaining_cool","idle","external_change","ack_timeout","command_failed","scope_suspended","heat_only_cooling_conflict","restart_storage_unavailable","sensor_stale","sensor_unavailable","external_hvac_conflict","physical_activity_conflict","physical_shutdown_timeout","health_evidence_unknown","configuration_changed","new_external_dependency","external_controller_active","custom_condition_blocked","manual_hold"}),
        },
    }
