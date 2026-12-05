"""Emergency-only mode exercises commands with simulated HA equipment."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.const import UnitOfTemperature
from custom_components.thermal_rhythm.emergency_ir import EmergencyIR
from custom_components.thermal_rhythm.incidents import assess


@pytest.fixture
def zone(hass):
    options={"control_mode":"emergency_only","emergency_ir_unverified":True,
        "parallel_load_verified":True,"backup_heat_approved":True,"pet_guard":True,
        "room_temperature_entity":"sensor.room","failover_policy":"automatic",
        "backup_heat_entity":"climate.ac","backup_heat_target_c":19.5,
        "failed_start_minutes":15,"fixed_backup_delay_minutes":15,"compressor_off_minutes":5,"shutdown_timeout_minutes":15,"recovery_observation_minutes":30,
        "protected_min_c":19.5,"protected_max_c":27}
    hass.states.async_set("climate.ac","off",{"min_temp":16,"max_temp":30,"target_temp_step":1})
    monitor=SimpleNamespace(temperature_c=18.0,status="too_cold")
    scope=SimpleNamespace(capable=lambda roles:True,ownership_conflict=lambda:False,primary_roles={},
        failover=SimpleNamespace(competing_writer=lambda:False))
    return SimpleNamespace(options=options,hass=hass,entry=SimpleNamespace(entry_id="test"),
        source="climate.boiler",coordinator=scope,health=SimpleNamespace(power_ready=True),
        dispatch_permitted=True,_monitor=lambda:monitor,monitor_source="sensor.room",
        _policy=lambda:SimpleNamespace(permits_write=True,target_c=22),
        monitor_report=1000,unit=UnitOfTemperature.CELSIUS)

async def observe_fixed_recovery(emergency,zone,monkeypatch):
    clock=[10000]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    await emergency.evaluate(zone._monitor())
    clock[0]+=zone.options["recovery_observation_minutes"]*60
    zone.monitor_report+=1
    await emergency.evaluate(zone._monitor())

async def test_fixed_heater_attempt_persists_then_starts_without_compressor_off(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False,fixed_backup_delay_minutes=2)
    hass.states.async_set("climate.ac","off",{"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1})
    events=[]
    async def save(data): events.append(("save",dict(data)))
    async def heat(call): events.append(("heat",dict(call.data)))
    hass.services.async_register("climate","set_temperature",heat)
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=save)
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=119
    await emergency.evaluate(zone._monitor())
    assert not events
    clock[0]=120
    await emergency.evaluate(zone._monitor())
    assert [item[0] for item in events]==["save","heat"]
    assert events[0][1]["attempted"] is True
    assert events[1][1]["temperature"]==20
    assert emergency.status=="heat_attempt_unconfirmed"
    clock[0]=901
    await emergency.evaluate(zone._monitor())
    assert len(events)==2

async def test_fixed_backup_follows_boiler_outage_and_heating_recovery(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    heater={"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1}
    hass.states.async_set("climate.ac","off",heater)
    hass.states.async_set("climate.boiler","unavailable")
    zone._monitor().temperature_c=22
    sent=[]
    async def record(call): sent.append((call.service,dict(call.data)))
    hass.services.async_register("climate","set_temperature",record)
    hass.services.async_register("climate","set_hvac_mode",record)
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=899
    await emergency.evaluate(zone._monitor())
    assert emergency.fixed_wait_seconds==1
    assert not sent
    clock[0]=900
    await emergency.evaluate(zone._monitor())
    assert not sent and emergency.status=="waiting_for_cold"
    zone._monitor().temperature_c=19.4
    clock[0]=901
    await emergency.evaluate(zone._monitor())
    assert sent[0][0]=="set_temperature" and sent[0][1]["temperature"]==20
    hass.states.async_set("climate.ac","heat",{**heater,"temperature":20})
    clock[0]=902
    await emergency.evaluate(zone._monitor())
    assert emergency.status=="heat_attempt_unconfirmed"
    hass.states.async_set("climate.boiler","heat",{"hvac_action":"heating"})
    clock[0]=903
    await emergency.evaluate(zone._monitor())
    assert len(sent)==1  # reported heating alone is insufficient while cold
    zone._monitor().temperature_c=20
    clock[0]=904
    await emergency.evaluate(zone._monitor())
    assert len(sent)==1
    clock[0]+=zone.options["recovery_observation_minutes"]*60
    zone.monitor_report+=1
    await emergency.evaluate(zone._monitor())
    assert sent[-1][0]=="set_hvac_mode" and sent[-1][1]["hvac_mode"]=="off"
    hass.states.async_set("climate.ac","off",heater)
    clock[0]+=1
    await emergency.evaluate(zone._monitor())
    assert emergency.status=="backup_stopped"
    assert emergency.attempt.attempt_recorded is False

async def test_fixed_backup_room_warms_during_persistence_without_losing_authorization(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    hass.states.async_set("climate.ac","off",{"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("climate.boiler","unavailable")
    sent=[]
    hass.services.async_register("climate","set_temperature",lambda call:sent.append(call))
    async def warm_during_save(data):
        if data.get("attempted"):
            zone._monitor().temperature_c=20
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=warm_during_save)
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    await emergency.evaluate(zone._monitor())
    assert not sent and emergency.armed and not emergency.attempt.attempt_recorded
    assert emergency.status=="waiting_for_cold"

async def test_fixed_backup_outage_timer_resets_when_boiler_returns(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    hass.states.async_set("climate.ac","off",{"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("climate.boiler","unavailable")
    sent=[]
    hass.services.async_register("climate","set_temperature",lambda call:sent.append(call))
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=899
    hass.states.async_set("climate.boiler","heat",{"hvac_action":"idle"})
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    hass.states.async_set("climate.boiler","unavailable")
    await emergency.evaluate(zone._monitor())
    clock[0]=1799
    await emergency.evaluate(zone._monitor())
    assert not sent
    clock[0]=1800
    await emergency.evaluate(zone._monitor())
    assert len(sent)==1

async def test_fixed_backup_rechecks_boiler_after_persisting_attempt(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    hass.states.async_set("climate.ac","off",{"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("climate.boiler","unavailable")
    sent=[]
    hass.services.async_register("climate","set_temperature",lambda call:sent.append(call))
    async def restore_boiler(data):
        hass.states.async_set("climate.boiler","heat",{"hvac_action":"idle"})
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=restore_boiler)
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    await emergency.evaluate(zone._monitor())
    assert not sent and not emergency.attempt.attempt_recorded

async def test_fixed_heater_profile_rejects_assumed_or_reversible_state(hass,zone):
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=True)
    emergency=EmergencyIR(zone)
    emergency.storage_ok=True
    for attrs in ({"hvac_modes":["off","heat"],"assumed_state":True},
                  {"hvac_modes":["off","heat","cool"]},{}):
        hass.states.async_set("climate.ac","off",attrs)
        assert not emergency.arm()

async def test_restored_fixed_attempt_is_only_owned_if_mode_and_target_match(hass,zone):
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    attrs={"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1,"temperature":20}
    hass.states.async_set("climate.ac","heat",attrs)
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value={"attempted":True,
        "resume_authorized":True,"fixed_entity":"climate.ac","fixed_target":20}),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm() and emergency.fixed_failover.owned
    assert emergency.status=="heat_attempt_unconfirmed"
    emergency.stop()
    hass.states.async_set("climate.ac","heat",{**attrs,"temperature":21})
    assert emergency.arm() and not emergency.fixed_failover.owned
    assert emergency.status=="previous_attempt_unconfirmed"

async def test_restored_fixed_backup_stops_when_boiler_reports_heating(hass,zone,monkeypatch):
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    attrs={"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1,"temperature":20}
    hass.states.async_set("climate.ac","heat",attrs)
    hass.states.async_set("climate.boiler","heat",{"hvac_action":"heating"})
    sent=[]
    hass.services.async_register("climate","set_hvac_mode",lambda call:sent.append(dict(call.data)))
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value={"attempted":True,
        "resume_authorized":True,"fixed_entity":"climate.ac","fixed_target":20}),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    zone._monitor().temperature_c=20
    await observe_fixed_recovery(emergency,zone,monkeypatch)
    assert sent==[{"entity_id":"climate.ac","hvac_mode":"off"}]

async def test_owned_fixed_heater_can_stop_when_cooling_state_becomes_unknown(hass,zone,monkeypatch):
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False,
                        fixed_backup_reported_activity=True)
    zone.coordinator.primary_roles={"climate.ir":frozenset(("cool",))}
    attrs={"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1,"temperature":20}
    hass.states.async_set("climate.ac","heat",attrs)
    hass.states.async_set("climate.ir","off",{"assumed_state":True})
    hass.states.async_set("climate.boiler","heat",{"hvac_action":"heating"})
    sent=[]
    hass.services.async_register("climate","set_hvac_mode",lambda call:sent.append(dict(call.data)))
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value={"attempted":True,
        "resume_authorized":True,"fixed_entity":"climate.ac","fixed_target":20}),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm() and emergency.fixed_failover.owned
    hass.states.async_set("climate.ir","unavailable")
    zone._monitor().temperature_c=20
    await observe_fixed_recovery(emergency,zone,monkeypatch)
    assert sent==[{"entity_id":"climate.ac","hvac_mode":"off"}]

async def test_restart_does_not_repeat_an_unconfirmed_fixed_shutdown(hass,zone):
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    attrs={"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1,"temperature":20}
    hass.states.async_set("climate.ac","heat",attrs)
    hass.states.async_set("climate.boiler","heat",{"hvac_action":"heating"})
    sent=[]
    hass.services.async_register("climate","set_hvac_mode",lambda call:sent.append(dict(call.data)))
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value={"attempted":True,
        "resume_authorized":True,"fixed_entity":"climate.ac","fixed_target":20,"stop_attempted":True}),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    assert not sent and emergency.status=="previous_attempt_unconfirmed"
    hass.states.async_set("climate.ac","off",attrs)
    await emergency.evaluate(zone._monitor())
    assert not emergency.attempt.attempt_recorded and not emergency.stop_attempted

async def test_fixed_shutdown_rechecks_boiler_after_storing_intent(hass,zone,monkeypatch):
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    attrs={"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1,"temperature":20}
    hass.states.async_set("climate.ac","heat",attrs)
    hass.states.async_set("climate.boiler","heat",{"hvac_action":"heating"})
    sent=[]
    hass.services.async_register("climate","set_hvac_mode",lambda call:sent.append(dict(call.data)))
    async def lose_boiler(data):
        if data.get("stop_attempted"):
            hass.states.async_set("climate.boiler","unavailable")
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value={"attempted":True,
        "resume_authorized":True,"fixed_entity":"climate.ac","fixed_target":20}),async_save=lose_boiler)
    await emergency.load()
    assert emergency.arm()
    zone._monitor().temperature_c=20
    await observe_fixed_recovery(emergency,zone,monkeypatch)
    assert not sent and not emergency.stop_attempted
    assert emergency.fixed_failover.owned
    assert hass.states.get("climate.boiler").state=="unavailable"

async def test_fixed_heater_does_not_override_an_already_running_device(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    hass.states.async_set("climate.ac","heat",{"hvac_modes":["off","heat"],"temperature":24,"min_temp":10,"max_temp":45,"target_temp_step":1})
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    await emergency.evaluate(zone._monitor())
    assert not emergency.armed and emergency.status=="emergency_external_change"
    emergency.store.async_save.assert_not_awaited()

async def test_fixed_restart_permission_is_configuration_bound(hass,zone):
    from custom_components.thermal_rhythm.restart import configuration_fingerprint
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    record={"attempted":True,"resume_authorized":True,"fixed_entity":"climate.ac","fixed_target":20}
    for configuration,allowed in ((None,False),(configuration_fingerprint(zone.options),True),("changed",False)):
        emergency=EmergencyIR(zone)
        emergency.store=SimpleNamespace(async_load=AsyncMock(return_value={**record,
            "resume_configuration":configuration}),async_save=AsyncMock())
        await emergency.load()
        assert emergency.resume_authorized is allowed
        assert emergency.attempt.attempt_recorded  # never erase an uncertain command

async def test_fixed_manual_takeover_revokes_restart_authorization(hass,zone):
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    hass.states.async_set("climate.ac","heat",{"hvac_modes":["off","heat"],"temperature":24,"min_temp":10,"max_temp":45,"target_temp_step":1})
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    emergency.resume_authorized=True
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    assert not emergency.armed and not emergency.resume_authorized
    assert emergency.store.async_save.await_args.args[0]["resume_authorized"] is False

async def test_fixed_heater_storage_failure_never_dispatches(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    hass.states.async_set("climate.ac","off",{"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1})
    sent=[]
    hass.services.async_register("climate","set_temperature",lambda call:sent.append(call))
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock(side_effect=OSError("disk")))
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    await emergency.evaluate(zone._monitor())
    assert not emergency.armed and emergency.status=="storage_unavailable" and not sent


async def test_ir_attempt_is_persisted_before_each_command_and_never_blindly_retried(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    events=[]
    async def save(data): events.append(("save",dict(data)))
    async def off(call): events.append(("off",dict(call.data)))
    async def heat(call): events.append(("heat",dict(call.data)))
    hass.services.async_register("climate","set_hvac_mode",off)
    hass.services.async_register("climate","set_temperature",heat)
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=save)
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    zone.monitor_report+=900
    await emergency.evaluate(zone._monitor())
    assert [e[0] for e in events]==["save","off"]
    assert emergency.status=="off_attempt_unconfirmed"
    clock[0]=1200
    await emergency.evaluate(zone._monitor())
    assert [e[0] for e in events]==["save","off","save","heat"]
    assert events[-1][1]["temperature"]==20
    assert emergency.status=="heat_attempt_unconfirmed"
    # This is an assumed HA state, not physical acknowledgement.
    hass.states.async_set("climate.ac","heat",{"temperature":20,"min_temp":16,"max_temp":30,"target_temp_step":1})
    clock[0]=2400
    await emergency.evaluate(zone._monitor())
    assert len(events)==4
    assert assess({"resilience_reason":emergency.status,"resilience_severity":"critical"},zone._monitor(),zone.options)[1]=="heat_attempt_unconfirmed"


async def test_ir_requires_a_new_room_report_and_revalidates_source_after_storage(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    sent=[]
    hass.services.async_register("climate","set_hvac_mode",lambda call:sent.append(call))
    async def switch_sensor(data):
        zone.monitor_source="sensor.fallback"
        zone.monitor_report+=1
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=switch_sensor)
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    await emergency.evaluate(zone._monitor())
    assert not sent and not emergency.attempt.attempt_recorded
    zone.monitor_report+=900
    await emergency.evaluate(zone._monitor())
    assert emergency.attempt.attempt_recorded and not emergency.armed and not sent

async def test_ir_recovery_cannot_clear_attempt_from_cached_or_switched_sensor(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value={"attempted":True}),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    zone._monitor().temperature_c=21
    await emergency.evaluate(zone._monitor())
    clock[0]=1800
    await emergency.evaluate(zone._monitor())
    assert emergency.attempt.attempt_recorded
    zone.monitor_source="sensor.fallback"
    zone.monitor_report+=1800
    await emergency.evaluate(zone._monitor())
    assert emergency.attempt.attempt_recorded
    clock[0]=3600
    zone.monitor_report+=1800
    await emergency.evaluate(zone._monitor())
    assert not emergency.attempt.attempt_recorded

async def test_observed_external_mode_change_after_attempt_stops_control(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    hass.services.async_register("climate","set_hvac_mode",lambda call:None)
    hass.services.async_register("climate","set_temperature",lambda call:None)
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900; zone.monitor_report+=900; await emergency.evaluate(zone._monitor())
    clock[0]=1200; await emergency.evaluate(zone._monitor())
    hass.states.async_set("climate.ac","heat",{"temperature":20,"min_temp":16,"max_temp":30,"target_temp_step":1})
    clock[0]=1210; await emergency.evaluate(zone._monitor())
    hass.states.async_set("climate.ac","cool",{"temperature":24,"min_temp":16,"max_temp":30,"target_temp_step":1})
    clock[0]=1220; await emergency.evaluate(zone._monitor())
    assert not emergency.armed and emergency.status=="emergency_external_change"


async def test_restart_never_rearms_or_repeats_a_recorded_attempt(hass,zone,monkeypatch):
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:2000)
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value={"attempted":True}),async_save=AsyncMock())
    await emergency.load()
    assert not emergency.armed
    assert emergency.arm()
    assert emergency.status=="previous_attempt_unconfirmed"
    await emergency.evaluate(zone._monitor())
    assert emergency.status=="previous_attempt_unconfirmed"


async def test_external_writer_and_observe_mode_cannot_arm(hass,zone):
    emergency=EmergencyIR(zone)
    emergency.storage_ok=True
    zone.coordinator.failover.competing_writer=lambda:True
    assert not emergency.arm()
    zone.coordinator.failover.competing_writer=lambda:False
    zone.options["control_mode"]="observe"
    assert not emergency.arm()


async def test_stale_room_and_reported_backup_fault_block_arm(hass,zone):
    emergency=EmergencyIR(zone)
    emergency.storage_ok=True
    zone._monitor().temperature_c=None
    assert not emergency.arm()
    zone._monitor().temperature_c=18
    zone.options["backup_heat_fault_entity"]="binary_sensor.backup_fault"
    zone.health.value=lambda key,now:None
    assert not emergency.arm()
    zone.health.value=lambda key,now:True
    assert not emergency.arm()
    zone.health.value=lambda key,now:False
    assert emergency.arm()


async def test_configured_mains_must_be_known_available_before_arm(hass,zone):
    emergency=EmergencyIR(zone)
    emergency.storage_ok=True
    zone.options["mains_power_entity"]="binary_sensor.mains"
    zone.health.value=lambda key,now:None
    assert not emergency.arm()
    zone.health.value=lambda key,now:False
    assert not emergency.arm()
    zone.health.value=lambda key,now:True
    assert emergency.arm()


async def test_master_pause_after_persistence_prevents_dispatch(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    async def save(data): zone.dispatch_permitted=False
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=save)
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    zone.monitor_report+=900
    await emergency.evaluate(zone._monitor())
    assert not emergency.armed
    assert emergency.status=="emergency_conditions_unavailable"
    assert emergency.attempt.attempt_recorded


async def test_storage_failure_prevents_emergency_command(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    async def fail_save(data): raise OSError("storage unavailable")
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=fail_save)
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    zone.monitor_report+=900
    await emergency.evaluate(zone._monitor())
    assert not emergency.armed and emergency.status=="storage_unavailable"


async def test_room_sensor_loss_during_dwell_prevents_heat(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    hass.services.async_register("climate","set_hvac_mode",lambda call:None)
    heat=AsyncMock()
    hass.services.async_register("climate","set_temperature",heat)
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    zone.monitor_report+=900
    await emergency.evaluate(zone._monitor())
    zone._monitor().temperature_c=None
    clock[0]=1200
    await emergency.evaluate(zone._monitor())
    assert not emergency.armed and emergency.status=="emergency_conditions_unavailable"
    heat.assert_not_awaited()


async def test_external_mode_change_during_dwell_stops_attempt(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    hass.services.async_register("climate","set_hvac_mode",lambda call:None)
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    zone.monitor_report+=900
    await emergency.evaluate(zone._monitor())
    hass.states.async_set("climate.ac","cool",{"min_temp":16,"max_temp":30,"target_temp_step":1})
    clock[0]=930
    await emergency.evaluate(zone._monitor())
    assert not emergency.armed
    assert emergency.status=="emergency_external_change"


async def test_cold_timer_resets_when_room_recovers(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    calls=[]
    hass.services.async_register("climate","set_hvac_mode",lambda call:calls.append(call))
    monitor=zone._monitor()
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(monitor)
    clock[0]=600; monitor.temperature_c=20
    await emergency.evaluate(monitor)
    clock[0]=700; monitor.temperature_c=18
    await emergency.evaluate(monitor)
    clock[0]=900
    await emergency.evaluate(monitor)
    assert not calls
    clock[0]=1600
    zone.monitor_report+=900
    await emergency.evaluate(monitor)
    assert len(calls)==1


async def test_off_state_gets_time_to_update_but_missing_ack_stops(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    hass.states.async_set("climate.ac","cool",{"min_temp":16,"max_temp":30,"target_temp_step":1})
    hass.services.async_register("climate","set_hvac_mode",lambda call:None)
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    zone.monitor_report+=900
    await emergency.evaluate(zone._monitor())
    clock[0]=930
    await emergency.evaluate(zone._monitor())
    assert emergency.armed and emergency.status=="off_attempt_unconfirmed"
    clock[0]=990
    await emergency.evaluate(zone._monitor())
    assert not emergency.armed and emergency.status=="emergency_external_change"


async def test_old_off_attempt_does_not_authorize_late_heat(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    hass.services.async_register("climate","set_hvac_mode",lambda call:None)
    heat=AsyncMock()
    hass.services.async_register("climate","set_temperature",heat)
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900; zone.monitor_report+=900; await emergency.evaluate(zone._monitor())
    clock[0]=2101; await emergency.evaluate(zone._monitor())
    assert not emergency.armed and emergency.status=="emergency_attempt_expired"
    heat.assert_not_awaited()

async def test_owned_fixed_backup_retains_ownership_during_room_sensor_outage(hass,zone,monkeypatch):
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    attrs={"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1,"temperature":20}
    hass.states.async_set("climate.ac","heat",attrs)
    hass.states.async_set("climate.boiler","heat",{"hvac_action":"heating"})
    sent=[]
    hass.services.async_register("climate","set_hvac_mode",lambda call:sent.append(dict(call.data)))
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value={"attempted":True,
        "resume_authorized":True,"fixed_entity":"climate.ac","fixed_target":20}),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm() and emergency.fixed_failover.owned
    zone._monitor().temperature_c=None
    await emergency.evaluate(zone._monitor())
    assert emergency.armed and emergency.fixed_failover.owned and not sent
    assert emergency.status=="emergency_conditions_unavailable"
    zone._monitor().temperature_c=18
    await emergency.evaluate(zone._monitor())
    assert not sent
    zone._monitor().temperature_c=20
    await observe_fixed_recovery(emergency,zone,monkeypatch)
    assert sent==[{"entity_id":"climate.ac","hvac_mode":"off"}]

async def test_owned_fixed_backup_reconciles_after_heater_unavailable(hass,zone,monkeypatch):
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    attrs={"hvac_modes":["off","heat"],"min_temp":10,"max_temp":45,"target_temp_step":1,"temperature":20}
    hass.states.async_set("climate.ac","heat",attrs)
    hass.states.async_set("climate.boiler","heat",{"hvac_action":"heating"})
    sent=[]
    hass.services.async_register("climate","set_hvac_mode",lambda call:sent.append(dict(call.data)))
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value={"attempted":True,
        "resume_authorized":True,"fixed_entity":"climate.ac","fixed_target":20}),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm() and emergency.fixed_failover.owned
    hass.states.async_set("climate.ac","unavailable")
    await emergency.evaluate(zone._monitor())
    assert emergency.armed and emergency.fixed_failover.owned and not sent
    hass.states.async_set("climate.ac","heat",attrs)
    zone._monitor().temperature_c=20
    await observe_fixed_recovery(emergency,zone,monkeypatch)
    assert sent==[{"entity_id":"climate.ac","hvac_mode":"off"}]

@pytest.mark.parametrize(("unit","minimum","maximum","step","expected"),[
    (UnitOfTemperature.CELSIUS,10,45,1,20),
    (UnitOfTemperature.CELSIUS,10,45,0.5,19.5),
    (UnitOfTemperature.FAHRENHEIT,50,113,1,68),
])
async def test_fixed_backup_uses_device_grid_and_home_assistant_units(hass,zone,monkeypatch,unit,minimum,maximum,step,expected):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    zone.unit=unit
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    hass.states.async_set("climate.ac","off",{"hvac_modes":["off","heat"],
        "min_temp":minimum,"max_temp":maximum,"target_temp_step":step})
    hass.states.async_set("climate.boiler","unavailable")
    sent=[]
    hass.services.async_register("climate","set_temperature",lambda call:sent.append(dict(call.data)))
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=900
    await emergency.evaluate(zone._monitor())
    assert len(sent)==1 and sent[0]["temperature"]==expected

async def test_fixed_backup_recovers_after_both_room_sensors_are_unavailable(hass,zone,monkeypatch):
    clock=[0]
    monkeypatch.setattr("custom_components.thermal_rhythm.emergency_ir.monotonic",lambda:clock[0])
    zone.options.update(emergency_fixed_heater=True,emergency_ir_unverified=False)
    hass.states.async_set("climate.ac","off",{"hvac_modes":["off","heat"],
        "min_temp":10,"max_temp":45,"target_temp_step":1})
    hass.states.async_set("climate.boiler","unavailable")
    sent=[]
    hass.services.async_register("climate","set_temperature",lambda call:sent.append(dict(call.data)))
    emergency=EmergencyIR(zone)
    emergency.store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_save=AsyncMock())
    await emergency.load()
    assert emergency.arm()
    await emergency.evaluate(zone._monitor())
    clock[0]=899
    zone._monitor().temperature_c=None
    await emergency.evaluate(zone._monitor())
    assert emergency.armed and emergency.status=="emergency_conditions_unavailable" and not sent
    clock[0]=920
    zone._monitor().temperature_c=18
    await emergency.evaluate(zone._monitor())
    assert emergency.armed and emergency.status=="waiting_for_boiler" and not sent
    clock[0]=1820
    await emergency.evaluate(zone._monitor())
    assert len(sent)==1 and sent[0]["temperature"]==20
