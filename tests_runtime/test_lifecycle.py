"""Real HA lifecycle, entity registry, websocket permissions and service tests."""
import pytest
from pytest_homeassistant.common import MockConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.exceptions import HomeAssistantError
from homeassistant.const import Platform
from homeassistant.components.climate import ClimateEntityFeature

DOMAIN="thermal_rhythm"

def source(hass,entity="climate.test"):
    hass.states.async_set(entity,"heat",{"temperature":22,"current_temperature":21,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)})

def entry(hass,entity="climate.test",mode="observe"):
    e=MockConfigEntry(domain=DOMAIN,title="Test room",
        data={"climate_entity":entity,"reference_temperature_c":22},
        options={"control_mode":mode,"resilience_notifications":False})
    e.add_to_hass(hass)
    return e

def entity(hass,e,domain,suffix):
    return er.async_get(hass).async_get_entity_id(domain,DOMAIN,f"{e.entry_id}_{suffix}")

async def setup_zone(hass,e):
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()

async def test_config_entry_only_schema_uses_home_assistant_validator(hass:HomeAssistant):
    from custom_components.thermal_rhythm import CONFIG_SCHEMA
    from homeassistant.helpers import config_validation as cv
    config={"another_integration":{"enabled":True}}
    assert CONFIG_SCHEMA(config)==cv.config_entry_only_config_schema(DOMAIN)(config)
    assert callable(CONFIG_SCHEMA)

async def test_real_setup_reload_unload_and_stable_ids(hass:HomeAssistant):
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    target=entity(hass,e,"sensor","recommended_temperature")
    status=entity(hass,e,"sensor","household_status")
    assert target and status
    assert float(hass.states.get(target).state)==22
    assert hass.states.get(status).state=="Monitoring only"
    assert entity(hass,e,"switch","heating_control") is None
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert entity(hass,e,"sensor","recommended_temperature")==target
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(target) is None or hass.states.get(target).state=="unavailable"

@pytest.mark.parametrize("outcome",["restore","reload","changed_target","paused","unclean"])
async def test_clean_restart_authorization_is_one_use_and_revalidated(hass:HomeAssistant,outcome):
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    source(hass)
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"resume_after_restart":True})
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    z=e.runtime_data
    assert z.active_guard.armed
    if outcome!="unclean":
        await z.restart.capture()
        assert z.restart.status=="checkpoint_saved"
    if outcome=="paused":
        await hass.services.async_call("switch","turn_off",{"entity_id":switch},blocking=True)
    if outcome=="changed_target":
        attrs=dict(hass.states.get("climate.test").attributes)
        hass.states.async_set("climate.test","heat",{**attrs,"temperature":23})
    else:
        source(hass)
    if outcome!="reload":
        hass.data["thermal_rhythm_master"].started_entries.clear()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data.active_guard.armed is (outcome=="restore")
    if outcome=="restore":
        assert e.runtime_data.restart.status=="restored"
        # A consumed checkpoint cannot be replayed by a subsequent crash.
        hass.data["thermal_rhythm_master"].started_entries.clear()
        assert await hass.config_entries.async_reload(e.entry_id)
        await hass.async_block_till_done()
        assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_emergency_mode_has_separate_arm_and_survives_reload_disarmed(hass:HomeAssistant):
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    source(hass)
    hass.states.async_set("climate.backup","off",{"hvac_modes":["off","heat","cool"],
        "temperature":20,"min_temp":16,"max_temp":30,"target_temp_step":1,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)})
    hass.states.async_set("sensor.room","21",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"control_mode":"emergency_only",
        "backup_heat_entity":"climate.backup","backup_heat_approved":True,
        "parallel_load_verified":True,"emergency_ir_unverified":True,"failover_policy":"automatic",
        "pet_guard":True,"room_temperature_entity":"sensor.room","resilience_notifications":False,
        "migration_review":["Unmapped boiler controller input"],"migration_review_confirmed":False})
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    assert switch and not e.runtime_data.emergency.armed
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    assert e.runtime_data.emergency.armed
    assert not e.runtime_data.coordinator.machine.armed
    assert e.runtime_data.attrs["failover_phase"]=="normal"
    assert hass.states.get("climate.test").state=="heat"
    assert hass.states.get("climate.backup").state=="off"
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert not e.runtime_data.emergency.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_fixed_backup_authorization_restores_only_after_new_ha_session(hass:HomeAssistant):
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    source(hass)
    hass.states.async_set("climate.backup","off",{"hvac_modes":["off","heat"],
        "temperature":20,"min_temp":10,"max_temp":45,"target_temp_step":1,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)})
    hass.states.async_set("sensor.room","21",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"control_mode":"emergency_only",
        "backup_heat_entity":"climate.backup","backup_heat_approved":True,
        "parallel_load_verified":True,"emergency_fixed_heater":True,"failover_policy":"automatic",
        "pet_guard":True,"room_temperature_entity":"sensor.room","resilience_notifications":False})
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    assert e.runtime_data.emergency.armed
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert not e.runtime_data.emergency.armed
    # A new manager session represents a Home Assistant restart, not an integration reload.
    hass.data["thermal_rhythm_master"].started_entries.clear()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data.emergency.armed
    await hass.services.async_call("switch","turn_off",{"entity_id":switch},blocking=True)
    hass.data["thermal_rhythm_master"].started_entries.clear()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert not e.runtime_data.emergency.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_fixed_backup_and_primary_rearm_after_simulated_restart(hass:HomeAssistant):
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    attrs={"hvac_modes":["off","heat"],"temperature":22,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)}
    hass.states.async_set("climate.test","off",attrs)
    hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    hass.states.async_set("binary_sensor.heat","off")
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"backup_heat_entity":"climate.backup",
        "backup_heat_approved":True,"parallel_load_verified":True,"emergency_fixed_heater":True,
        "failover_policy":"automatic","pet_guard":True,"room_temperature_entity":"sensor.room",
        "heat_activity_entity":"binary_sensor.heat","space_heating_off_safe":True,"season_strategy":"heating"})
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    assert e.runtime_data.coordinator.machine.armed and e.runtime_data.emergency.armed
    hass.data["thermal_rhythm_master"].started_entries.clear()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data.emergency.armed
    assert e.runtime_data.coordinator.machine.armed
    assert await hass.config_entries.async_unload(e.entry_id)

@pytest.mark.parametrize("outcome",["resume","prolonged","reserve_unavailable","disarm","interrupted_command","reload","changed_configuration","restored_sensor"])
async def test_durable_primary_restart_revalidates_independently(hass:HomeAssistant,outcome):
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    attrs={"hvac_modes":["off","heat"],"temperature":22,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)}
    hass.states.async_set("climate.test","off",attrs)
    hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    hass.states.async_set("binary_sensor.heat","off")
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"backup_heat_entity":"climate.backup",
        "backup_heat_approved":True,"parallel_load_verified":True,"emergency_fixed_heater":True,
        "resume_after_restart":True,"failover_policy":"automatic","pet_guard":True,
        "room_temperature_entity":"sensor.room","heat_activity_entity":"binary_sensor.heat",
        "space_heating_off_safe":True,"season_strategy":"heating"})
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    assert e.runtime_data.active_guard.armed
    if outcome=="disarm":
        await hass.services.async_call("switch","turn_off",{"entity_id":switch},blocking=True)
    if outcome=="interrupted_command":
        assert await e.runtime_data.restart.checkpoint(command_pending=True)
    if outcome in ("prolonged","changed_configuration"):
        record=await e.runtime_data.restart.store.async_load()
        if outcome=="prolonged":
            record["at"]-=7*24*3600
        else:
            record["configuration"]="different"
        await e.runtime_data.restart.store.async_save(record)
    if outcome=="reserve_unavailable":
        hass.states.async_set("climate.backup","unavailable",{})
    if outcome=="restored_sensor":
        hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C","restored":True})
    hass.states.async_set("climate.test","off",attrs)
    if outcome!="reload":
        # A process restart does not run the ordinary integration-reload evaluation.
        e.runtime_data.restart.stopping=True
        hass.data["thermal_rhythm_master"].started_entries.clear()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data.active_guard.armed is (outcome in ("resume","prolonged","reserve_unavailable")), (e.runtime_data.restart.status,e.runtime_data.restart.pending,e.runtime_data.last_arm_failure)
    if outcome=="interrupted_command":
        assert e.runtime_data.restart.status=="unresolved_command"
        assert hass.states.get(switch).state=="on"
        assert hass.states.get(switch).attributes["runtime_armed"] is False
        await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
        await hass.async_block_till_done()
        assert not e.runtime_data.active_guard.armed
        assert e.runtime_data.restart.status=="unresolved_command"
    if outcome=="restored_sensor":
        assert e.runtime_data.restart.status=="waiting_for_fresh_evidence"
        hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
        await hass.async_block_till_done()
        assert e.runtime_data.active_guard.armed
    await hass.config_entries.async_unload(e.entry_id)

@pytest.mark.parametrize("independent_feedback",[False,True])
async def test_combined_primary_restart_with_assumed_cooler_and_missing_reserve(hass:HomeAssistant,independent_feedback):
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    attrs={"hvac_modes":["off","heat"],"temperature":22,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)}
    cooler={**attrs,"hvac_modes":["off","cool"],"assumed_state":True}
    hass.states.async_set("climate.test","off",attrs)
    hass.states.async_set("climate.ac","off",cooler)
    hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    if independent_feedback:
        hass.states.async_set("binary_sensor.cool_activity","off")
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"combined",
        "additional_cooling_entities":["climate.ac"],"backup_heat_entity":"climate.backup",
        "backup_heat_approved":True,"parallel_load_verified":True,"emergency_fixed_heater":True,
        "fixed_backup_reported_activity":True,"resume_after_restart":True,"failover_policy":"automatic",
        "cool_activity_entity":"binary_sensor.cool_activity" if independent_feedback else None,
        "pet_guard":True,"room_temperature_entity":"sensor.room","space_heating_off_safe":True,
        "season_strategy":"heating"})
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    if not independent_feedback:
        # Manual control remains available with its existing reported-state
        # opt-in; enabling durable recovery must not accept assumed shutdown.
        with pytest.raises(HomeAssistantError):
            await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
        assert not e.runtime_data.active_guard.armed
        await hass.config_entries.async_unload(e.entry_id)
        return
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    assert e.runtime_data.active_guard.armed
    # Freeze the old process before publishing post-restart observations.
    e.runtime_data.restart.stopping=True
    hass.states.async_set("climate.test","off",attrs)
    hass.states.async_set("climate.ac","off",cooler)
    hass.states.async_set("binary_sensor.cool_activity","off")
    hass.states.async_set("climate.backup","unavailable",{})
    hass.data["thermal_rhythm_master"].started_entries.clear()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data.active_guard.armed
    assert not e.runtime_data.emergency.armed
    assert e.runtime_data.attrs["resilience_reason"]=="reserve_not_ready"
    await hass.config_entries.async_unload(e.entry_id)

@pytest.mark.parametrize("outcome",["quiet","unavailable","active","disarm","interrupted","overheat","active_after_restore","ac_pause","ac_feedback_lost","ac_reboot","ac_auto_off","ac_reactivated","ac_native_change","ac_long_delay","ac_active_feedback","second_restart","live_cooler_loss","reserve_with_unknown_cooler","native_command_applied","native_command_unchanged","native_command_diverged","startup_target_transient","startup_target_persistent","startup_mode_drift","startup_controller","startup_controller_off","startup_controller_timeout","startup_heater_unavailable","legacy_blocked_mismatch","interrupted_readonly_recovery","full_scope_recovery","room_sensor_recovery","reserve_reconnect","live_native_interruption","reported_emergency_recovery","reported_emergency_blocked"])
async def test_opt_in_heat_only_recovery_without_physical_cooling_evidence(hass:HomeAssistant,outcome):
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    attrs={"hvac_modes":["off","heat"],"temperature":19.5,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)}
    cooler={**attrs,"hvac_modes":["off","cool"],"assumed_state":True}
    hass.states.async_set("climate.test","heat",attrs)
    hass.states.async_set("climate.ac","off",cooler)
    hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"combined",
        "additional_cooling_entities":["climate.ac"],"backup_heat_entity":"climate.backup",
        "backup_heat_approved":True,"parallel_load_verified":True,"emergency_fixed_heater":True,
        "fixed_backup_reported_activity":True,"resume_after_restart":True,"allow_heat_only_recovery":True,
        "allow_heat_resume_after_ac_off":outcome.startswith("ac_"),
        **({"compressor_off_minutes":9} if outcome=="ac_long_delay" else {}),
        "allow_reported_emergency_recovery":outcome.startswith("reported_emergency"),
        "failover_policy":"automatic","pet_guard":True,"pet_guard_cross_season":True,
        "room_temperature_entity":"sensor.room","space_heating_off_safe":True,
        "heat_standby_policy":"protected","season_strategy":"heating"})
    if outcome.startswith("startup_controller"):
        hass.states.async_set("automation.legacy","off")
        hass.config_entries.async_update_entry(e,options={**e.options,"compatibility_automation_entity":"automation.legacy"})
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    z=e.runtime_data
    assert z.active_guard.armed
    record=await z.restart.store.async_load()
    assert record["heat_only"] and record["cooling_reported_quiet"]
    assert set(record["equipment"])=={"climate.test"}
    assert not z.coordinator.heat_only  # manual combined session remains unchanged
    if outcome=="disarm":
        await hass.services.async_call("switch","turn_off",{"entity_id":switch},blocking=True)
    if outcome=="interrupted":
        assert await z.restart.checkpoint(command_pending=True)
    if outcome.startswith("native_command_"):
        assert await z.restart.checkpoint(command_pending=True,
            command=("climate","set_hvac_mode",{"entity_id":"climate.test","hvac_mode":"off"}))
        if outcome=="native_command_unchanged":
            record=await z.restart.store.async_load()
            record["at"]-=120
            await z.restart.store.async_save(record)
    if outcome=="legacy_blocked_mismatch":
        record=await z.restart.store.async_load()
        await z.restart.store.async_save({"auto_requested":True,"auto_blocked":True,
            "configuration":record["configuration"],"blocked_reason":"checkpoint_changed"})
    if outcome=="interrupted_readonly_recovery":
        record=await z.restart.store.async_load()
        await z.restart.store.async_save({**record,"recovery_pending":True,"recovery_readonly":True})
    if outcome=="live_cooler_loss":
        hass.states.async_set("climate.ac","unavailable",{})
        await hass.async_block_till_done()
        assert z.active_guard.armed
        assert z.coordinator.heat_only
        assert z.emergency.armed
        record=await z.restart.store.async_load()
        assert record["heat_only"] and record["cooling_reported_quiet"]
    # Reports below belong to the new process, not the old controller.
    z.restart.stopping=True
    correction_calls=[]
    if outcome.startswith("startup_") or outcome in ("native_command_diverged","legacy_blocked_mismatch"):
        async def acknowledge_native(call):
            data=dict(call.data)
            correction_calls.append(data)
            assert data["entity_id"]=="climate.test"
            device=hass.states.get(data["entity_id"])
            updated=dict(device.attributes)
            if "temperature" in data:
                updated["temperature"]=data["temperature"]
            hass.states.async_set(device.entity_id,data.get("hvac_mode",device.state),updated)
        hass.services.async_register("climate","set_temperature",acknowledge_native)
        hass.services.async_register("climate","set_hvac_mode",acknowledge_native)
    if outcome=="active":
        hass.states.async_set("climate.ac","cool",cooler)
    elif outcome in ("unavailable","reserve_with_unknown_cooler","live_cooler_loss"):
        hass.states.async_set("climate.ac","unavailable",{})
        if outcome=="unavailable":
            hass.states.async_set("climate.backup","unavailable",{})
    else:
        hass.states.async_set("climate.ac","off",cooler)
    if outcome=="native_command_applied":
        hass.states.async_set("climate.test","off",attrs)
    elif outcome in ("native_command_diverged","startup_target_transient","startup_target_persistent"):
        hass.states.async_set("climate.test","heat",{**attrs,"temperature":24})
    elif outcome=="startup_mode_drift":
        hass.states.async_set("climate.test","off",attrs)
    elif outcome=="startup_heater_unavailable":
        hass.states.async_set("climate.test","unavailable",{})
    else:
        hass.states.async_set("climate.test","heat",attrs)
    if outcome.startswith("startup_controller"):
        hass.states.async_set("automation.legacy","unavailable")
    hass.data["thermal_rhythm_master"].started_entries.clear()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    z=e.runtime_data
    if outcome.startswith("startup_controller"):
        assert z.attrs["startup_phase"]=="controller",z.attrs
        assert not z.active_guard.armed and z.incidents.incident.severity=="normal"
        z.restart.waiting_since-=661
        z.loaded_at-=661
        z.request()
        await hass.async_block_till_done()
        assert z.incidents.incident.severity=="normal"
        assert not correction_calls and not z.active_guard.armed
        if outcome=="startup_controller_timeout":
            z.loaded_at-=540
            z.restart.waiting_since-=540
        else:
            hass.states.async_set("automation.legacy","off" if outcome=="startup_controller_off" else "on")
        z.request()
        await hass.async_block_till_done()
        if outcome=="startup_controller_off":
            assert z.incidents.incident.severity=="normal"
            assert z.attrs["resilience_reason"]!="external_controller_active"
        else:
            assert z.incidents.incident.reason=="external_controller_active"
            assert not correction_calls and not z.active_guard.armed
        await hass.config_entries.async_unload(e.entry_id)
        return
    if outcome=="legacy_blocked_mismatch":
        assert z.restart.auto_requested and z.restart.awaiting_initial_arm and not z.active_guard.armed
        z.loaded_at-=91
        z.request()
        await hass.async_block_till_done()
        assert z.active_guard.armed and z.restart.auto_requested
        await hass.config_entries.async_unload(e.entry_id)
        return
    if outcome.startswith("startup_"):
        if outcome=="startup_heater_unavailable":
            assert not z.active_guard.armed and z.restart.auto_requested
            assert z.restart.pending is not None
            # Verify a continuous outage is quiet initially, escalates only
            # after ten minutes, and continues trying without manual rearm.
            assert z.attrs["resilience_severity"] not in ("critical","emergency")
            assert z.restart.waiting_since is not None
            z.restart.waiting_since-=601
            z.request()
            await hass.async_block_till_done()
            assert z.attrs["resilience_reason"]=="primary_restart_heater_unavailable"
            assert z.restart.pending is not None and z.restart.auto_requested
            hass.states.async_set("climate.test","heat",{**attrs,"temperature":24})
            await hass.async_block_till_done()
            assert z.restart.waiting_since is None
        assert z.active_guard.armed and z.restart.auto_requested,(z.restart.status,z.last_arm_failure)
        assert z.coordinator.heat_only
        assert z.restart.pending is None
        saved=await z.restart.store.async_load()
        assert saved["authorized"] and saved["auto_requested"]
        if outcome!="startup_mode_drift":
            assert correction_calls and hass.states.get("climate.test").attributes["temperature"]==19.5
        assert z.attrs["resilience_severity"] not in ("critical","emergency")
        await hass.config_entries.async_unload(e.entry_id)
        return
    if outcome=="native_command_diverged":
        assert not z.active_guard.armed and z.restart.auto_requested
        assert z.restart.status=="waiting_for_command_reconciliation"
        # A fresh native report beyond the acknowledgement window permits a
        # new decision, without replaying the interrupted OFF request.
        z.restart.pending["at"]-=120
        hass.states.async_set("climate.test","heat",{**attrs,"temperature":24})
        z.request()
        await hass.async_block_till_done()
        assert z.active_guard.armed and z.restart.auto_requested
        assert correction_calls and all(call.get("hvac_mode")!="off" for call in correction_calls)
        assert hass.states.get("climate.test").attributes["temperature"]==19.5
        await hass.config_entries.async_unload(e.entry_id)
        return
    assert z.active_guard.armed is (outcome not in ("active","disarm","interrupted","native_command_diverged")), (z.restart.status,z.last_arm_failure)
    if z.active_guard.armed:
        assert z.coordinator.heat_only
        assert set(z.coordinator.roles)=={"climate.test"}
        assert z.attrs["heat_only_recovery"]
        assert not z.coordinator._heat_only_dispatch_safe("climate","set_hvac_mode",{"entity_id":"climate.ac","hvac_mode":"cool"})
        if outcome in ("reserve_with_unknown_cooler","live_cooler_loss"):
            assert z.emergency.armed
            assert z.emergency.eligible()
            hass.states.async_set("climate.ac","cool",cooler)
            assert not z.emergency.eligible()
            hass.states.async_set("climate.ac","unavailable",{})
        if outcome=="full_scope_recovery":
            hass.states.async_set("climate.test","heat",attrs)
            hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
            hass.states.async_set("climate.ac","off",{**cooler,"assumed_state":False})
            await hass.async_block_till_done()
            assert z.active_guard.armed and not z.coordinator.heat_only
            assert set(z.coordinator.roles)=={"climate.test","climate.ac"}
            assert not (await z.restart.store.async_load()).get("heat_only")
            # Pet Guard can use the normal guarded changeover again.
            from custom_components.thermal_rhythm.heating import Policy
            from custom_components.thermal_rhythm.rhythm import Monitor
            advice,_,_,valid=z.coordinator.calculate(Policy(27,"pet_protection_high",True),Monitor(28,"too_hot"))
            assert valid and advice.mode=="cool"
        if outcome=="room_sensor_recovery":
            hass.states.async_set("sensor.room","unavailable",{"device_class":"temperature","unit_of_measurement":"°C"})
            await hass.async_block_till_done()
            assert z.active_guard.armed and z.emergency.resume_authorized
            hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
            await hass.async_block_till_done()
            assert z.active_guard.armed and z.emergency.armed
        if outcome=="live_native_interruption":
            assert await z.restart.checkpoint(command_pending=True,
                command=("climate","set_hvac_mode",{"entity_id":"climate.test","hvac_mode":"off"}))
            z.coordinator.machine.stop("power_interrupted_command")
            z.request()
            await hass.async_block_till_done()
            assert z.restart.pending is not None and not z.active_guard.armed
            assert z.emergency.armed and z.emergency.resume_authorized
            hass.states.async_set("climate.test","off",attrs)
            hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
            z.request()
            await hass.async_block_till_done()
            assert z.active_guard.armed and z.coordinator.heat_only and z.emergency.armed
        if outcome=="reserve_reconnect":
            hass.states.async_set("climate.backup","unavailable",{})
            await hass.async_block_till_done()
            assert z.active_guard.armed and z.emergency.resume_authorized
            hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
            await hass.async_block_till_done()
            assert z.active_guard.armed and z.emergency.armed
        if outcome.startswith("reported_emergency"):
            commands=[]
            async def act(call):
                data=dict(call.data)
                commands.append((call.service,data))
                device=hass.states.get(data["entity_id"])
                values=dict(device.attributes)
                if "temperature" in data:
                    values["temperature"]=data["temperature"]
                hass.states.async_set(device.entity_id,data.get("hvac_mode",device.state),values)
            hass.services.async_register("climate","set_hvac_mode",act)
            hass.services.async_register("climate","set_temperature",act)
            hass.states.async_set("climate.ac","off",cooler)
            if outcome=="reported_emergency_blocked":
                hass.states.async_set("climate.backup","unavailable",{})
            else:
                hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
            hass.states.async_set("sensor.room","28",{"device_class":"temperature","unit_of_measurement":"°C"})
            await hass.async_block_till_done()
            z.request()
            await hass.async_block_till_done()
            assert hass.states.get("climate.test").state=="off"
            assert all(data["entity_id"]!="climate.ac" for _,data in commands)
            if outcome=="reported_emergency_blocked":
                assert z.coordinator.heat_only and not z.coordinator.reported_cooling_recovery
            else:
                assert z.active_guard.armed and not z.coordinator.heat_only
                assert z.attrs["reported_cooling_recovery"]
                m=z.coordinator.machine
                # A new report after the OFF command establishes the quiet
                # interval; do not rely on sub-millisecond clock alignment
                # between the mock service acknowledgement and monotonic time.
                hass.states.async_set("climate.test","off",{**attrs,"hvac_action":"off"})
                z.request()
                await hass.async_block_till_done()
                assert m.quiet_since is not None
                m.quiet_since-=max(z.options["changeover_minutes"],z.options["compressor_off_minutes"])*60+1
                if m.sent is not None:
                    m.sent-=120
                z.request()
                await hass.async_block_till_done()
                assert any(data["entity_id"]=="climate.ac" and data.get("hvac_mode")=="cool" for _,data in commands)
                assert hass.states.get("climate.ac").state=="cool"
                assert z.emergency.resume_authorized
        if outcome=="overheat":
            hass.states.async_set("sensor.room","28",{"device_class":"temperature","unit_of_measurement":"°C"})
            await hass.async_block_till_done()
            assert z.attrs["requested_hvac_mode"]!="cool"
            assert z.attrs["resilience_severity"] in ("critical","emergency")
        if outcome=="active_after_restore" or outcome.startswith("ac_"):
            hass.states.async_set("climate.ac","heat" if outcome.startswith("ac_") else "cool",cooler)
            await hass.async_block_till_done()
            assert not z.active_guard.armed
            assert z.attrs["resilience_reason"]=="heat_only_cooling_conflict"
            assert (await z.restart.store.async_load())["auto_blocked"]
            assert not z.emergency.armed
            if outcome=="ac_feedback_lost":
                hass.states.async_set("climate.ac","unavailable",{})
            hass.states.async_set("climate.ac","off",cooler)
            await hass.async_block_till_done()
            assert not z.active_guard.armed and not z.emergency.armed
            if outcome in ("active_after_restore","ac_feedback_lost"):
                assert z.restart.ac_wait is None
            else:
                assert z.restart.status=="waiting_for_ac_settlement", (z.restart.status,z.active_guard.status)
                assert z.restart.ac_wait["off_since"] is not None
                z.restart.ac_wait["off_since"]-=60*max(5,z.options["changeover_minutes"],z.options["compressor_off_minutes"])+1
                if outcome=="ac_long_delay":
                    z.restart.ac_wait["off_since"]+=180  # six minutes is insufficient
                elif outcome=="ac_active_feedback":
                    hass.states.async_set("climate.ac","off",{**cooler,"hvac_action":"cooling"})
                elif outcome=="ac_reboot":
                    z.restart.stopping=True
                    hass.data["thermal_rhythm_master"].started_entries.clear()
                    assert await hass.config_entries.async_reload(e.entry_id)
                    await hass.async_block_till_done()
                    z=e.runtime_data
                    assert z.restart.status=="heat_only_cooling_conflict"
                elif outcome=="ac_auto_off":
                    await hass.services.async_call("switch","turn_off",{"entity_id":switch},blocking=True)
                elif outcome=="ac_reactivated":
                    hass.states.async_set("climate.ac","cool",cooler)
                    hass.states.async_set("climate.ac","off",cooler)
                native={**attrs,"temperature":24} if outcome=="ac_native_change" else attrs
                hass.states.async_set("climate.test","heat",native)
                hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
                z.request()
                await hass.async_block_till_done()
                assert z.active_guard.armed is (outcome=="ac_pause"),(z.restart.status,z.last_arm_failure)
                assert z.emergency.armed is (outcome=="ac_pause")
                if outcome=="ac_pause":
                    assert z.coordinator.heat_only and z.restart.ac_wait is None
                    assert (await z.restart.store.async_load())["authorized"]
        if outcome=="second_restart":
            record=await z.restart.store.async_load()
            assert record["heat_only"] and not record["command_pending"]
            hass.states.async_set("climate.test","heat",attrs)
            hass.states.async_set("climate.ac","unavailable",{})
            z.restart.stopping=True
            hass.data["thermal_rhythm_master"].started_entries.clear()
            assert await hass.config_entries.async_reload(e.entry_id)
            await hass.async_block_till_done()
            assert e.runtime_data.active_guard.armed
            assert e.runtime_data.coordinator.heat_only
    await hass.config_entries.async_unload(e.entry_id)

async def test_reported_state_fixed_backup_is_configurable_without_activity_sensors(hass:HomeAssistant):
    attrs={"hvac_modes":["off","heat"],"temperature":22,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)}
    hass.states.async_set("climate.test","off",attrs)
    hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("climate.ac","off",{**attrs,"hvac_modes":["off","cool"],"assumed_state":True})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"combined",
        "additional_cooling_entities":["climate.ac"],"backup_heat_entity":"climate.backup",
        "backup_heat_approved":True,"parallel_load_verified":True,"emergency_fixed_heater":True,
        "fixed_backup_reported_activity":True,"failover_policy":"automatic","pet_guard":True,
        "room_temperature_entity":"sensor.room","space_heating_off_safe":True,"season_strategy":"heating"})
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"more_options"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"equipment"})
    fields=flow["data_schema"]({})
    fields["control_mode"]="standalone"
    fields["heat_standby_policy"]="scheduled"
    fields["cool_standby_policy"]="protected"
    result=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert result["type"]=="create_entry",result
    await hass.async_block_till_done()
    assert e.options["heat_standby_policy"]=="scheduled"
    assert e.options["cool_standby_policy"]=="protected"
    assert e.options["fixed_backup_reported_activity"]
    assert not e.options.get("heat_activity_entity") and not e.options.get("cool_activity_entity")
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_observe_preserves_recovery_options(hass:HomeAssistant):
    source(hass)
    attrs={"hvac_modes":["off","heat"],"temperature":22,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)}
    hass.states.async_set("climate.backup","off",attrs)
    hass.states.async_set("climate.ac","off",{**attrs,"hvac_modes":["off","cool"],"assumed_state":True})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"combined",
        "additional_cooling_entities":["climate.ac"],"backup_heat_entity":"climate.backup",
        "backup_heat_approved":True,"parallel_load_verified":True,"emergency_fixed_heater":True,
        "fixed_backup_reported_activity":True,"resume_after_restart":True,"allow_heat_only_recovery":True,
        "allow_reported_emergency_recovery":True,"failover_policy":"automatic","pet_guard":True,
        "pet_guard_cross_season":True,"room_temperature_entity":"sensor.room","space_heating_off_safe":True,
        "heat_standby_policy":"protected","season_strategy":"heating"})
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"more_options"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"equipment"})
    fields=flow["data_schema"]({});fields["control_mode"]="observe"
    result=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert result["type"]=="create_entry",result
    await hass.async_block_till_done()
    assert e.options["allow_heat_only_recovery"] and e.options["allow_reported_emergency_recovery"]
    assert e.options["control_mode"]=="observe" and not e.runtime_data.active_guard.armed
    await hass.config_entries.async_unload(e.entry_id)

async def test_emergency_mode_is_selectable_with_shared_heat_pump(hass:HomeAssistant):
    source(hass)
    hass.states.async_set("climate.backup","off",{"hvac_modes":["off","heat","cool"],
        "temperature":20,"min_temp":16,"max_temp":30,"target_temp_step":1,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)})
    hass.states.async_set("sensor.room","21",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"combined",
        "additional_cooling_entities":["climate.backup"],"backup_heat_entity":"climate.backup",
        "parallel_heat_pump":True,"parallel_load_verified":True,"backup_heat_approved":True,
        "emergency_ir_unverified":True,"failover_policy":"automatic","pet_guard":True,
        "room_temperature_entity":"sensor.room","migration_review":["Unmapped boiler controller input"],
        "migration_review_confirmed":False})
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"more_options"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"equipment"})
    fields=flow["data_schema"]({})
    fields["control_mode"]="emergency_only"
    result=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert result["type"]=="create_entry",result
    await hass.async_block_till_done()
    assert e.options["control_mode"]=="emergency_only"
    assert not e.runtime_data.emergency.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_outlet_temperature_diagnostic_never_arms_zone(hass:HomeAssistant):
    source(hass)
    attrs={"device_class":"temperature","unit_of_measurement":"°C"}
    hass.states.async_set("sensor.room","20",attrs)
    hass.states.async_set("sensor.outlet","24",attrs)
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,
        "room_temperature_entity":"sensor.room","backup_outlet_temperature_entity":"sensor.outlet",
        "backup_outlet_delta_c":3})
    await setup_zone(hass,e)
    health=entity(hass,e,"sensor","equipment_health")
    assert hass.states.get(health).attributes["backup_outlet_heat_evidence"]=="warm_air_suggested"
    assert not e.runtime_data.active_guard.armed
    hass.states.async_set("sensor.outlet","unavailable",attrs)
    await hass.async_block_till_done()
    assert hass.states.get(health).attributes["backup_outlet_heat_evidence"]=="unavailable"
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_room_temperature_fallback_and_recovery_in_observe(hass:HomeAssistant):
    source(hass)
    attrs={"device_class":"temperature","unit_of_measurement":"°C"}
    hass.states.async_set("sensor.room","22",attrs)
    hass.states.async_set("sensor.fallback","21",attrs)
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"pet_guard":True,
        "room_temperature_entity":"sensor.room","room_temperature_fallback_entity":"sensor.fallback"})
    await setup_zone(hass,e)
    rec=entity(hass,e,"sensor","recommended_temperature")
    assert hass.states.get(rec).attributes["independent_temperature_source"]=="sensor.room"
    hass.states.async_set("sensor.room","unavailable",attrs)
    await hass.async_block_till_done()
    result=hass.states.get(rec)
    assert result.attributes["independent_temperature_source"]=="sensor.fallback"
    assert result.attributes["using_fallback_temperature"]
    assert result.attributes["independent_temperature_c"]==21
    assert not result.attributes["armed"]
    hass.states.async_set("sensor.fallback","unavailable",attrs)
    await hass.async_block_till_done()
    assert hass.states.get(rec).attributes["monitor_status"]=="sensor_unavailable"
    assert not hass.states.get(rec).attributes["monitor_allows_control"]
    hass.states.async_set("sensor.room","22",attrs)
    await hass.async_block_till_done()
    assert hass.states.get(rec).attributes["independent_temperature_source"]=="sensor.room"
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_fallback_setup_rejects_primary_and_preserves_other_options(hass:HomeAssistant):
    source(hass)
    attrs={"device_class":"temperature","unit_of_measurement":"°C"}
    hass.states.async_set("sensor.room","22",attrs)
    hass.states.async_set("sensor.fallback","21",attrs)
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"room_temperature_entity":"sensor.room","fan_comfort_c":26})
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"quick_setup"})
    fields=flow["data_schema"]({})
    fields["room_temperature_entity"]="sensor.room"
    fields["room_temperature_fallback_entity"]="sensor.room"
    invalid=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert invalid["type"]=="form" and invalid["errors"]["room_temperature_fallback_entity"]=="invalid_fallback_monitor"
    fields["room_temperature_fallback_entity"]="sensor.fallback"
    done=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert done["type"]=="create_entry",done
    await hass.async_block_till_done()
    assert e.options["room_temperature_fallback_entity"]=="sensor.fallback"
    assert e.options["fan_comfort_c"]==26 and not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_outlet_diagnostic_setup_requires_separate_temperature_sensor(hass:HomeAssistant):
    source(hass)
    attrs={"device_class":"temperature","unit_of_measurement":"°C"}
    hass.states.async_set("sensor.room","20",attrs)
    hass.states.async_set("sensor.outlet","24",attrs)
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"room_temperature_entity":"sensor.room"})
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"more_options"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"resilience"})
    fields=flow["data_schema"]({})
    fields["backup_outlet_temperature_entity"]="sensor.room"
    invalid=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert invalid["type"]=="form" and invalid["errors"]["backup_outlet_temperature_entity"]=="invalid_outlet_sensor"
    fields["backup_outlet_temperature_entity"]="sensor.outlet"
    done=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert done["type"]=="create_entry",done
    await hass.async_block_till_done()
    assert e.options["backup_outlet_temperature_entity"]=="sensor.outlet"
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_diagnostics_omits_household_identifiers_and_values(hass:HomeAssistant):
    import json
    from custom_components.thermal_rhythm.diagnostics import async_get_config_entry_diagnostics
    source(hass,"climate.private_boiler")
    e=entry(hass,"climate.private_boiler")
    hass.config_entries.async_update_entry(e,title="Private room",options={**e.options,
        "room_temperature_entity":"sensor.private_location","room_temperature_fallback_entity":"sensor.private_backup","reference_temperature_c":22.7})
    await setup_zone(hass,e)
    e.runtime_data.attrs.update(resilience_severity="emergency",control_status="private_identifier",
        requested_hvac_mode="heat",restart_resume_status="waiting_for_fresh_evidence")
    result=await async_get_config_entry_diagnostics(hass,e)
    encoded=json.dumps(result)
    assert "private_boiler" not in encoded and "private_location" not in encoded and "private_backup" not in encoded
    assert "Private room" not in encoded and "22.7" not in encoded
    assert result["configuration"]["control_mode"]=="observe"
    assert result["configuration"]["backup_room_sensor_configured"]
    assert result["status"]["zone_loaded"] and not result["status"]["armed"]
    assert result["status"]["equipment_health"]=="emergency"
    assert result["status"]["requested_hvac_mode"]=="heat"
    assert result["status"]["restart_resume_status"]=="waiting_for_fresh_evidence"
    assert result["status"]["control_status"]=="unknown" and "private_identifier" not in encoded
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_removing_zone_cleans_only_its_private_state(hass:HomeAssistant):
    from homeassistant.helpers.storage import Store
    source(hass)
    source(hass,"climate.second")
    removed=entry(hass)
    retained=entry(hass,"climate.second")
    await setup_zone(hass,removed)
    for kind in ("manual","maintenance","incidents"):
        await Store(hass,1,f"thermal_rhythm.{kind}.{removed.entry_id}").async_save({"test":kind})
        await Store(hass,1,f"thermal_rhythm.{kind}.{retained.entry_id}").async_save({"test":kind})
    await hass.config_entries.async_remove(removed.entry_id)
    await hass.async_block_till_done()
    for kind in ("manual","maintenance","incidents"):
        assert await Store(hass,1,f"thermal_rhythm.{kind}.{removed.entry_id}").async_load() is None
        assert await Store(hass,1,f"thermal_rhythm.{kind}.{retained.entry_id}").async_load()=={"test":kind}
    assert retained.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(retained.entry_id)

async def test_master_native_switch_pause_and_reload(hass:HomeAssistant):
    source(hass)
    e=entry(hass,mode="standalone")
    await setup_zone(hass,e)
    master=hass.data["thermal_rhythm_master"]
    switch=master.entity.entity_id
    control=entity(hass,e,"switch","heating_control")
    assert hass.states.get(switch).state=="on"
    assert hass.states.get(control).state=="off"
    await hass.services.async_call("switch","turn_off",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(switch).state=="off"
    assert not e.runtime_data.arm()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert not e.runtime_data.master_enabled
    assert not e.runtime_data.active_guard.armed
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_proximity_and_person_delays_do_not_compound(hass:HomeAssistant):
    source(hass)
    hass.states.async_set("person.test","not_home")
    hass.states.async_set("binary_sensor.room","off")
    hass.states.async_set("sensor.distance","300",{"unit_of_measurement":"m"})
    hass.states.async_set("sensor.direction","towards")
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"presence_entities":["person.test"],
        "presence_on_seconds":900,"room_presence_entities":["binary_sensor.room"],
        "proximity_distance_entity":"sensor.distance","proximity_direction_entity":"sensor.direction",
        "proximity_distance_km":0.5,"proximity_seconds":600})
    await setup_zone(hass,e)
    from custom_components.thermal_rhythm.advanced import DelayedState
    inputs=e.runtime_data.inputs
    inputs.presence=DelayedState();inputs.proximity=DelayedState();inputs.towards=DelayedState()
    assert inputs.evaluate(0,())[0] is None
    assert inputs.evaluate(600,())[0] is True
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

@pytest.mark.parametrize("iteration", range(12))
async def test_two_person_proximity_remains_independent_in_home_assistant(hass:HomeAssistant,iteration,monkeypatch):
    from custom_components.thermal_rhythm.advanced import DelayedState
    source(hass)
    for entity,state,attrs in (("person.first","home",{}),("binary_sensor.room","off",{}),
        ("sensor.first_distance","0",{"unit_of_measurement":"m"}),("sensor.first_direction","arrived",{}),
        ("sensor.second_distance","300",{"unit_of_measurement":"m"}),("sensor.second_direction","towards",{})):
        hass.states.async_set(entity,state,attrs)
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"presence_entities":["person.first"],
        "room_presence_entities":["binary_sensor.room"],"proximity_distance_entity":"sensor.first_distance",
        "proximity_direction_entity":"sensor.first_direction","proximity_second_distance_entity":"sensor.second_distance",
        "proximity_second_direction_entity":"sensor.second_direction","proximity_distance_km":0.5,
        "proximity_seconds":600,"proximity_off_seconds":600})
    await setup_zone(hass,e)
    inputs=e.runtime_data.inputs
    inputs.presence=DelayedState();inputs.room=DelayedState();inputs.proximity=DelayedState();inputs.towards=DelayedState()
    # HA may eagerly run the state-change listener while this test drives
    # the policy with synthetic timestamps. Both paths must share that clock.
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.controller.monotonic",lambda:clock[0])
    assert inputs.evaluate(0,())[0] is False
    assert inputs.evaluate(599,())[0] is False
    assert inputs.evaluate(600,())[0] is True
    clock[0]=601
    hass.states.async_set("sensor.second_direction","away_from")
    await hass.async_block_till_done()
    assert inputs.evaluate(601,())[0] is True
    clock[0]=1201
    result=inputs.evaluate(1201,())[0]
    assert result is False, (inputs.towards, inputs.room, inputs.proximity, inputs.presence,
                             inputs.o["proximity_off_seconds"],
                             hass.states.get("sensor.first_direction"),
                             hass.states.get("sensor.second_direction"))
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_combined_away_and_frost_preserve_cooling_and_protection(hass:HomeAssistant):
    from time import monotonic
    source(hass)
    source(hass,"climate.test_ac")
    hass.states.async_set("person.test","not_home")
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"combined",
        "additional_cooling_entities":["climate.test_ac"],"presence_entities":["person.test"],
        "away_offset_c":7,"away_schedule_offset":True,"frost_after_hours":1,
        "frost_temperature_c":7,"pet_guard":True,"protected_min_c":19.5,"protected_max_c":27})
    await setup_zone(hass,e)
    zone=e.runtime_data
    away=zone._policy()
    assert away.reason=="away" and away.target_c==15
    assert zone.coordinator._cool_target(away)==zone.options["cool_eco_c"]
    assert zone.coordinator._target("climate.test",away.target_c,19.5,27).target==19.5
    zone.inputs.absent_since=monotonic()-3601
    frost=zone._policy()
    assert frost.reason=="frost_after_absence" and frost.target_c==7
    assert zone.coordinator._cool_target(frost)==zone.options["cool_eco_c"]
    assert zone.coordinator._target("climate.test",frost.target_c,19.5,27).target==19.5
    assert not zone.active_guard.armed
    assert hass.states.get("climate.test").attributes["temperature"]==22
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_real_native_dashboard_api(hass:HomeAssistant,hass_ws_client):
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    client=await hass_ws_client(hass)
    await client.send_json_auto_id({"type":"thermal_rhythm/dashboard_spec"})
    result=await client.receive_json()
    assert result["success"],result
    config=result["result"]
    assert config["title"]=="Climate Control"
    assert config["views"][0]["path"]=="overview"
    path="thermal-rhythm-climate"
    await client.send_json_auto_id({"type":"lovelace/dashboards/create","url_path":path,"title":"Climate Control","require_admin":False})
    result=await client.receive_json()
    assert result["success"],result
    await client.send_json_auto_id({"type":"lovelace/config/save","url_path":path,"config":config})
    result=await client.receive_json()
    assert result["success"],result
    await client.send_json_auto_id({"type":"lovelace/config","url_path":path})
    result=await client.receive_json()
    assert result["success"],result
    assert result["result"]==config
    await client.send_json_auto_id({"type":"thermal_rhythm/finish_dashboard"})
    result=await client.receive_json()
    assert not result["success"] and result["error"]["code"]=="dashboard_not_ready"
    await client.send_json_auto_id({"type":"lovelace/resources/create","res_type":"module","url":"/thermal_rhythm/frontend-v132.js"})
    result=await client.receive_json()
    assert result["success"],result
    await client.send_json_auto_id({"type":"thermal_rhythm/finish_dashboard"})
    result=await client.receive_json()
    assert result["success"] and result["result"]["sidebar_hidden"],result
    from homeassistant.components.frontend import DATA_PANELS
    assert hass.data[DATA_PANELS][DOMAIN].sidebar_title is None
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_household_flow_validates_and_saves_two_proximity_pairs(hass:HomeAssistant):
    source(hass)
    for sensor,state,attrs in (("sensor.distance_one","300",{"unit_of_measurement":"m"}),
        ("sensor.direction_one","towards",{}),("sensor.distance_two","400",{"unit_of_measurement":"m"}),
        ("sensor.direction_two","away_from",{})):
        hass.states.async_set(sensor,state,attrs)
    e=entry(hass)
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"more_options"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"household"})
    fields=flow["data_schema"]({})
    fields.update({"proximity_distance_entity":"sensor.distance_one","proximity_direction_entity":"sensor.direction_one",
                   "proximity_second_distance_entity":"sensor.distance_two","proximity_seconds":600,"proximity_off_seconds":600})
    invalid=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert invalid["type"]=="form" and invalid["errors"]["proximity_second_distance_entity"]=="proximity_pair_required"
    assert not e.options.get("proximity_distance_entity")
    fields["proximity_second_direction_entity"]="sensor.direction_one"
    duplicate=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert duplicate["type"]=="form" and duplicate["errors"]["proximity_second_distance_entity"]=="proximity_duplicate"
    fields["proximity_second_direction_entity"]="sensor.direction_two"
    done=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert done["type"]=="create_entry",done
    await hass.async_block_till_done()
    assert e.options["proximity_second_distance_entity"]=="sensor.distance_two"
    assert e.options["proximity_off_seconds"]==600 and e.options["control_mode"]=="observe"
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_quick_setup_preserves_advanced_settings_and_observe_mode(hass:HomeAssistant):
    source(hass)
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"fan_comfort_c":26})
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    assert "quick_setup" in flow["menu_options"]
    assert set(flow["menu_options"])=={"quick_setup","primary_device","import_ahc","rollback_import","more_options"}
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"quick_setup"})
    assert flow["step_id"]=="quick_setup"
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{
        "equipment_mode":"heating","additional_cooling_entities":[],
        "reference_temperature_c":23,"cool_comfort_c":25,"presence_entities":[],
        "pet_guard":False,"protected_min_c":19.5,"protected_max_c":27})
    assert flow["type"]=="create_entry",flow
    await hass.async_block_till_done()
    assert e.options["fan_comfort_c"]==26
    assert e.options["control_mode"]=="observe"
    assert e.options["reference_temperature_c"]==23
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_quick_setup_wake_alarm_stays_observe_and_preserves_other_options(hass:HomeAssistant):
    source(hass)
    hass.states.async_set("input_datetime.next_wake","2026-12-03 07:35:00")
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"fan_comfort_c":26})
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"quick_setup"})
    assert {key.schema for key in flow["data_schema"].schema}>={"wake_entity","wake_time","rhythm_enabled"}
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{
        "equipment_mode":"heating","additional_cooling_entities":[],"reference_temperature_c":22,
        "cool_comfort_c":25,"presence_entities":[],"pet_guard":False,
        "protected_min_c":19.5,"protected_max_c":27,"rhythm_enabled":True,"wake_time":"07:35:00",
        "wake_entity":"input_datetime.next_wake"})
    assert flow["type"]=="create_entry",flow
    await hass.async_block_till_done()
    assert e.options["wake_entity"]=="input_datetime.next_wake" and e.options["rhythm_enabled"]
    assert e.options["wake_time"]=="07:35:00"
    assert e.options["fan_comfort_c"]==26 and e.options["control_mode"]=="observe"
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_quick_setup_combines_separate_heating_and_cooling(hass:HomeAssistant):
    source(hass)
    source(hass,"climate.cooling")
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    hass.states.async_set("sensor.outdoor","5",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass)
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"quick_setup"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{
        "equipment_mode":"combined","additional_cooling_entities":["climate.cooling"],
        "room_temperature_entity":"sensor.room","outdoor_temperature_entity":"sensor.outdoor",
        "reference_temperature_c":22,"cool_comfort_c":25,"presence_entities":[],
        "pet_guard":True,"protected_min_c":19.5,"protected_max_c":27})
    assert flow["type"]=="create_entry",flow
    await hass.async_block_till_done()
    assert e.options["additional_cooling_entities"]==["climate.cooling"]
    assert e.options["control_mode"]=="observe"
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_change_primary_device_preserves_zone_and_disarms(hass:HomeAssistant):
    from unittest.mock import AsyncMock,patch
    source(hass)
    source(hass,"climate.second")
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"primary_step_c":0.5,
        "dependency_review_confirmed":True,"manual_override_verified":True})
    await setup_zone(hass,e)
    original=entity(hass,e,"sensor","recommended_temperature")
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"primary_device"})
    assert flow["step_id"]=="primary_device"
    with patch("custom_components.thermal_rhythm.dashboard_update.async_refresh_dashboard",new_callable=AsyncMock) as refresh:
        flow=await hass.config_entries.options.async_configure(flow["flow_id"],{
            "climate_entity":"climate.second","confirm":True})
        assert flow["type"]=="abort" and flow["reason"]=="primary_updated"
        await hass.async_block_till_done()
        refresh.assert_awaited_once_with(hass)
    assert e.data["climate_entity"]=="climate.second"
    assert e.unique_id=="climate.second"
    assert e.options["primary_step_c"] is None
    assert not e.options["dependency_review_confirmed"] and not e.options["manual_override_verified"]
    assert entity(hass,e,"sensor","recommended_temperature")==original
    assert e.runtime_data.source=="climate.second" and not e.runtime_data.active_guard.armed
    assert e.runtime_data.options["control_mode"]=="observe"
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_change_primary_rejects_another_zone_device(hass:HomeAssistant):
    source(hass)
    source(hass,"climate.second")
    a=entry(hass)
    b=entry(hass,"climate.second")
    await setup_zone(hass,a)
    flow=await hass.config_entries.options.async_init(a.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"primary_device"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{
        "climate_entity":"climate.second","confirm":True})
    assert flow["type"]=="form" and flow["errors"]["climate_entity"]=="primary_in_use"
    assert a.data["climate_entity"]=="climate.test" and b.data["climate_entity"]=="climate.second"
    assert await hass.config_entries.async_unload(a.entry_id)
    assert await hass.config_entries.async_unload(b.entry_id)

async def test_change_primary_requires_monitoring_and_rejects_stale_form(hass:HomeAssistant):
    source(hass)
    source(hass,"climate.second")
    e=entry(hass,mode="standalone")
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"primary_device"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{
        "climate_entity":"climate.second","confirm":True})
    assert flow["errors"]["base"]=="primary_monitoring_required"
    hass.config_entries.async_update_entry(e,options={**e.options,"reference_temperature_c":21})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{
        "climate_entity":"climate.second","confirm":True})
    assert flow["errors"]["base"]=="primary_changed"
    assert e.data["climate_entity"]=="climate.test"
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_two_independent_observers(hass:HomeAssistant):
    source(hass)
    source(hass,"climate.second")
    a=entry(hass)
    b=entry(hass,"climate.second")
    # First integration setup loads all pre-existing config entries.
    await setup_zone(hass,a)
    assert a.state is ConfigEntryState.LOADED
    assert b.state is ConfigEntryState.LOADED
    master=hass.data["thermal_rhythm_master"]
    assert len(master.zones)==2
    assert a.runtime_data.source=="climate.test"
    assert b.runtime_data.source=="climate.second"
    assert a.runtime_data is not b.runtime_data
    assert a.runtime_data in master.zones and b.runtime_data in master.zones
    target_a=entity(hass,a,"sensor","recommended_temperature")
    target_b=entity(hass,b,"sensor","recommended_temperature")
    assert target_a and target_b and target_a!=target_b
    assert float(hass.states.get(target_a).state)==22
    assert float(hass.states.get(target_b).state)==22
    await master.set_enabled(False)
    await hass.async_block_till_done()
    assert not a.runtime_data.arm()
    assert not b.runtime_data.arm()
    assert await hass.config_entries.async_unload(a.entry_id)
    assert len(master.zones)==1
    assert b.state is ConfigEntryState.LOADED
    assert b.runtime_data in master.zones
    assert await hass.config_entries.async_unload(b.entry_id)
    assert not master.zones

async def test_read_only_user_cannot_create_or_edit_configuration(hass:HomeAssistant,hass_ws_client,hass_read_only_access_token):
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    client=await hass_ws_client(hass,access_token=hass_read_only_access_token)
    for msg in ({"type":"thermal_rhythm/finish_dashboard"},
                {"type":"thermal_rhythm/dashboard_spec"},
                {"type":"thermal_rhythm/zones"},
                {"type":"thermal_rhythm/curve","entry_id":e.entry_id},
                {"type":"thermal_rhythm/save_curve","entry_id":e.entry_id,"original":{},"patch":{}},
                {"type":"thermal_rhythm/test_notifications","entry_id":e.entry_id},
                {"type":"thermal_rhythm/resume_adaptive","entry_id":e.entry_id},
                {"type":"lovelace/dashboards/create","url_path":"unauthorized-climate","title":"Unauthorized"}):
        await client.send_json_auto_id(msg)
        result=await client.receive_json()
        assert not result["success"],result
        assert result["error"]["code"]=="unauthorized",result
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_curve_editor_rejects_invalid_writes_and_stale_edits(hass:HomeAssistant,hass_ws_client):
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    client=await hass_ws_client(hass)
    async def request(message):
        await client.send_json_auto_id(message)
        return await client.receive_json()
    result=await request({"type":"thermal_rhythm/curve","entry_id":e.entry_id})
    assert result["success"],result
    original=result["result"]["settings"]
    before=dict(e.options)
    for patch in ({"control_mode":"standalone"},{"reference_temperature_c":100},
                  {"weekly_adjustments":[{"time":"00:00","action":"switch.turn_on"}]}):
        result=await request({"type":"thermal_rhythm/save_curve","entry_id":e.entry_id,"original":original,"patch":patch})
        assert not result["success"],result
        assert result["error"]["code"]=="invalid_curve"
        assert dict(e.options)==before
    result=await request({"type":"thermal_rhythm/save_curve","entry_id":e.entry_id,"original":{**original,"reference_temperature_c":21},"patch":{"reference_temperature_c":23}})
    assert not result["success"]
    assert result["error"]["code"]=="stale"
    assert dict(e.options)==before
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_dated_alarm_preview_does_not_change_equipment(hass:HomeAssistant,hass_ws_client):
    from homeassistant.util import dt as dt_util
    source(hass)
    day=dt_util.now().date()
    hass.states.async_set("input_datetime.test_alarm",f"{day.isoformat()} 08:07:00")
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"wake_entity":"input_datetime.test_alarm","rhythm_enabled":True})
    await setup_zone(hass,e)
    client=await hass_ws_client(hass)
    await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id,"weekday":day.weekday()})
    response=await client.receive_json()
    assert response["success"],response
    result=response["result"]
    assert result["preview_date"]==day.isoformat()
    assert "08:07" in result["alarm_description"]
    assert any(point["minute"]==487 and point["heat"]==22 for point in result["alarm_points"])
    from datetime import timedelta
    old=day-timedelta(days=5)
    hass.states.async_set("input_datetime.test_alarm",f"{old.isoformat()} 08:07:00")
    await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id,"date":day.isoformat()})
    stale=await client.receive_json()
    assert stale["success"] and "No change to the usual schedule" in stale["result"]["alarm_description"]
    assert not e.runtime_data.active_guard.armed
    assert hass.states.get("climate.test").attributes["temperature"]==22
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_tomorrow_alarm_preview_moves_nearby_point(hass:HomeAssistant,hass_ws_client):
    from datetime import timedelta
    from homeassistant.util import dt as dt_util
    source(hass)
    day=dt_util.now().date()
    hass.states.async_set("input_datetime.test_alarm",f"{(day+timedelta(days=1)).isoformat()} 08:35:00")
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"wake_entity":"input_datetime.test_alarm",
        "rhythm_enabled":True,"wake_time":"07:35:00","bed_time":"23:00:00","rise_minutes":90,
        "fall_minutes":120,"reference_temperature_c":23,"sleep_temperature_c":21,
        "curve_points":[{"time":"08:30:00","heat":22,"cool":24,"transition_minutes":30}],"continuous_curve":False})
    await setup_zone(hass,e)
    client=await hass_ws_client(hass)
    await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id,"date":(day+timedelta(days=1)).isoformat()})
    response=await client.receive_json()
    assert response["success"],response
    result=response["result"]
    assert "08:30 → 09:30" in result["alarm_description"]
    assert next(p for p in result["alarm_points"] if p["minute"]==515)["heat"]==23
    assert next(p for p in result["alarm_points"] if p["minute"]==570)["heat"]==22
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_curve_preview_handles_dst_in_home_assistant(hass:HomeAssistant,hass_ws_client):
    from datetime import datetime
    from unittest.mock import patch
    from zoneinfo import ZoneInfo
    source(hass)
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"rhythm_enabled":True,"wake_time":"03:00","rise_minutes":120})
    await setup_zone(hass,e)
    client=await hass_ws_client(hass)
    local=datetime(2026,3,29,1,0,tzinfo=ZoneInfo("Europe/Budapest"))
    with patch("custom_components.thermal_rhythm.panel.dt_util.now",return_value=local):
        await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id,"date":"2026-03-29"})
        result=await client.receive_json()
    assert result["success"],result
    preview=result["result"]
    points={point["minute"]:point for point in preview["points"]}
    assert points[135]["skipped"] and points[135]["heat"] is None
    assert points[180]["heat"]==22
    assert "skipped" in preview["timeline_note"]
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_curve_editor_specific_date_and_invalid_dates(hass:HomeAssistant,hass_ws_client):
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    client=await hass_ws_client(hass)
    await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id,"date":"2027-01-15"})
    result=await client.receive_json()
    assert result["success"] and result["result"]["preview_date"]=="2027-01-15"
    await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id,"date":"2027-01-15","weekday":4})
    conflict=await client.receive_json()
    assert not conflict["success"]
    await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id,"date":"9999-12-31"})
    invalid=await client.receive_json()
    assert not invalid["success"]
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_additional_curve_point_survives_zone_reload_in_monitoring(hass:HomeAssistant,hass_ws_client):
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    client=await hass_ws_client(hass)
    await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id})
    initial=await client.receive_json()
    assert initial["success"]
    points=[{"time":"12:00","heat":21,"cool":25,"transition_minutes":30}]
    await client.send_json_auto_id({"type":"thermal_rhythm/save_curve","entry_id":e.entry_id,
        "original":initial["result"]["settings"],"patch":{"rhythm_enabled":True,"curve_points":points}})
    saved=await client.receive_json()
    assert saved["success"],saved
    await hass.async_block_till_done()
    assert e.options["curve_points"][0]["time"]=="12:00:00"
    assert e.runtime_data.options["curve_points"][0]["heat"]==21
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_seasonal_schedules_can_overlap_in_monitoring_without_arming(hass:HomeAssistant,hass_ws_client):
    source(hass)
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"combined",
        "additional_cooling_entities":["climate.ac"],"hvac_deadband_c":2})
    await setup_zone(hass,e)
    client=await hass_ws_client(hass)
    await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id})
    initial=await client.receive_json()
    assert initial["success"]
    patch={"rhythm_enabled":True,"reference_temperature_c":23,"cool_comfort_c":20,
           "sleep_temperature_c":21,"cool_sleep_c":20}
    await client.send_json_auto_id({"type":"thermal_rhythm/save_curve","entry_id":e.entry_id,
        "original":initial["result"]["settings"],"patch":patch})
    saved=await client.receive_json()
    assert saved["success"],saved
    assert saved["result"]["warnings"]
    await hass.async_block_till_done()
    assert e.options["reference_temperature_c"]==23 and e.options["cool_comfort_c"]==20
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data.options["reference_temperature_c"]==23
    assert e.runtime_data.options["cool_comfort_c"]==20
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_seasonal_monitoring_curve_allows_clearing_comfort_helper(hass:HomeAssistant):
    source(hass)
    hass.states.async_set("climate.ac","off",{"hvac_modes":["off","cool"],"temperature":24,"min_temp":16,"max_temp":30,"target_temp_step":1,"supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    hass.states.async_set("sensor.outdoor","2",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass)
    points=[{"time":"08:30:00","heat":22,"cool":24,"transition_minutes":30}]
    # Older entries can retain the original selector in entry.data.
    hass.config_entries.async_update_entry(e,data={**e.data,"comfort_temperature_entity":"input_number.legacy_comfort"})
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"combined",
        "additional_cooling_entities":["climate.ac"],"room_temperature_entity":"sensor.room",
        "outdoor_temperature_entity":"sensor.outdoor","reference_temperature_c":23,"sleep_temperature_c":21,
        "cool_comfort_c":24,"rhythm_enabled":True,"wake_time":"07:35:00","curve_points":points,
        "comfort_temperature_entity":"input_number.comfort","eco_temperature_c":17})
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"more_options"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"advanced"})
    fields=flow["data_schema"]({})
    assert "comfort_temperature_entity" not in fields
    result=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert result["type"]=="create_entry",result
    await hass.async_block_till_done()
    assert not e.options.get("comfort_temperature_entity")
    assert e.options["comfort_temperature_entity"] is None
    assert e.options["curve_points"]==points and e.options["reference_temperature_c"]==23
    assert e.options["control_mode"]=="observe" and not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data.options["comfort_temperature_entity"] is None
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_curve_and_other_settings_survive_options_update_and_reload(hass:HomeAssistant):
    source(hass)
    e=entry(hass)
    points=[{"time":"12:00:00","heat":21.0,"cool":25.0,"transition_minutes":30}]
    hass.config_entries.async_update_entry(e,options={**e.options,"rhythm_enabled":True,
        "curve_points":points,"continuous_curve":True,"fan_comfort_c":26,"eco_temperature_c":19})
    original_options=dict(e.options)
    original_data=dict(e.data)
    await setup_zone(hass,e)
    original_id=entity(hass,e,"sensor","recommended_temperature")
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"quick_setup"})
    fields=flow["data_schema"]({})
    result=await hass.config_entries.options.async_configure(flow["flow_id"],fields)
    assert result["type"]=="create_entry",result
    await hass.async_block_till_done()
    assert e.options["curve_points"]==points and e.options["continuous_curve"] is True
    assert e.options["fan_comfort_c"]==26 and e.options["eco_temperature_c"]==19
    assert all(e.options.get(key)==value for key,value in original_options.items())
    assert dict(e.data)==original_data
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data.options["curve_points"]==points
    assert e.runtime_data.options["continuous_curve"] is True
    assert entity(hass,e,"sensor","recommended_temperature")==original_id
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_curve_editor_writes_standalone_settings_without_reloading(hass:HomeAssistant,hass_ws_client):
    source(hass)
    e=entry(hass,mode="standalone")
    await setup_zone(hass,e)
    client=await hass_ws_client(hass)
    before=dict(e.options)
    z=e.runtime_data
    await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id})
    original=(await client.receive_json())["result"]["settings"]
    await client.send_json_auto_id({"type":"thermal_rhythm/save_curve","entry_id":e.entry_id,"original":original,"patch":{"reference_temperature_c":23}})
    result=await client.receive_json()
    assert result["success"],result
    await hass.async_block_till_done()
    assert e.runtime_data is z and z.configuration_current
    assert dict(e.options)=={**before,"reference_temperature_c":23}
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_real_ahc_import_and_rollback_preserve_options_and_ids(hass:HomeAssistant):
    source(hass)
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"sleep_temperature_c":20,
        "eco_temperature_c":19,"manual_override_minutes":90})
    await setup_zone(hass,e)
    original=dict(e.options)
    target=entity(hass,e,"sensor","recommended_temperature")
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"import_ahc"})
    assert flow["step_id"]=="import_ahc"
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{
        "ahc_json":'{"input_trvs":["climate.test"],"input_temperature_comfort_static":23,"input_temperature_eco_static":19}'})
    assert flow["step_id"]=="review_import"
    assert dict(e.options)==original
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"confirm":True})
    assert flow["type"]=="create_entry",flow
    await hass.async_block_till_done()
    assert e.options["control_mode"]=="observe"
    assert e.options["reference_temperature_c"]==23
    assert e.options["manual_override_minutes"]==90
    assert not e.runtime_data.active_guard.armed
    assert entity(hass,e,"sensor","recommended_temperature")==target
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"rollback_import"})
    assert flow["step_id"]=="rollback_import"
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"confirm":True})
    assert flow["type"]=="create_entry",flow
    await hass.async_block_till_done()
    assert dict(e.options)=={**original,"control_mode":"observe"}
    assert not e.runtime_data.active_guard.armed
    assert entity(hass,e,"sensor","recommended_temperature")==target
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_real_import_rejects_stale_review(hass:HomeAssistant):
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"import_ahc"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{
        "ahc_json":'{"input_temperature_comfort_static":23}'})
    assert flow["step_id"]=="review_import"
    newer={**e.options,"reference_temperature_c":24}
    hass.config_entries.async_update_entry(e,options=newer)
    await hass.async_block_till_done()
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"confirm":True})
    assert flow["type"]=="abort" and flow["reason"]=="import_changed",flow
    assert dict(e.options)==newer
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_read_only_user_cannot_change_master_switch(hass:HomeAssistant,hass_ws_client,hass_read_only_access_token):
    source(hass)
    e=entry(hass,mode="standalone")
    await setup_zone(hass,e)
    master=hass.data["thermal_rhythm_master"]
    client=await hass_ws_client(hass,access_token=hass_read_only_access_token)
    for switch in (master.entity.entity_id,entity(hass,e,"switch","heating_control")):
        await client.send_json_auto_id({"type":"call_service","domain":"switch","service":"turn_off",
            "service_data":{"entity_id":switch}})
        result=await client.receive_json()
        assert not result["success"],result
    assert master.enabled
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_dashboard_user_changes_survive_reload(hass:HomeAssistant,hass_ws_client):
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    client=await hass_ws_client(hass)
    async def request(message):
        await client.send_json_auto_id(message)
        result=await client.receive_json()
        assert result["success"],result
        return result["result"]
    config=await request({"type":"thermal_rhythm/dashboard_spec"})
    path="thermal-rhythm-climate"
    await request({"type":"lovelace/dashboards/create","url_path":path,"title":"Climate Control","require_admin":False})
    config["views"][0]["sections"][0]["cards"].append({"type":"markdown","content":"Household customisation"})
    await request({"type":"lovelace/config/save","url_path":path,"config":config})
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    await request({"type":"thermal_rhythm/dashboard_spec"})
    assert await request({"type":"lovelace/config","url_path":path})==config
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_saved_master_pause_can_be_read_from_storage(hass:HomeAssistant):
    from custom_components.thermal_rhythm.master import Master
    source(hass)
    e=entry(hass,mode="standalone")
    await setup_zone(hass,e)
    master=hass.data["thermal_rhythm_master"]
    await master.set_enabled(False)
    await hass.async_block_till_done()
    loaded=Master(hass)
    await loaded.load()
    assert loaded.storage_ok
    assert not loaded.enabled
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_guarded_number_entity_registered_but_unavailable_disarmed(hass:HomeAssistant):
    source(hass)
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"cooling",
        "manual_override_enabled":True,"manual_override_verified":True})
    await setup_zone(hass,e)
    number=entity(hass,e,"number","temporary_target_cool")
    assert number
    assert hass.states.get(number).state=="unavailable"
    assert not await e.runtime_data.manual.request_target("cool",24)
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_guarded_native_number_service_and_read_only_permissions(hass:HomeAssistant,hass_ws_client,hass_read_only_access_token):
    from pytest_homeassistant.common import async_mock_service
    from custom_components.thermal_rhythm.dashboard import dashboard_spec
    hass.states.async_set("climate.test","off",{"temperature":25,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,"hvac_modes":["off","cool"],
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    hass.states.async_set("binary_sensor.cool_active","off")
    commands=async_mock_service(hass,"climate","set_temperature")
    mode_commands=async_mock_service(hass,"climate","set_hvac_mode")
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"cooling",
        "season_strategy":"cooling","room_temperature_entity":"sensor.room",
        "cool_activity_entity":"binary_sensor.cool_active","manual_override_enabled":True,
        "manual_override_verified":True})
    await setup_zone(hass,e)
    assert e.runtime_data.arm()
    await hass.async_block_till_done()
    number=entity(hass,e,"number","temporary_target_cool")
    assert float(hass.states.get(number).state)==25
    cards = [card for section in dashboard_spec(hass)["views"][0]["sections"] for card in section["cards"]]
    assert any(card.get("heat_control")==number or card.get("cool_control")==number for card in cards if card.get("type")=="custom:thermal-rhythm-household-card")
    assert not any(row.get("entity")==number for card in cards for row in card.get("entities",[]) if isinstance(row,dict))
    client=await hass_ws_client(hass,access_token=hass_read_only_access_token)
    await client.send_json_auto_id({"type":"call_service","domain":"number","service":"set_value",
        "service_data":{"entity_id":number,"value":26}})
    result=await client.receive_json()
    assert not result["success"],result
    assert e.runtime_data.manual.hold.role is None
    await hass.services.async_call("number","set_value",{"entity_id":number,"value":26},blocking=True)
    await hass.async_block_till_done()
    assert e.runtime_data.manual.hold.role=="cool"
    assert float(hass.states.get(number).state)==26
    assert not commands and not mode_commands
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_real_rollback_rejects_stale_confirmation(hass:HomeAssistant):
    source(hass)
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"_import_rollback":{"reference_temperature_c":21}})
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"rollback_import"})
    assert flow["step_id"]=="rollback_import"
    newer={**e.options,"reference_temperature_c":24}
    hass.config_entries.async_update_entry(e,options=newer)
    await hass.async_block_till_done()
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"confirm":True})
    assert flow["type"]=="abort" and flow["reason"]=="import_changed",flow
    assert dict(e.options)==newer
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_user_selected_primary_step_works_in_combined_observe_mode(hass:HomeAssistant):
    hass.states.async_set("climate.test","heat",{"temperature":22,"current_temperature":21,"min_temp":5,"max_temp":30,"supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)})
    hass.states.async_set("climate.cooling","off",{"temperature":25,"current_temperature":22,"min_temp":16,"max_temp":30,"target_temp_step":1,"supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    hass.states.async_set("sensor.outdoor","5",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass)
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"quick_setup"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"equipment_mode":"combined","additional_cooling_entities":["climate.cooling"],"primary_step_c":0.5,"room_temperature_entity":"sensor.room","outdoor_temperature_entity":"sensor.outdoor","reference_temperature_c":22,"cool_comfort_c":25.3,"presence_entities":[],"pet_guard":True,"protected_min_c":19.5,"protected_max_c":27})
    assert flow["type"]=="create_entry",flow
    await hass.async_block_till_done()
    assert e.options["primary_step_c"]==0.5
    assert not e.runtime_data.active_guard.armed
    heat=entity(hass,e,"sensor","recommended_temperature")
    assert float(hass.states.get(heat).state)==22
    assert e.runtime_data.attrs["cooling_targets"]["climate.cooling"]==25
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_selected_ahc_import_and_stale_source(hass:HomeAssistant):
    from pathlib import Path
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    reg=er.async_get(hass)
    automation=reg.async_get_or_create("automation","automation","ahc-test-id",suggested_object_id="ahc_test")
    hass.states.async_set(automation.entity_id,"on",{"id":"ahc-test-id"})
    path=Path(hass.config.path("automations.yaml"))
    original='- id: ahc-test-id\n  alias: Existing AHC\n  use_blueprint:\n    path: panhans/heating_control.yaml\n    input:\n      input_trvs: [climate.test]\n      input_temperature_comfort_static: 23\n'
    await hass.async_add_executor_job(path.write_text,original)
    before=dict(e.options)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"import_ahc"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"ahc_automation":automation.entity_id})
    assert flow["step_id"]=="review_import",flow
    assert "Reference temperature c: 23" in flow["description_placeholders"]["mapped"]
    assert dict(e.options)==before
    await hass.async_add_executor_job(path.write_text,original.replace('static: 23','static: 24'))
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"confirm":True})
    assert flow["type"]=="abort" and flow["reason"]=="import_changed",flow
    assert dict(e.options)==before
    await hass.async_add_executor_job(path.write_text,original)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"import_ahc"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"ahc_automation":automation.entity_id})
    assert flow["step_id"]=="review_import",flow
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"confirm":True})
    assert flow["type"]=="create_entry",flow
    await hass.async_block_till_done()
    assert e.options["reference_temperature_c"]==23
    assert e.options["control_mode"]=="observe"
    assert not e.runtime_data.active_guard.armed
    assert await hass.async_add_executor_job(path.read_text)==original
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_import_needs_exactly_one_source(hass:HomeAssistant):
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"import_ahc"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{})
    assert flow["errors"]["base"]=="select_import_source",flow
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"ahc_automation":"automation.test","ahc_json":"{}"})
    assert flow["errors"]["base"]=="select_import_source",flow
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_dashboard_startup_upgrades_owned_views_and_preserves_edits(hass: HomeAssistant, hass_ws_client):
    from homeassistant.components.lovelace.const import LOVELACE_DATA
    from custom_components.thermal_rhythm.dashboard import DASHBOARD_PATH, dashboard_spec
    from custom_components.thermal_rhythm.dashboard_update import async_refresh_dashboard
    from pytest_homeassistant.common import async_mock_service

    source(hass)
    e = entry(hass)
    commands = async_mock_service(hass, "climate", "set_temperature")
    mode_commands = async_mock_service(hass, "climate", "set_hvac_mode")
    await setup_zone(hass, e)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "lovelace/dashboards/create",
                                   "url_path": DASHBOARD_PATH, "title": "Climate Control",
                                   "require_admin": False})
    assert (await client.receive_json())["success"]
    dashboard = hass.data[LOVELACE_DATA].dashboards[DASHBOARD_PATH]
    stock = dashboard_spec(hass, legacy=True)
    overview = stock["views"][0]
    overview["cards"].insert(0, overview["cards"].pop(2))
    health = stock["views"][2]
    health["cards"].append({"type": "markdown", "content": "My maintenance notes"})
    user_view = {"title": "My view", "path": "notes", "cards": []}
    stock["views"].append(user_view)
    await dashboard.async_save(stock)
    await client.send_json_auto_id({"type": "lovelace/resources/create", "res_type": "module",
                                   "url": "/thermal_rhythm/frontend-v096.js"})
    assert (await client.receive_json())["success"]

    await async_refresh_dashboard(hass)
    resources = hass.data[LOVELACE_DATA].resources
    assert any(resource["url"] == "/thermal_rhythm/frontend-v132.js"
               for resource in resources.async_items())
    updated = await dashboard.async_load(False)
    generated = dashboard_spec(hass)
    history=updated["views"][1]["sections"][0]["cards"][0]
    assert history["type"]=="custom:thermal-rhythm-history-card"
    assert history["native"]["type"]=="history-graph"
    assert history["native"]["hours_to_show"]==24
    assert history["series"]["heat"]==entity(hass,e,"sensor","recommended_temperature")
    assert history["appliances"]==["climate.test"]
    assert updated["views"][:2] == generated["views"][:2]
    assert updated["views"][2] == health
    assert updated["views"][-1] == user_view
    from homeassistant.components.frontend import DATA_PANELS
    assert hass.data[DATA_PANELS][DOMAIN].sidebar_title is None

    # A renamed zone can update previously claimed views from the new runtime spec.
    hass.config_entries.async_update_entry(e, title="Renamed room")
    await hass.async_block_till_done()
    await async_refresh_dashboard(hass)
    renamed = await dashboard.async_load(False)
    assert renamed["views"][:2] == dashboard_spec(hass)["views"][:2]
    assert renamed["views"][2] == health
    assert renamed["views"][-1] == user_view
    assert not e.runtime_data.active_guard.armed
    assert not commands and not mode_commands

    # Repeated starts are idempotent and avoid rewriting the saved configuration.
    await async_refresh_dashboard(hass)
    assert await dashboard.async_load(False) is renamed

    # Replacing the primary thermostat refreshes managed views, not user edits.
    source(hass,"climate.second")
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"primary_device"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{
        "climate_entity":"climate.second","confirm":True})
    assert flow["type"]=="abort" and flow["reason"]=="primary_updated"
    await hass.async_block_till_done()
    replaced=await dashboard.async_load(False)
    assert replaced["views"][0]==dashboard_spec(hass)["views"][0]
    assert replaced["views"][3]==dashboard_spec(hass)["views"][3]
    assert replaced["views"][2]==health and replaced["views"][-1]==user_view
    assert not e.runtime_data.active_guard.armed and not commands and not mode_commands

async def test_standalone_retains_owned_backup_when_room_sensor_disappears(hass:HomeAssistant):
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    attrs={"hvac_modes":["off","heat"],"temperature":22,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)}
    hass.states.async_set("climate.test","off",attrs)
    panel={**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1,"temperature":20}
    hass.states.async_set("climate.backup","off",panel)
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    hass.states.async_set("binary_sensor.heat","off")
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"backup_heat_entity":"climate.backup",
        "backup_heat_approved":True,"parallel_load_verified":True,"emergency_fixed_heater":True,
        "failover_policy":"automatic","pet_guard":True,"room_temperature_entity":"sensor.room",
        "heat_activity_entity":"binary_sensor.heat","space_heating_off_safe":True,"season_strategy":"heating"})
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    zone=e.runtime_data
    zone.emergency.fixed_failover.owned=True
    zone.emergency.heat_target=20
    zone.emergency.attempt.attempt_recorded=True
    hass.states.async_set("climate.backup","heat",panel)
    hass.states.async_set("sensor.room","unavailable",{"device_class":"temperature","unit_of_measurement":"°C"})
    await zone._evaluate()
    assert not zone.coordinator.machine.armed
    assert zone.emergency.armed and zone.emergency.fixed_failover.owned
    assert zone.emergency.restored_session
    await hass.services.async_call("switch","turn_off",{"entity_id":switch},blocking=True)
    assert not zone.emergency.armed and not zone.emergency.restored_session
    assert await hass.config_entries.async_unload(e.entry_id)


@pytest.mark.parametrize("restart_while_waiting",[False,True])
async def test_auto_permission_waits_for_boiler_and_respects_off(hass:HomeAssistant,restart_while_waiting):
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    attrs={"hvac_modes":["off","heat"],"temperature":22,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)}
    hass.states.async_set("climate.test","unavailable",attrs)
    hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    hass.states.async_set("binary_sensor.heat","off")
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"backup_heat_entity":"climate.backup",
        "backup_heat_approved":True,"parallel_load_verified":True,"emergency_fixed_heater":True,
        "resume_after_restart":True,"failover_policy":"automatic","pet_guard":True,
        "room_temperature_entity":"sensor.room","heat_activity_entity":"binary_sensor.heat",
        "space_heating_off_safe":True,"season_strategy":"heating"})
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    z=e.runtime_data
    assert z.restart.auto_requested and not z.active_guard.armed
    assert hass.states.get(switch).state=="on"
    assert hass.states.get(switch).attributes["runtime_armed"] is False
    if restart_while_waiting:
        z.restart.stopping=True
        hass.data["thermal_rhythm_master"].started_entries.clear()
        assert await hass.config_entries.async_reload(e.entry_id)
        await hass.async_block_till_done()
        z=e.runtime_data
        assert z.restart.auto_requested and not z.active_guard.armed
    hass.states.async_set("climate.test","off",attrs)
    await hass.async_block_till_done()
    assert z.active_guard.armed and z.restart.auto_requested
    assert hass.states.get(switch).attributes["runtime_armed"] is True
    await hass.services.async_call("switch","turn_off",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    assert not z.restart.auto_requested and not z.active_guard.armed
    hass.states.async_set("climate.test","unavailable",{})
    hass.states.async_set("climate.test","off",attrs)
    await hass.async_block_till_done()
    assert not z.active_guard.armed and hass.states.get(switch).state=="off"
    await hass.config_entries.async_unload(e.entry_id)


async def test_household_preferences_saved_without_reload_or_new_entities(hass:HomeAssistant,hass_ws_client,hass_read_only_access_token):
    from custom_components.thermal_rhythm.household_preferences import preferences
    source(hass)
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass)
    hass.config_entries.async_update_entry(e,options={**e.options,"room_temperature_entity":"sensor.room","pet_guard":True,"season_strategy":"heating"})
    await setup_zone(hass,e)
    z=e.runtime_data
    before=preferences(z.options)
    client=await hass_ws_client(hass)
    readonly=await hass_ws_client(hass,access_token=hass_read_only_access_token)
    msg={"type":"thermal_rhythm/save_preferences","entry_id":e.entry_id,"original":before,"patch":{"protected_min_c":20}}
    await readonly.send_json_auto_id(msg)
    assert not (await readonly.receive_json())["success"]
    assert preferences(z.options)==before
    for patch in ({"protected_min_c":28},{"season_strategy":"invalid"},{"control_mode":"standalone"},{"pet_guard":"yes"}):
        await client.send_json_auto_id({**msg,"patch":patch})
        assert not (await client.receive_json())["success"]
        assert preferences(z.options)==before
    await client.send_json_auto_id(msg)
    result=await client.receive_json()
    assert result["success"],result
    await hass.async_block_till_done()
    assert e.runtime_data is z and z.configuration_current
    assert e.options["protected_min_c"]==20
    assert z.options["protected_min_c"]==20
    assert not z.active_guard.armed
    await client.send_json_auto_id(msg)
    assert not (await client.receive_json())["success"]
    await hass.config_entries.async_unload(e.entry_id)


async def test_active_household_preference_preserves_auto_and_restart_record(hass:HomeAssistant,hass_ws_client):
    from custom_components.thermal_rhythm.household_preferences import preferences
    from custom_components.thermal_rhythm.restart import configuration_fingerprint
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    attrs={"hvac_modes":["off","heat"],"temperature":22,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)}
    hass.states.async_set("climate.test","off",attrs)
    hass.states.async_set("climate.backup","off",{**attrs,"min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    hass.states.async_set("binary_sensor.heat","off")
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"backup_heat_entity":"climate.backup",
        "backup_heat_approved":True,"parallel_load_verified":True,"emergency_fixed_heater":True,
        "resume_after_restart":True,"failover_policy":"automatic","pet_guard":True,
        "room_temperature_entity":"sensor.room","heat_activity_entity":"binary_sensor.heat",
        "space_heating_off_safe":True,"season_strategy":"heating"})
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    z=e.runtime_data
    assert z.active_guard.armed and z.restart.auto_requested and z.emergency.resume_authorized
    client=await hass_ws_client(hass)
    msg={"type":"thermal_rhythm/save_preferences","entry_id":e.entry_id,
        "original":preferences(z.options),"patch":{"protected_min_c":20}}
    await client.send_json_auto_id({**msg,"patch":{"pet_guard":False}})
    assert not (await client.receive_json())["success"]
    assert z.active_guard.armed
    await client.send_json_auto_id(msg)
    result=await client.receive_json()
    assert result["success"],result
    await hass.async_block_till_done()
    assert e.runtime_data is z and z.active_guard.armed and z.restart.auto_requested
    assert z.options["protected_min_c"]==20
    await client.send_json_auto_id({"type":"thermal_rhythm/curve","entry_id":e.entry_id})
    original=(await client.receive_json())["result"]["settings"]
    z.restart.pending={"equipment":{}}
    await client.send_json_auto_id({"type":"thermal_rhythm/save_curve","entry_id":e.entry_id,
        "original":original,"patch":{"reference_temperature_c":22.5}})
    rejected=await client.receive_json()
    assert not rejected["success"] and e.runtime_data is z and z.active_guard.armed
    assert z.options["reference_temperature_c"]==original["reference_temperature_c"]
    z.restart.pending=None
    await client.send_json_auto_id({"type":"thermal_rhythm/save_curve","entry_id":e.entry_id,
        "original":original,"patch":{"reference_temperature_c":22.5}})
    saved=await client.receive_json()
    assert saved["success"],saved
    await hass.async_block_till_done()
    assert e.runtime_data is z and z.active_guard.armed and z.restart.auto_requested
    assert z.options["reference_temperature_c"]==22.5
    record=await z.restart.store.async_load()
    assert record["configuration"]==configuration_fingerprint(z.options) and record["auto_requested"]
    reserve=await z.emergency.store.async_load()
    assert reserve["resume_configuration"]==record["configuration"] and reserve["resume_authorized"]
    z.restart.stopping=True
    hass.data["thermal_rhythm_master"].started_entries.clear()
    hass.states.async_set("climate.test","off",attrs)
    hass.states.async_set("binary_sensor.heat","off")
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    assert e.runtime_data.active_guard.armed and e.runtime_data.restart.auto_requested
    assert e.runtime_data.options["protected_min_c"]==20
    await hass.config_entries.async_unload(e.entry_id)


@pytest.mark.parametrize("outcome",["summer","winter","cooling_restart","interrupted_cool","unavailable_reserve","live_cooling_loss"])
async def test_reported_cooling_policy_resumes_normal_seasonal_control(hass:HomeAssistant,outcome,monkeypatch):
    assert await async_setup_component(hass,"automation",{})
    assert await async_setup_component(hass,"script",{})
    heat={"hvac_modes":["off","heat"],"temperature":19.5,"current_temperature":22,
        "min_temp":5,"max_temp":30,"target_temp_step":0.5,
        "supported_features":int(ClimateEntityFeature.TARGET_TEMPERATURE)}
    cool={**heat,"hvac_modes":["off","cool"],"assumed_state":True,"temperature":25}
    backup={**heat,"min_temp":10,"max_temp":45,"target_temp_step":1}
    hass.states.async_set("climate.test","heat",heat)
    hass.states.async_set("climate.ac","off",cool)
    hass.states.async_set("climate.backup","off",backup)
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    e=entry(hass,mode="standalone")
    hass.config_entries.async_update_entry(e,options={**e.options,"equipment_mode":"combined",
        "additional_cooling_entities":["climate.ac"],"backup_heat_entity":"climate.backup",
        "backup_heat_approved":True,"parallel_load_verified":True,"emergency_fixed_heater":True,
        "fixed_backup_reported_activity":True,"resume_after_restart":True,"allow_heat_only_recovery":True,
        "allow_reported_cooling_recovery":True,"failover_policy":"automatic","pet_guard":True,"pet_guard_cross_season":True,
        "room_temperature_entity":"sensor.room","space_heating_off_safe":True,
        "heat_standby_policy":"protected","season_strategy":"heating" if outcome=="winter" else "cooling"})
    calls=[]
    async def ack(call):
        data=dict(call.data)
        calls.append(data)
        device=hass.states.get(data["entity_id"])
        values=dict(device.attributes)
        if "temperature" in data:
            values["temperature"]=data["temperature"]
        hass.states.async_set(device.entity_id,data.get("hvac_mode",device.state),values)
    hass.services.async_register("climate","set_hvac_mode",ack)
    hass.services.async_register("climate","set_temperature",ack)
    if outcome!="winter":
        hass.states.async_set("climate.test","off",heat)
    await setup_zone(hass,e)
    switch=entity(hass,e,"switch","heating_control")
    await hass.services.async_call("switch","turn_on",{"entity_id":switch},blocking=True)
    await hass.async_block_till_done()
    z=e.runtime_data
    assert z.active_guard.armed and not z.coordinator.heat_only
    assert set((await z.restart.store.async_load())["equipment"])=={"climate.test","climate.ac"}
    if outcome in ("cooling_restart","interrupted_cool","live_cooling_loss"):
        hass.states.async_set("sensor.room","26",{"device_class":"temperature","unit_of_measurement":"°C"})
        await hass.async_block_till_done()
        m=z.coordinator.machine
        assert m.quiet_since is not None
        m.quiet_since-=max(z.options["changeover_minutes"],z.options["compressor_off_minutes"])*60+1
        z.request()
        await hass.async_block_till_done()
        assert hass.states.get("climate.ac").state=="cool"
        if outcome=="live_cooling_loss":
            calls.clear()
            hass.states.async_set("climate.ac","unavailable",{})
            await hass.async_block_till_done()
            assert z.restart.auto_requested and z.restart.pending is not None
            assert not z.active_guard.armed
            assert not calls
            assert z.emergency.resume_authorized
            # A refused automatic arm must wait for new evidence rather than
            # requeue itself within the same evaluation forever.
            attempts=[]
            def blocked_arm(plan,monitor):
                attempts.append(1)
                if len(attempts)>3:
                    raise AssertionError("Automatic arm retried without new evidence")
                return z.arm_refused("Test: temporary recovery interlock")
            with monkeypatch.context() as patch:
                patch.setattr(z.coordinator,"arm",blocked_arm)
                hass.states.async_set("climate.test","off",heat)
                hass.states.async_set("climate.backup","off",backup)
                hass.states.async_set("climate.ac","cool",cool)
                await hass.async_block_till_done()
                assert attempts and len(attempts)<=3
                assert not z.active_guard.armed and z.restart.pending is not None
                assert z.restart.auto_requested and z.emergency.resume_authorized
                assert not calls
            z.request()
            await hass.async_block_till_done()
            assert z.active_guard.armed and z.restart.auto_requested,(z.restart.status,z.last_arm_failure)
            assert not z.coordinator.heat_only and z.emergency.resume_authorized
            await hass.config_entries.async_unload(e.entry_id)
            return
        if outcome=="interrupted_cool":
            assert await z.restart.checkpoint(command_pending=True,
                command=("climate","set_temperature",{"entity_id":"climate.ac","temperature":24}))
    z.restart.stopping=True
    if outcome=="unavailable_reserve":
        hass.states.async_set("climate.backup","unavailable",{})
    hass.states.async_set("climate.test","heat" if outcome=="winter" else "off",heat)
    hass.states.async_set("climate.ac","cool" if outcome in ("cooling_restart","interrupted_cool") else "off",cool)
    hass.data["thermal_rhythm_master"].started_entries.clear()
    assert await hass.config_entries.async_reload(e.entry_id)
    await hass.async_block_till_done()
    z=e.runtime_data
    if outcome=="interrupted_cool":
        assert not z.active_guard.armed and z.restart.auto_requested
        assert z.restart.status=="waiting_for_command_reconciliation"
        z.restart.pending["at"]-=91
        z.request()
        await hass.async_block_till_done()
    assert z.active_guard.armed and z.restart.auto_requested,(z.restart.status,z.last_arm_failure)
    assert not z.coordinator.heat_only
    assert z.attrs["reported_cooling_policy"]
    if outcome in ("summer","unavailable_reserve"):
        calls.clear()
        hass.states.async_set("sensor.room","26",{"device_class":"temperature","unit_of_measurement":"°C"})
        await hass.async_block_till_done()
        m=z.coordinator.machine
        if m.quiet_since is not None:
            m.quiet_since-=max(z.options["changeover_minutes"],z.options["compressor_off_minutes"])*60+1
        z.request()
        await hass.async_block_till_done()
        if outcome=="unavailable_reserve":
            assert not any(c.get("hvac_mode")=="cool" for c in calls)
            hass.states.async_set("climate.backup","off",backup)
            await hass.async_block_till_done()
            z.request()
            await hass.async_block_till_done()
        assert hass.states.get("climate.ac").state=="cool"
        assert any(c.get("hvac_mode")=="cool" for c in calls)
    if outcome=="winter":
        assert not any(c.get("hvac_mode")=="cool" for c in calls)
    await hass.config_entries.async_unload(e.entry_id)

async def test_boiler_quick_setup_requires_independent_sensor(hass:HomeAssistant):
    source(hass)
    e=entry(hass)
    await setup_zone(hass,e)
    flow=await hass.config_entries.options.async_init(e.entry_id)
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{"next_step_id":"quick_setup"})
    values={"equipment_mode":"heating","modulating_boiler":True,"reference_temperature_c":22,
            "cool_comfort_c":25,"pet_guard":False,"protected_min_c":19.5,"protected_max_c":27}
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],dict(values))
    assert flow["errors"]["modulating_boiler"]=="boiler_room_required"
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    flow=await hass.config_entries.options.async_configure(flow["flow_id"],{**values,"room_temperature_entity":"sensor.room"})
    assert flow["type"]=="create_entry",flow
    await hass.async_block_till_done()
    assert e.options["modulating_boiler"] is True and not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)

async def test_boiler_first_setup_validates_and_preserves_equipment(hass:HomeAssistant):
    source(hass)
    source(hass,"climate.ac")
    hass.states.async_set("sensor.room","22",{"device_class":"temperature","unit_of_measurement":"°C"})
    flow=await hass.config_entries.flow.async_init(DOMAIN,context={"source":"user"},
        data={"climate_entity":"climate.test","reference_temperature_c":22})
    assert flow["step_id"]=="equipment"
    equipment={"equipment_mode":"combined","additional_cooling_entities":["climate.ac"],"modulating_boiler":True}
    flow=await hass.config_entries.flow.async_configure(flow["flow_id"],dict(equipment))
    assert flow["errors"]=={"modulating_boiler":"boiler_room_required"}
    flow=await hass.config_entries.flow.async_configure(flow["flow_id"],{**equipment,"room_temperature_entity":"sensor.room"})
    assert flow["step_id"]=="household"
    flow=await hass.config_entries.flow.async_configure(flow["flow_id"],{"pet_guard":False,"protected_min_c":19.5,"protected_max_c":27})
    assert flow["type"]=="create_entry",flow
    await hass.async_block_till_done()
    e=flow["result"]
    assert e.options["modulating_boiler"] and e.options["additional_cooling_entities"]==["climate.ac"]
    assert not e.runtime_data.active_guard.armed
    assert await hass.config_entries.async_unload(e.entry_id)
