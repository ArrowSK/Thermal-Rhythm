"""Exercise the parallel heat-pump adapter with HA states and explicit evidence."""
from types import SimpleNamespace

import pytest

from custom_components.thermal_rhythm.failover import Failover
from custom_components.thermal_rhythm.resilience import Health


@pytest.fixture
def parallel_scope(hass, monkeypatch):
    options={"backup_heat_entity":"climate.ac", "backup_cool_entity":None,
        "parallel_heat_pump":True, "parallel_load_verified":True,
        "mains_power_entity":"binary_sensor.mains", "cool_activity_entity":"binary_sensor.cool",
        "heat_activity_entity":"binary_sensor.heat", "backup_heat_activity_entity":"binary_sensor.backup_heat",
        "space_heating_off_safe":True, "backup_heat_approved":True,
        "failover_policy":"automatic", "backup_heat_target_c":19.5,
        "failed_start_minutes":15, "protected_min_c":19.5, "protected_max_c":27,
        "pet_guard":True, "demand_tolerance_c":0.3}
    primary={"climate.boiler":frozenset(("heat",)),"climate.ac":frozenset(("cool",))}
    backup={"climate.ac":frozenset(("heat",))}
    health=SimpleNamespace(primary=primary,backups=backup,power_ready=True,
        status={"primary_heat":Health("failed","lockout"),"backup_heat":Health("normal","available")},
        value=lambda key,now: False)
    zone=SimpleNamespace(health=health,monitor_report=1000,monitor_source="sensor.room")
    scope=SimpleNamespace(o=options,zone=zone,hass=hass,ownership_conflict=lambda:False,
        capable=lambda roles:True,backups_reported_off=lambda:True,
        _season=lambda:("winter",True,True))
    monkeypatch.setattr("custom_components.thermal_rhythm.failover.live_dependencies",
        lambda hass,entities:{"references":[],"unavailable_indexes":[]})
    return Failover(scope)


def test_parallel_selection_requires_physical_cooling_evidence_and_armed_session(parallel_scope):
    fail=parallel_scope
    plan=SimpleNamespace(permits_write=True,target_c=22,reason="schedule")
    monitor=SimpleNamespace(temperature_c=18.5)
    assert fail.configuration_safe()
    assert fail.choose(plan,monitor,100,False) is None
    assert fail.phase=="manual_intervention"
    assert fail.choose(plan,monitor,100,True)=="heat"
    fail.health.value=lambda key,now:None
    assert fail.choose(plan,monitor,101,True) is None
    assert fail.phase=="waiting_for_cooling_confirmation"


def test_parallel_requires_distinct_role_and_capacity(parallel_scope):
    fail=parallel_scope
    fail.o["parallel_load_verified"]=False
    assert not fail.parallel
    assert not fail.configuration_safe()
    fail.o["parallel_load_verified"]=True
    fail.health.primary["climate.ac"]=frozenset(("heat","cool"))
    assert not fail.parallel
    assert not fail.configuration_safe()


def test_external_automation_is_blocked(parallel_scope,monkeypatch):
    fail=parallel_scope
    monkeypatch.setattr("custom_components.thermal_rhythm.failover.live_dependencies",
        lambda hass,entities:{"references":[{"entity_id":"climate.ac","consumer":"automation.cool"}],"unavailable_indexes":[]})
    fail.scope.hass.states.async_set("automation.cool","on")
    assert fail.competing_writer()
    fail.scope.hass.states.async_set("automation.cool","off")
    assert not fail.competing_writer()


def test_sustained_cold_requires_new_room_report_and_does_not_assert_boiler_failure(parallel_scope):
    fail=parallel_scope
    fail.health.status["primary_heat"]=Health("normal","available")
    plan=SimpleNamespace(permits_write=True,target_c=22,reason="schedule")
    monitor=SimpleNamespace(temperature_c=18.5)
    assert fail.choose(plan,monitor,100,True) is None
    assert fail.choose(plan,monitor,1001,True) is None
    fail.scope.zone.monitor_report=1001
    assert fail.choose(plan,monitor,1002,True)=="heat"
    assert fail.health.status["primary_heat"].state=="normal"


def test_backup_stops_being_eligible_if_cooling_feedback_is_lost(parallel_scope):
    fail=parallel_scope
    fail.selected="heat"
    assert fail.backup_safe(100)
    fail.health.value=lambda key,now:None
    assert not fail.backup_safe(101)


def test_fixed_heater_has_a_separate_explicitly_authorized_path(parallel_scope):
    fail=parallel_scope
    fail.o.update(control_mode="standalone",emergency_fixed_heater=True,
                  backup_heat_entity="climate.panel",parallel_heat_pump=False)
    fail.health.backups={"climate.panel":frozenset(("heat",))}
    assert fail.fixed_heater_parallel
    assert not fail.configured
    assert fail.primary_ready(100)
    fail.o["parallel_load_verified"]=False
    assert not fail.fixed_heater_parallel
    assert fail.configured


def test_backup_demand_respects_automatic_season_unless_protection_plan_authorized(parallel_scope):
    fail=parallel_scope
    fail.scope._season=lambda:("summer",True,True)
    monitor=SimpleNamespace(temperature_c=18.5)
    plan=SimpleNamespace(permits_write=True,target_c=22,reason="comfort_schedule")
    assert fail.requested("heat",plan,monitor) is None
    plan.reason="pet_protection_low"
    plan.target_c=19.5
    assert fail.requested("heat",plan,monitor)==19.5
