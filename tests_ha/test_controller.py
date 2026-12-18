"""Isolated adapter tests with real HA imports and fake states/services; no physical devices."""
import unittest
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from probatio import Invalid
from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.const import UnitOfTemperature
from custom_components.thermal_rhythm.controller import ZoneController
from custom_components.thermal_rhythm.config_flow import _options_schema, _temperature
from custom_components.thermal_rhythm.const import DEFAULTS, CONF_REFERENCE_C
from custom_components.thermal_rhythm.binary_sensor import TemperatureAlert

def climate(target=20, mode="heat", features=ClimateEntityFeature.TARGET_TEMPERATURE):
    return SimpleNamespace(state=mode, attributes={
        "temperature": target, "current_temperature": 20,
        "min_temp": 5, "max_temp": 30, "target_temp_step": 0.5,
        "supported_features": features,
    })

class AdapterTests(unittest.IsolatedAsyncioTestCase):
    def make(self, mode="observe", **options):
        states = {"climate.test": climate()}
        hass = SimpleNamespace(
            data={"thermal_rhythm_master":SimpleNamespace(enabled=True)},
            config=SimpleNamespace(units=SimpleNamespace(temperature_unit=UnitOfTemperature.CELSIUS)),
            states=SimpleNamespace(get=states.get),
            config_entries=SimpleNamespace(async_entries=lambda _: []),
            services=SimpleNamespace(async_call=AsyncMock()),
        )
        entry = SimpleNamespace(entry_id="test_entry", title="Test", data={"climate_entity":"climate.test", CONF_REFERENCE_C:22},
                                options={"control_mode":mode, **options})
        controller = ZoneController(hass, entry)
        controller.request = MagicMock()
        controller.incidents.submit = MagicMock()
        return controller, states, hass.services.async_call

    def test_ac_opt_in_preserves_existing_authorization_only_when_disabled(self):
        from custom_components.thermal_rhythm.restart import configuration_fingerprint
        options={"allow_heat_only_recovery":True}
        previous=configuration_fingerprint(options)
        self.assertEqual(previous,configuration_fingerprint({**options,"allow_heat_resume_after_ac_off":False}))
        self.assertNotEqual(previous,configuration_fingerprint({**options,"allow_heat_resume_after_ac_off":True}))

    async def test_saved_ac_conflict_outlasts_unavailable_legacy_controller(self):
        c,states,call,unit=self.coordinated_scope(compatibility_automation_entity="automation.legacy")
        c.entry.runtime_data=c
        c.restart.status="heat_only_cooling_conflict"
        c.restart.auto_requested=True
        await c._evaluate()
        states["automation.legacy"]=SimpleNamespace(state="off",attributes={})
        await c._evaluate()
        self.assertEqual(c.attrs["resilience_reason"],"heat_only_cooling_conflict")
        self.assertFalse(c.active_guard.armed)
        call.assert_not_awaited()

    async def test_observe_never_writes(self):
        c, states, call = self.make()
        self.assertFalse(c.arm())
        await c._evaluate()
        self.assertEqual(c.value,22)
        call.assert_not_awaited()

    async def test_household_status_reports_backup_without_claiming_heat(self):
        from custom_components.thermal_rhythm.sensor import HouseholdStatusSensor
        c,states,call=self.make("emergency_only")
        c.entry.runtime_data=c
        sensor=HouseholdStatusSensor(c.entry)
        for status,expected in (("waiting_for_boiler","Boiler unavailable — waiting for backup"),
                ("heat_attempt_unconfirmed","Backup requested — heating unconfirmed"),
                ("stop_attempt_unconfirmed","Backup shutdown requested — awaiting confirmation"),
                ("inputs_unknown","Backup needs attention")):
            c.attrs["emergency_backup_status"]=status
            self.assertEqual(sensor.native_value,expected)
        call.assert_not_awaited()

    async def test_household_status_distinguishes_permission_wait_and_blocked_demand(self):
        from custom_components.thermal_rhythm.sensor import HouseholdStatusSensor
        c,states,call,_=self.coordinated_scope()
        c.entry.runtime_data=c
        sensor=HouseholdStatusSensor(c.entry)
        c.coordinator.machine.armed=True
        for guard,expected in (("changeover_wait","Waiting for safe changeover"),
                               ("waiting_physical_shutdown","Waiting for shutdown confirmation"),
                               ("starting_cool","Cooling requested — awaiting acknowledgement")):
            c.coordinator.machine.status=guard
            c.attrs.update(reason="comfort_schedule",requested_hvac_mode="cool",failover_phase="normal")
            self.assertEqual(sensor.native_value,expected)
            self.assertTrue(sensor.extra_state_attributes["control_explanation"])
        c.coordinator.machine.status="maintaining_heat"
        c.attrs.update(reason="away",native_standby_policy="protected")
        self.assertEqual(sensor.native_value,"Standby · Away")
        self.assertEqual(sensor.extra_state_attributes["target_context"],"away")
        c.coordinator.machine.status="idle"
        c.attrs["hvac_decision_reason"]="protection_unserved_high"
        self.assertEqual(sensor.native_value,"Pet Guard — protection demand blocked")
        c.coordinator.machine.stop("ack_timeout")
        self.assertEqual(sensor.native_value,"Automatic control not active")
        self.assertFalse(sensor.extra_state_attributes["dispatch_permission"])
        self.assertIn("did not acknowledge",sensor.extra_state_attributes["control_explanation"])
        call.assert_not_awaited()

    async def test_household_context_does_not_confuse_permission_and_controller(self):
        from custom_components.thermal_rhythm.sensor import HouseholdStatusSensor
        c,states,call=self.make("emergency_only",compatibility_automation_entity="automation.ahc",
            room_temperature_entity="sensor.room")
        c.entry.runtime_data=c
        states["automation.ahc"]=SimpleNamespace(state="on",attributes={"friendly_name":"Advanced Heating Control"})
        states["sensor.room"]=self.room("21")
        sensor=HouseholdStatusSensor(c.entry)
        a=sensor.extra_state_attributes
        self.assertEqual(a["legacy_controller_state"],"on")
        self.assertEqual(a["legacy_controller_name"],"Advanced Heating Control")
        self.assertEqual(a["backup_permission_state"],"disabled")
        self.assertFalse(a["schedule_authorized"])
        c.emergency.armed=True
        self.assertEqual(sensor.extra_state_attributes["backup_permission_state"],"permitted")
        c.hass.data["thermal_rhythm_master"].enabled=False
        self.assertEqual(sensor.extra_state_attributes["backup_permission_state"],"blocked")
        states.pop("automation.ahc")
        self.assertEqual(sensor.extra_state_attributes["legacy_controller_state"],"unknown")
        call.assert_not_awaited()

    async def test_recovery_reports_qualification_and_native_off_without_writes(self):
        from custom_components.thermal_rhythm.sensor import HouseholdStatusSensor
        c,states,call,unit=self.coordinated_scope(heat_standby_policy="scheduled",
            pet_guard=True,presence_entities=["person.test"],presence_on_seconds=902)
        c.entry.runtime_data=c
        c.options["season_strategy"]="heating"
        states["person.test"]=SimpleNamespace(state="home")
        states["sensor.room"]=self.room("22.1")
        states["climate.test"]=unit("off",6)
        clock=[0]
        with patch("custom_components.thermal_rhythm.controller.monotonic",side_effect=lambda:clock[0]), \
             patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]):
            c.loaded_at=0
            await c._evaluate()
            self.assertFalse(c.active_guard.armed)
            self.assertEqual(c.attrs["reason"],"presence_unknown")
            self.assertEqual(c.attrs["presence_waits"],[{"input":"Household presence","seconds":902}])
            self.assertFalse(c.arm())
            self.assertIn("qualifying",c.last_arm_failure)
            self.assertEqual(c.native_continuity()[0]["reason"],"native_mode_not_enabled")
            self.assertIn("Attention",c.maintenance_notice())
            states["climate.test"]=unit("heat",22)
            self.assertEqual(c.native_continuity(),[])
            clock[0]=902
            await c._evaluate()
            self.assertFalse(c.active_guard.armed)
            self.assertEqual(c.attrs["presence_waits"],[])
            call.assert_not_awaited()
            self.assertTrue(c.arm())
            self.assertIsNone(c.last_arm_failure)
        call.assert_not_awaited()

    async def test_continuity_advisory_distinguishes_summer_and_observe(self):
        c,states,call,unit=self.coordinated_scope(pet_guard=True)
        c.options["season_strategy"]="cooling"
        states["climate.test"]=unit("off",6)
        states["climate.ac"]=unit("cool",28)
        self.assertEqual(c.native_continuity()[0]["role"],"cool")
        self.assertEqual(c.native_continuity()[0]["reason"],"native_target_outside_protection")
        states["climate.ac"]=unit("cool",25)
        self.assertEqual(c.native_continuity(),[])
        c.options["season_strategy"]="auto"
        c.weather_preference="unknown"
        states["climate.ac"]=unit("off",27)
        self.assertEqual({i["role"] for i in c.native_continuity()},{"heat","cool"})
        states["climate.test"]=unit("heat",22)
        self.assertEqual(c.native_continuity(),[])
        c.options["control_mode"]="observe"
        self.assertEqual(c.native_continuity(),[])
        self.assertEqual(c.maintenance_notice(),"")
        call.assert_not_awaited()

    async def test_household_next_schedule_point_is_informational(self):
        from zoneinfo import ZoneInfo
        c,states,call=self.make(rhythm_enabled=True,wake_time="07:35:00",
            wake_entity="input_datetime.wake",curve_points=[{"time":"08:30:00","heat":22,"cool":24,"transition_minutes":30}])
        states["input_datetime.wake"]=SimpleNamespace(state="2026-12-05 08:35:00")
        now=datetime(2026,12,5,8,45,tzinfo=ZoneInfo("Europe/Budapest"))
        stamp=c.manual.next_schedule_point(now)
        self.assertEqual(stamp,datetime(2026,12,5,9,30,tzinfo=now.tzinfo).timestamp())
        self.assertEqual(c.manual.next_schedule_targets(now,stamp),{"heat":22})
        c.options["comfort_temperature_entity"]="input_number.dynamic"
        self.assertEqual(c.manual.next_schedule_targets(now,stamp),{})
        c.options["comfort_temperature_entity"]=None
        states["input_datetime.wake"].state="unknown"
        self.assertIsNone(c.manual.next_schedule_point(now))
        call.assert_not_awaited()

    async def test_always_frost_ignores_presence_but_observe_never_writes(self):
        c,states,call=self.make(frost_always_enabled=True,frost_temperature_c=7,
            room_temperature_entity="sensor.room",presence_entities=["person.away"],season_entity="input_boolean.season")
        states["sensor.room"]=self.room("6")
        states["person.away"]=SimpleNamespace(state="not_home")
        states["input_boolean.season"]=SimpleNamespace(state="off")
        await c._evaluate()
        self.assertEqual(c.attrs["reason"],"frost_protection")
        self.assertEqual(c.value,7)
        self.assertFalse(c.active_guard.armed)
        call.assert_not_awaited()
        c.options["season_strategy"]="suspended"
        self.assertEqual(c._policy().reason,"frost_protection")
        self.assertFalse(c.active_guard.armed)
        call.assert_not_awaited()

    async def test_frost_respects_explicit_external_permission(self):
        c,states,call=self.make("standalone",frost_always_enabled=True,frost_temperature_c=7,
            room_temperature_entity="sensor.room",custom_enable_entity="input_boolean.enable")
        states["sensor.room"]=self.room("6")
        for value in ("off","unknown","unavailable"):
            with self.subTest(value=value):
                states["input_boolean.enable"]=SimpleNamespace(state=value)
                self.assertFalse(c.dispatch_permitted)
                self.assertFalse(c._policy().permits_write)
                self.assertEqual(c._policy().reason,"custom_condition_blocked")
                self.assertFalse(c.arm())
                await c._evaluate()
        states["input_boolean.enable"]=SimpleNamespace(state="on")
        self.assertTrue(c.dispatch_permitted)
        self.assertEqual(c._policy().reason,"frost_protection")
        # Revocation must also be visible at the final dispatch gate.
        states["input_boolean.enable"].state="off"
        self.assertFalse(c.dispatch_permitted)
        call.assert_not_awaited()

    async def test_always_frost_respects_explicit_suspend_switch(self):
        c,states,call=self.make("standalone",frost_always_enabled=True,frost_temperature_c=7,
            room_temperature_entity="sensor.room",hold_entity="input_boolean.pause")
        states["sensor.room"]=self.room("6")
        for value in ("on","unknown","unavailable"):
            states["input_boolean.pause"]=SimpleNamespace(state=value)
            self.assertFalse(c.dispatch_permitted)
            self.assertFalse(c._policy().permits_write)
            self.assertFalse(c.arm())
            await c._evaluate()
        states["input_boolean.pause"].state="off"
        self.assertTrue(c.dispatch_permitted)
        self.assertEqual(c._policy().reason,"frost_protection")
        call.assert_not_awaited()

    async def test_frost_requests_heat_in_summer_without_bypassing_equipment_guards(self):
        c,states,call=self.make(equipment_mode="combined",season_strategy="cooling",
            frost_always_enabled=True,frost_temperature_c=7,room_temperature_entity="sensor.room",
            additional_cooling_entities=["climate.ac"],activation_policy="outdoor",
            outdoor_temperature_entity="sensor.outdoor")
        states["sensor.room"]=self.room("6")
        states["climate.ac"]=climate(mode="off")
        c._refresh_monitor()
        plan=c._policy()
        advice,heat,cool,valid=c.coordinator.calculate(plan,c.monitor)
        self.assertEqual(plan.reason,"frost_protection")
        self.assertTrue(valid)
        self.assertEqual(advice.mode,"heat")
        self.assertFalse(c.active_guard.armed)
        call.assert_not_awaited()

    async def test_boiler_and_air_conditioner_use_their_own_temperature_steps(self):
        c,states,call=self.make(equipment_mode="combined",primary_step_c=0.5,
                                additional_cooling_entities=["climate.ac"])
        del states["climate.test"].attributes["target_temp_step"]
        states["climate.ac"]=climate(mode="off")
        states["climate.ac"].attributes["target_temp_step"]=1
        self.assertEqual(c.coordinator._target("climate.test",22.4,19,27).target,22.5)
        self.assertEqual(c.coordinator._target("climate.ac",24.4,19,27).target,24)
        self.assertEqual(c.coordinator._target("climate.ac",22.5,19,27).target,23)
        del states["climate.ac"].attributes["target_temp_step"]
        self.assertIsNone(c.coordinator._target("climate.ac",24.4,19,27).target)
        call.assert_not_awaited()

    async def test_additional_curve_point_drives_heating_and_cooling_in_observe(self):
        points=[{"time":"12:00","heat":21.0,"cool":25.0,"transition_minutes":60}]
        c, states, call = self.make(equipment_mode="combined",rhythm_enabled=True,curve_points=points,
                                    additional_cooling_entities=["climate.ac"])
        states["climate.ac"]=climate(mode="off")
        with patch("custom_components.thermal_rhythm.controller.dt_util.now",return_value=datetime(2026,12,2,12)), \
             patch("custom_components.thermal_rhythm.coordinated.dt_util.now",return_value=datetime(2026,12,2,12)):
            plan=c._policy()
            self.assertEqual(plan.target_c,21)
            self.assertEqual(c.coordinator._cool_target(plan),25)
        call.assert_not_awaited()

    async def test_continuous_weekly_rule_has_no_jump_and_does_not_write(self):
        points=[{"time":"16:00","heat":21.0,"cool":25.0,"transition_minutes":30}]
        rules=[{"days":[3],"time":"12:00:00","comfort":21.0}]
        c,states,call=self.make(rhythm_enabled=True,continuous_curve=True,curve_points=points,
                                weekly_adjustments=rules)
        with patch("custom_components.thermal_rhythm.controller.dt_util.now",return_value=datetime(2026,12,3,11,59,59)):
            before=c._policy().target_c
        with patch("custom_components.thermal_rhythm.controller.dt_util.now",return_value=datetime(2026,12,3,12)):
            boundary=c._policy().target_c
        self.assertAlmostEqual(before,boundary,places=4)
        call.assert_not_awaited()

    async def test_unknown_comfort_helper_reports_the_input_and_never_writes(self):
        c, states, call = self.make(comfort_temperature_entity="sensor.missing_comfort")
        await c._evaluate()
        self.assertEqual(c.attrs["reason"], "advanced_input_unknown")
        self.assertEqual(c.attrs["input_issues"], [{"input": "Comfort temperature", "entities": ["sensor.missing_comfort"]}])
        self.assertIsNone(c.value)
        call.assert_not_awaited()

    async def test_unknown_comfort_helper_with_valid_fallback_is_not_an_issue(self):
        c, states, call = self.make(comfort_temperature_entity="sensor.missing_comfort", dynamic_fallback=True)
        await c._evaluate()
        self.assertNotEqual(c.attrs["reason"], "advanced_input_unknown")
        self.assertEqual(c.attrs["input_issues"], [])
        call.assert_not_awaited()

    async def test_temperature_helper_accepts_ascii_celsius_unit(self):
        c, states, call = self.make(comfort_temperature_entity="input_number.comfort")
        states["input_number.comfort"] = SimpleNamespace(state="22.0", attributes={"unit_of_measurement":"C"})
        await c._evaluate()
        self.assertNotEqual(c.attrs["reason"], "advanced_input_unknown")
        self.assertEqual(c.value, 22)
        call.assert_not_awaited()

    async def test_temperature_helper_does_not_assume_missing_unit(self):
        c, states, call = self.make(comfort_temperature_entity="input_number.comfort")
        states["input_number.comfort"] = SimpleNamespace(state="22.0", attributes={})
        await c._evaluate()
        self.assertEqual(c.attrs["reason"], "advanced_input_unknown")
        call.assert_not_awaited()

    async def test_boiler_trim_real_guard_and_ack(self):
        c,states,call=self.make("standalone",modulating_boiler=True,room_temperature_entity="sensor.room")
        states["climate.test"]=climate(22)
        states["sensor.room"]=self.room("21")
        self.assertTrue(c.arm())
        for t in (0,60,120,180):
            with patch("custom_components.thermal_rhythm.controller.monotonic",return_value=t):
                states["sensor.room"]=self.room("21")
                await c._evaluate()
                if t<180:
                    call.assert_not_awaited()
        call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.test","temperature":22.5},blocking=True)
        self.assertEqual(c.attrs["comfort_targets"]["heat"]["climate.test"],22)
        states["climate.test"]=climate(22.5)
        with patch("custom_components.thermal_rhythm.controller.monotonic",return_value=210):
            await c._evaluate()
        self.assertTrue(c.guard.armed)
        c.pause_master()
        await c._evaluate()
        self.assertEqual(call.await_count,1)
        self.assertEqual(c.attrs["boiler_control"]["status"],"paused")

    async def test_boiler_combined_retains_heat_then_returns_to_protected(self):
        c,states,call,unit=self.coordinated_scope(modulating_boiler=True,heat_standby_policy="protected",pet_guard=True,protected_min_c=20)
        c.options["season_strategy"]="heating"
        states["climate.test"]=unit("heat",22)
        states["sensor.room"]=self.room("21")
        self.assertTrue(c.arm())
        for room in ("21","22.1","22.2"):
            states["sensor.room"]=self.room(room)
            await c._evaluate()
            call.assert_not_awaited()
        states["sensor.room"]=self.room("22.5")
        await c._evaluate()
        call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.test","temperature":20},blocking=True)
        self.assertEqual(c.attrs["boiler_control"]["status"],"standby")

    async def test_boiler_combined_correction_respects_grid_and_deadband(self):
        for cooling,expected in ((24,22),(25,22.5)):
            c,states,call,unit=self.coordinated_scope(modulating_boiler=True,cool_comfort_c=cooling,hvac_deadband_c=2)
            states["climate.test"]=unit("heat",22)
            states["sensor.room"]=self.room("21")
            self.assertTrue(c.arm())
            for t in (0,60,120,180):
                states["sensor.room"]=self.room("21")
                with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=t):
                    await c._evaluate()
            self.assertEqual(c.attrs["heating_targets"]["climate.test"],expected)
            self.assertEqual(c.attrs["comfort_targets"]["heat"]["climate.test"],22)
            self.assertEqual(call.await_count,int(expected!=22))

    async def test_boiler_frost_and_stale_sensor_do_not_use_trim(self):
        c,states,call=self.make("standalone",modulating_boiler=True,room_temperature_entity="sensor.room",
                                frost_always_enabled=True,frost_temperature_c=7)
        states["climate.test"]=climate(22)
        states["sensor.room"]=self.room("21")
        self.assertTrue(c.arm())
        states["sensor.room"]=self.room("5")
        await c._evaluate()
        self.assertEqual(c.attrs["reason"],"frost_protection")
        self.assertEqual(c.attrs["boiler_control"]["status"],"paused")
        call.assert_awaited_once_with("climate","set_temperature",{"entity_id":"climate.test","temperature":7},blocking=True)
        states["sensor.room"]=self.room("20",age=86400)
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        self.assertEqual(call.await_count,1)

    async def test_boiler_off_by_default_and_observe_never_writes(self):
        from custom_components.thermal_rhythm.restart import configuration_fingerprint
        self.assertEqual(configuration_fingerprint({}),configuration_fingerprint({"modulating_boiler":False}))
        self.assertNotEqual(configuration_fingerprint({}),configuration_fingerprint({"modulating_boiler":True}))
        c,states,call=self.make("observe",modulating_boiler=True,room_temperature_entity="sensor.room")
        states["sensor.room"]=self.room("21")
        await c._evaluate()
        call.assert_not_awaited()
        self.assertEqual(c.attrs["boiler_control"]["status"],"paused")

    async def test_explicit_arm_then_ack(self):
        c, states, call = self.make("standalone")
        await c._evaluate()
        call.assert_not_awaited()
        self.assertTrue(c.arm())
        await c._evaluate()
        call.assert_awaited_once_with("climate", "set_temperature",
            {"entity_id":"climate.test","temperature":22},blocking=True)
        states["climate.test"] = climate(22)
        await c._evaluate()
        self.assertTrue(c.guard.armed)
        self.assertEqual(call.await_count,1)
        c.disarm()
        await c._evaluate()
        self.assertEqual(call.await_count,1)

    async def test_external_change_disarms(self):
        c, states, call = self.make("standalone")
        self.assertTrue(c.arm())
        states["climate.test"] = climate(21)
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        self.assertEqual(c.guard.status,"external_change")
        call.assert_not_awaited()

    async def test_non_heat_or_dual_only(self):
        for state in (climate(mode="cool"),climate(mode="off"),
                      climate(features=ClimateEntityFeature.TARGET_TEMPERATURE_RANGE)):
            c, states, call = self.make("standalone")
            states["climate.test"] = state
            self.assertFalse(c.arm())
            await c._evaluate()
            call.assert_not_awaited()

    async def test_unknown_window_stops_control(self):
        c, states, call = self.make("standalone",window_entities=["binary_sensor.window"])
        states["binary_sensor.window"] = SimpleNamespace(state="off")
        self.assertTrue(c.arm())
        states.pop("binary_sensor.window")
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        call.assert_not_awaited()

    async def test_timeout_no_retry(self):
        c, states, call = self.make("standalone")
        self.assertTrue(c.arm())
        with patch("custom_components.thermal_rhythm.controller.monotonic",return_value=10):
            await c._evaluate()
        with patch("custom_components.thermal_rhythm.controller.monotonic",return_value=101):
            await c._evaluate()
        self.assertEqual(call.await_count,1)
        self.assertEqual(c.guard.status,"ack_timeout")

    async def test_failure_no_retry(self):
        c, states, call = self.make("standalone")
        self.assertTrue(c.arm())
        call.side_effect = RuntimeError("simulated failure")
        with self.assertLogs("custom_components.thermal_rhythm.controller",level="ERROR"):
            await c._evaluate()
        await c._evaluate()
        self.assertEqual(call.await_count,1)
        self.assertFalse(c.guard.armed)

    async def test_reload_new_instance_disarmed(self):
        c, _, _ = self.make("standalone")
        self.assertTrue(c.arm())
        new, _, call = self.make("standalone")
        await new._evaluate()
        call.assert_not_awaited()

    async def test_service_timeout(self):
        c, states, call = self.make("standalone")
        self.assertTrue(c.arm())
        call.side_effect = TimeoutError("simulated service timeout")
        with self.assertLogs("custom_components.thermal_rhythm.controller",level="ERROR"):
            await c._evaluate()
        self.assertFalse(c.guard.armed)
        await c._evaluate()
        self.assertEqual(call.await_count,1)

    def test_options_schema(self):
        schema = _options_schema({**DEFAULTS, CONF_REFERENCE_C:22})
        self.assertIsNotNone(schema)

    def test_temperature_selector_accepts_fractional_values(self):
        temperature = _temperature()
        self.assertEqual(temperature.config["step"], "any")
        self.assertEqual(temperature.config["mode"], "box")
        self.assertEqual(temperature(22.5), 22.5)
        self.assertEqual(temperature("19.5"), 19.5)
        for value in (4.9, 40.1):
            with self.assertRaises(Invalid):
                temperature(value)

    def room(self, value="22", age=0, unit="°C"):
        return SimpleNamespace(state=value, attributes={"device_class":"temperature","unit_of_measurement":unit},
            last_reported=datetime.now(timezone.utc)-timedelta(seconds=age))

    async def test_protected_away_and_window(self):
        c, states, call = self.make("standalone",pet_guard=True,protected_min_c=19.7,
            room_temperature_entity="sensor.room",presence_entities=["person.test"],window_entities=["binary_sensor.window"])
        states["sensor.room"]=self.room()
        states["person.test"]=SimpleNamespace(state="not_home")
        states["binary_sensor.window"]=SimpleNamespace(state="on")
        states["climate.test"]=climate(22)
        self.assertTrue(c.arm())
        await c._evaluate()
        self.assertEqual(c.value,20)
        self.assertEqual(c.attrs["reason"],"window_open")
        call.assert_awaited_once_with("climate","set_temperature",{"entity_id":"climate.test","temperature":20},blocking=True)

    async def test_guard_requires_independent_monitor(self):
        c, states, call = self.make("standalone",pet_guard=True)
        self.assertFalse(c.arm())
        await c._evaluate()
        self.assertEqual(c.monitor.status,"sensor_unavailable")
        call.assert_not_awaited()

    async def test_stale_monitor_disarms(self):
        c, states, call = self.make("standalone",pet_guard=True,room_temperature_entity="sensor.room",sensor_max_age_minutes=1)
        states["sensor.room"]=self.room()
        self.assertTrue(c.arm())
        states["sensor.room"]=self.room(age=120)
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        self.assertEqual(c.monitor.status,"sensor_stale")
        states["sensor.room"]=self.room()
        await c._evaluate()
        self.assertFalse(c.guard.armed)  # restored readings alone are not authorization
        call.assert_not_awaited()

    async def test_room_sensor_fallback_and_primary_recovery(self):
        c,states,call=self.make(pet_guard=True,room_temperature_entity="sensor.room",
            room_temperature_fallback_entity="sensor.backup",sensor_max_age_minutes=1)
        states["sensor.room"]=self.room("22")
        states["sensor.backup"]=self.room("21")
        await c._evaluate()
        self.assertEqual(c.monitor_source,"sensor.room")
        self.assertFalse(c.attrs["using_fallback_temperature"])
        states["sensor.room"]=self.room("22",age=120)
        await c._evaluate()
        self.assertEqual(c.monitor.temperature_c,21)
        self.assertEqual(c.monitor_source,"sensor.backup")
        self.assertTrue(c.attrs["using_fallback_temperature"])
        self.assertIsNotNone(c.monitor_report)
        states["sensor.room"]=self.room("22")
        await c._evaluate()
        self.assertEqual(c.monitor_source,"sensor.room")
        self.assertFalse(c.attrs["using_fallback_temperature"])
        states["sensor.room"]=self.room("unavailable")
        states["sensor.backup"]=self.room("20",age=120)
        await c._evaluate()
        self.assertIsNone(c.monitor_source)
        self.assertIsNone(c.monitor.temperature_c)
        self.assertFalse(c._monitor_allows_write(c.monitor))
        call.assert_not_awaited()

    async def test_sensor_change_between_evaluations_resets_ventilation_and_trend(self):
        c,states,call=self.make(pet_guard=True,room_temperature_entity="sensor.room",
            room_temperature_fallback_entity="sensor.backup")
        states["sensor.room"]=self.room("22")
        states["sensor.backup"]=self.room("20")
        c._refresh_monitor()
        old=c.ventilation_detector
        old.samples.append((1,22))
        c.health.tracker.trend["primary_heat"]=(0,22,1,"sensor.room")
        states["sensor.room"]=self.room("unavailable")
        c._monitor()  # a safety read can occur before the next evaluation
        c._refresh_monitor()
        self.assertEqual(c.monitor_source,"sensor.backup")
        self.assertIsNot(c.ventilation_detector,old)
        self.assertFalse(c.health.tracker.trend)
        call.assert_not_awaited()

    async def test_implausible_room_temperature_uses_valid_fallback(self):
        c,states,call=self.make(pet_guard=True,room_temperature_entity="sensor.room",
            room_temperature_fallback_entity="sensor.backup")
        states["sensor.room"]=self.room("85")
        states["sensor.backup"]=self.room("22")
        await c._evaluate()
        self.assertEqual(c.monitor_source,"sensor.backup")
        self.assertEqual(c.monitor.temperature_c,22)
        states["sensor.backup"]=self.room("-127")
        await c._evaluate()
        self.assertIsNone(c.monitor_source)
        self.assertIsNone(c.monitor.temperature_c)
        self.assertFalse(c._monitor_allows_write(c.monitor))
        call.assert_not_awaited()

    async def test_fallback_breach_remains_a_protection_alarm(self):
        c,states,call=self.make(pet_guard=True,room_temperature_entity="sensor.room",
            room_temperature_fallback_entity="sensor.backup")
        states["sensor.room"]=self.room("unavailable")
        states["sensor.backup"]=self.room("15")
        await c._evaluate()
        self.assertTrue(c.attrs["using_fallback_temperature"])
        self.assertEqual(c.monitor.status,"too_cold")
        call.assert_not_awaited()

    async def test_monitor_fahrenheit_and_alert(self):
        c, states, call = self.make(room_temperature_entity="sensor.room")
        states["sensor.room"]=self.room("82.4",unit="°F")
        await c._evaluate()
        self.assertAlmostEqual(c.monitor.temperature_c,28)
        self.assertTrue(c.monitor.high)
        call.assert_not_awaited()

    async def test_adaptive_wake_helper(self):
        c, states, call = self.make(rhythm_enabled=True,wake_entity="input_datetime.wake",rise_minutes=120)
        states["input_datetime.wake"]=SimpleNamespace(state="2026-12-02 09:00:00")
        with patch("custom_components.thermal_rhythm.controller.dt_util.now",return_value=datetime(2026,12,2,8)):
            await c._evaluate()
        self.assertEqual(c.value,21)
        self.assertEqual(c.attrs["reason"],"adaptive_rhythm")
        call.assert_not_awaited()
        states["input_datetime.wake"]=SimpleNamespace(state="unknown")
        await c._evaluate()
        self.assertIsNone(c.value)
        self.assertEqual(c.attrs["reason"],"rhythm_invalid")

    async def test_alarm_moves_heating_and_cooling_continuous_wake_anchor(self):
        points=[{"time":"01:00","heat":20,"cool":23,"transition_minutes":30},
                {"time":"12:00","heat":21,"cool":24,"transition_minutes":30}]
        c,states,call=self.make(equipment_mode="combined",rhythm_enabled=True,
            continuous_curve=True,curve_points=points,wake_entity="input_datetime.wake",
            sleep_temperature_c=20,cool_sleep_c=23,cool_comfort_c=25)
        states["input_datetime.wake"]=SimpleNamespace(state="2026-12-02 09:00:00")
        with patch("custom_components.thermal_rhythm.controller.dt_util.now",return_value=datetime(2026,12,2,9)), \
             patch("custom_components.thermal_rhythm.coordinated.dt_util.now",return_value=datetime(2026,12,2,9)):
            plan=c._policy()
            self.assertEqual(plan.target_c,22)
            self.assertEqual(c.coordinator._cool_target(plan),25)
        call.assert_not_awaited()

    async def test_native_alerts_and_notification_transitions(self):
        c, states, call = self.make(room_temperature_entity="sensor.room", temperature_notifications=True,
            incident_breach_seconds=0,incident_sensor_seconds=0,incident_recovery_seconds=0)
        c.entry.runtime_data = c
        c.incidents.store=SimpleNamespace(async_save=AsyncMock())
        c.incidents.storage_ok=True
        low = TemperatureAlert(c.entry,"low","low")
        high = TemperatureAlert(c.entry,"high","high")
        fault = TemperatureAlert(c.entry,"fault","fault")
        async def evaluate_incident():
            await c._evaluate()
            c.incidents.latest=(dict(c.attrs),c.monitor)
            await c.incidents.run()
        with patch("custom_components.thermal_rhythm.incident_adapter.persistent_notification.async_create") as create, patch("custom_components.thermal_rhythm.incident_adapter.persistent_notification.async_dismiss") as dismiss, patch.object(c.incidents,"quiet",return_value=False):
            states["sensor.room"] = self.room("18")
            await evaluate_incident()
            self.assertTrue(low.is_on)
            self.assertFalse(high.is_on)
            self.assertFalse(fault.is_on)
            await evaluate_incident()
            create.assert_called_once()
            states["sensor.room"] = self.room("22")
            await evaluate_incident()
            self.assertFalse(low.is_on)
            dismiss.assert_called_once()
            states.pop("sensor.room")
            await evaluate_incident()
            self.assertFalse(low.available)
            self.assertTrue(fault.is_on)
            self.assertEqual(create.call_count,2)
        call.assert_not_awaited()

    async def test_guard_impossible_device_grid_never_arms(self):
        c, states, call = self.make("standalone",pet_guard=True,room_temperature_entity="sensor.room",
            protected_min_c=19.7,protected_max_c=19.8)
        states["sensor.room"]=self.room()
        self.assertFalse(c.arm())
        await c._evaluate()
        self.assertIsNone(c.value)
        call.assert_not_awaited()

    async def test_paired_cooling_blocks_heating(self):
        c,states,call=self.make("standalone",cooling_peer_entity="climate.ac")
        states["climate.ac"]=climate(mode="cool")
        self.assertFalse(c.arm())
        states["climate.ac"]=climate(mode="off")
        self.assertTrue(c.arm())
        states["climate.ac"]=climate(mode="cool")
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        self.assertEqual(c.guard.status,"cooling_peer_not_confirmed_off")
        call.assert_not_awaited()

    async def test_inferred_ventilation_respects_pet_guard(self):
        c,states,call=self.make(pet_guard=True,thermal_window_detection=True,
            room_temperature_entity="sensor.room",outdoor_temperature_entity="sensor.outdoor")
        now=datetime.now(timezone.utc)
        for offset,temp in ((0,"22"),(60,"21.6"),(120,"21.1")):
            stamp=now+timedelta(seconds=offset)
            states["sensor.room"]=self.room(temp)
            states["sensor.room"].last_reported=stamp
            states["sensor.outdoor"]=self.room("3")
            states["sensor.outdoor"].last_reported=stamp
            with patch("custom_components.thermal_rhythm.controller.dt_util.utcnow",return_value=stamp):
                await c._evaluate()
        self.assertEqual(c.attrs["reason"],"suspected_ventilation")
        self.assertEqual(c.value,19.5)
        call.assert_not_awaited()

    def coordinated_scope(self, mode="standalone", **options):
        c,states,call=self.make(mode,equipment_mode="combined",season_strategy="year_round",
            additional_cooling_entities=["climate.ac"],room_temperature_entity="sensor.room",
            heat_activity_entity="binary_sensor.heat_active",cool_activity_entity="binary_sensor.cool_active",
            space_heating_off_safe=True,**options)
        def unit(mode,target):
            s=climate(target,mode)
            s.attributes["hvac_modes"]=["off","heat","cool"]
            return s
        states["climate.test"]=unit("off",22)
        states["climate.ac"]=unit("off",25)
        states["sensor.room"]=self.room("28")
        states["binary_sensor.heat_active"]=SimpleNamespace(state="off",last_reported=datetime.now(timezone.utc))
        states["binary_sensor.cool_active"]=SimpleNamespace(state="off",last_reported=datetime.now(timezone.utc))
        return c,states,call,unit

    async def test_restored_primary_blocks_cooling_when_reserve_unknown(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            failover_policy="automatic",pet_guard=True)
        states["sensor.room"]=self.room("22")
        states["climate.panel"]=SimpleNamespace(state="unavailable",attributes={})
        c.emergency.storage_ok=True
        c.emergency.store=SimpleNamespace(async_save=AsyncMock())
        with patch("custom_components.thermal_rhythm.failover.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}):
            self.assertTrue(c.arm(restoring=True))
            self.assertTrue(c.coordinator.machine.armed)
            self.assertFalse(c.emergency.armed)
            states["sensor.room"]=self.room("26")
            await c._evaluate()
        self.assertFalse(c.coordinator.machine.armed)
        self.assertEqual(c.coordinator.machine.status,"reserve_state_unknown")
        call.assert_not_awaited()

    async def test_restored_primary_can_heat_without_reserve(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            failover_policy="automatic",pet_guard=True)
        c.options["season_strategy"]="heating"
        states["sensor.room"]=self.room("20")
        states["climate.panel"]=SimpleNamespace(state="unavailable",attributes={})
        c.emergency.storage_ok=True
        c.emergency.store=SimpleNamespace(async_save=AsyncMock())
        clock=[0]
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]), \
             patch("custom_components.thermal_rhythm.failover.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}):
            self.assertTrue(c.arm(restoring=True))
            await c._evaluate()
            clock[0]=max(c.options["changeover_minutes"],c.options["compressor_off_minutes"])*60+1
            await c._evaluate()
        call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.test","hvac_mode":"heat","temperature":22},blocking=True)

    async def test_durable_journal_is_written_before_primary_command(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            failover_policy="automatic",pet_guard=True,resume_after_restart=True)
        states["sensor.room"]=self.room("22")
        states["climate.panel"]=unit("off",20)
        states["climate.panel"].attributes.update(hvac_modes=["off","heat"],min_temp=10,max_temp=45,target_temp_step=1)
        for key in ("climate.test","climate.ac"):
            states[key].last_reported=datetime.now(timezone.utc)
        c.emergency.storage_ok=True
        c.emergency.store=SimpleNamespace(async_save=AsyncMock())
        saves=[]
        async def save(record):
            saves.append(record)
        c.restart.store=SimpleNamespace(async_save=save)
        with patch("custom_components.thermal_rhythm.restart.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}), \
             patch("custom_components.thermal_rhythm.failover.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}):
            self.assertTrue(c.arm())
            await c.coordinator._call("climate","set_hvac_mode",{"entity_id":"climate.test","hvac_mode":"heat"})
        self.assertTrue(saves[0]["command_pending"])
        call.assert_awaited_once()
        self.assertTrue(c.restart.journal_pending)

    async def test_cooling_rechecks_reserve_after_journal_save(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            failover_policy="automatic",pet_guard=True,resume_after_restart=True)
        states["sensor.room"]=self.room("22")
        states["climate.panel"]=unit("off",20)
        states["climate.panel"].attributes.update(hvac_modes=["off","heat"],min_temp=10,max_temp=45,target_temp_step=1)
        for key in ("climate.test","climate.ac","climate.panel"):
            states[key].last_reported=datetime.now(timezone.utc)
        c.emergency.storage_ok=True
        c.emergency.store=SimpleNamespace(async_save=AsyncMock())
        async def save(record):
            states["climate.panel"]=SimpleNamespace(state="unavailable",attributes={})
        c.restart.store=SimpleNamespace(async_save=save)
        with patch("custom_components.thermal_rhythm.restart.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}), \
             patch("custom_components.thermal_rhythm.failover.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}):
            self.assertTrue(c.arm())
            await c.coordinator._call("climate","set_temperature",
                {"entity_id":"climate.ac","hvac_mode":"cool","temperature":25})
        self.assertEqual(c.coordinator.machine.status,"reserve_state_unknown")
        call.assert_not_awaited()

    async def test_durable_restart_records_consumer_enablement(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            failover_policy="automatic",pet_guard=True,resume_after_restart=True)
        report={"references":[{"entity_id":"climate.test","consumer":"automation.old_control"},
                              {"entity_id":"climate.test","consumer":"automation.safety_cap"}],"unavailable_indexes":[]}
        states["automation.old_control"]=SimpleNamespace(state="off")
        states["automation.safety_cap"]=SimpleNamespace(state="on")
        with patch("custom_components.thermal_rhythm.restart.live_dependencies",return_value=report):
            baseline=c.restart._dependencies()
            self.assertIn(["climate.test","automation.safety_cap","on"],baseline)
            states["automation.old_control"].state="on"
            self.assertNotEqual(c.restart._dependencies(),baseline)
        call.assert_not_awaited()

    async def test_fixed_backup_can_use_reported_states_without_activity_sensors(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            fixed_backup_reported_activity=True,failover_policy="automatic",pet_guard=True)
        c.options["heat_activity_entity"]=None
        c.options["cool_activity_entity"]=None
        states["sensor.room"]=self.room("19.4")
        states["climate.test"].last_reported=datetime.now(timezone.utc)
        states["climate.ac"].last_reported=datetime.now(timezone.utc)
        states["climate.ac"].attributes["assumed_state"]=True
        states["climate.panel"]=unit("off",20)
        states["climate.panel"].attributes.update(hvac_modes=["off","heat"],min_temp=10,max_temp=45,target_temp_step=1)
        c.emergency.storage_ok=True
        c.emergency.store=SimpleNamespace(async_save=AsyncMock())
        clock=[0]
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]), \
             patch("custom_components.thermal_rhythm.emergency_ir.monotonic",side_effect=lambda:clock[0]), \
             patch("custom_components.thermal_rhythm.failover.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}):
            self.assertTrue(c.arm())
            states["climate.test"].state="unavailable"
            await c._evaluate()
            clock[0]=899
            await c._evaluate()
            call.assert_not_awaited()
            clock[0]=900
            await c._evaluate()
            call.assert_awaited_once_with("climate","set_temperature",
                {"entity_id":"climate.panel","hvac_mode":"heat","temperature":20},blocking=True)

    async def test_reported_boiler_idle_is_usable_with_assumed_ir_off(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            fixed_backup_reported_activity=True,failover_policy="automatic",pet_guard=True)
        c.options["heat_activity_entity"]=None
        c.options["cool_activity_entity"]=None
        states["sensor.room"]=self.room("22")
        states["climate.test"]=unit("heat",22)
        states["climate.test"].attributes["hvac_action"]="idle"
        states["climate.test"].last_reported=datetime.now(timezone.utc)
        states["climate.ac"].last_reported=datetime.now(timezone.utc)
        states["climate.ac"].attributes["assumed_state"]=True
        states["climate.panel"]=unit("off",20)
        states["climate.panel"].attributes.update(hvac_modes=["off","heat"],min_temp=10,max_temp=45,target_temp_step=1)
        c.emergency.storage_ok=True
        with patch("custom_components.thermal_rhythm.failover.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}):
            self.assertTrue(c.arm())
        call.assert_not_awaited()

    async def test_reported_states_never_substitute_without_opt_in(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            failover_policy="automatic",pet_guard=True)
        c.options["heat_activity_entity"]=None
        c.options["cool_activity_entity"]=None
        states["sensor.room"]=self.room("22")
        states["climate.test"].last_reported=datetime.now(timezone.utc)
        states["climate.ac"].last_reported=datetime.now(timezone.utc)
        states["climate.panel"]=unit("off",20)
        states["climate.panel"].attributes.update(hvac_modes=["off","heat"],min_temp=10,max_temp=45,target_temp_step=1)
        c.emergency.storage_ok=True
        with patch("custom_components.thermal_rhythm.failover.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}):
            self.assertFalse(c.arm())
        call.assert_not_awaited()

    async def test_coordinated_observe(self):
        c,states,call,_=self.coordinated_scope("observe")
        self.assertFalse(c.arm())
        await c._evaluate()
        self.assertEqual(c.attrs["requested_hvac_mode"],"cool")
        self.assertEqual(c.attrs["cooling_targets"]["climate.ac"],25)
        call.assert_not_awaited()

    async def test_fixed_backup_runs_alongside_armed_primary_during_outage(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            failover_policy="automatic",pet_guard=True,failed_start_minutes=15)
        states["sensor.room"]=self.room("19.4")
        states["climate.panel"]=unit("off",20)
        states["climate.panel"].attributes.update(hvac_modes=["off","heat"],min_temp=10,max_temp=45,target_temp_step=1)
        c.emergency.storage_ok=True
        c.emergency.store=SimpleNamespace(async_save=AsyncMock())
        clock=[0]
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]), \
             patch("custom_components.thermal_rhythm.emergency_ir.monotonic",side_effect=lambda:clock[0]), \
             patch("custom_components.thermal_rhythm.failover.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}):
            self.assertTrue(c.arm())
            self.assertTrue(c.emergency.armed)
            states["climate.test"].state="unavailable"
            await c._evaluate()
            self.assertTrue(c.coordinator.machine.armed)
            clock[0]=899
            await c._evaluate()
            call.assert_not_awaited()
            clock[0]=900
            await c._evaluate()
            call.assert_awaited_once_with("climate","set_temperature",
                {"entity_id":"climate.panel","hvac_mode":"heat","temperature":20},blocking=True)

    async def test_fixed_backup_rounds_fractional_target_to_device_step(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            backup_heat_target_c=20.5,failover_policy="automatic",pet_guard=True,failed_start_minutes=15)
        states["sensor.room"]=self.room("19.4")
        states["climate.panel"]=unit("off",20)
        states["climate.panel"].attributes.update(hvac_modes=["off","heat"],min_temp=10,max_temp=45,target_temp_step=1)
        c.emergency.storage_ok=True
        c.emergency.store=SimpleNamespace(async_save=AsyncMock())
        clock=[0]
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]), \
             patch("custom_components.thermal_rhythm.emergency_ir.monotonic",side_effect=lambda:clock[0]), \
             patch("custom_components.thermal_rhythm.failover.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}):
            self.assertTrue(c.arm())
            states["climate.test"].state="unavailable"
            await c._evaluate()
            clock[0]=900
            await c._evaluate()
            call.assert_awaited_once_with("climate","set_temperature",
                {"entity_id":"climate.panel","hvac_mode":"heat","temperature":21},blocking=True)

    async def test_narrow_auto_schedule_coordinates_transition_without_changing_targets(self):
        c,states,call,_=self.coordinated_scope("observe")
        c.options.update(season_strategy="auto",pet_guard=True,protected_min_c=19.5,
            protected_max_c=27,cool_comfort_c=24,rhythm_enabled=False)
        c.weather_preference="transition"
        plan=SimpleNamespace(permits_write=True,target_c=23,reason="comfort_schedule")
        for temperature,expected in ((22,"heat"),(23.5,"idle"),(25,"cool"),(28,"cool"),(18,"heat")):
            monitor=SimpleNamespace(temperature_c=temperature)
            advice,heat,cool,valid=c.coordinator.calculate(plan,monitor)
            self.assertTrue(valid)
            self.assertEqual((heat,cool),({"climate.test":23},{"climate.ac":24}))
            self.assertEqual(advice.mode,expected)
        call.assert_not_awaited()

    async def test_overlapping_seasonal_targets_do_not_start_both_modes(self):
        c,states,call,_=self.coordinated_scope("observe")
        c.options.update(season_strategy="auto",pet_guard=True,protected_min_c=19.5,
            protected_max_c=27,cool_comfort_c=20,rhythm_enabled=False)
        plan=SimpleNamespace(permits_write=True,target_c=23,reason="comfort_schedule")
        for season,temp,expected in (("winter",22,"heat"),("summer",22,"cool"),
                                     ("transition",21,"idle"),("transition",19.8,"heat"),
                                     ("transition",24,"cool")):
            c.weather_preference=season
            c.coordinator.machine.demand_role="idle"
            advice,heat,cool,valid=c.coordinator.calculate(plan,SimpleNamespace(temperature_c=temp))
            self.assertTrue(valid)
            self.assertEqual(advice.mode,expected)
        call.assert_not_awaited()

    async def test_heating_start_threshold_uses_rounded_target_and_room_limit(self):
        c,states,call,_=self.coordinated_scope("observe",pet_guard=True)
        c.options.update(season_strategy="heating",demand_tolerance_c=0.3,
                         activation_policy="off")
        plan=SimpleNamespace(permits_write=True,target_c=21.45,reason="comfort_schedule")
        monitor=SimpleNamespace(temperature_c=21.3)
        _,targets,_,valid=c.coordinator.calculate(plan,monitor)
        self.assertTrue(valid)
        self.assertEqual(targets["climate.test"],21.5)
        self.assertAlmostEqual(c.coordinator.heat_start_threshold_c,21.2)
        c.options.update(activation_policy="room",activation_room_threshold_c=20.8)
        c.coordinator.calculate(plan,monitor)
        self.assertAlmostEqual(c.coordinator.heat_start_threshold_c,20.8)
        call.assert_not_awaited()

    async def test_native_standby_keeps_winter_heat_and_summer_cool(self):
        for season,role,entity,temp,target in (("heating","heat","climate.test","22.4",22),
                                             ("cooling","cool","climate.ac","24.6",25)):
            with self.subTest(season=season):
                c,states,call,unit=self.coordinated_scope(heat_standby_policy="scheduled",
                    cool_standby_policy="scheduled",pet_guard=True)
                c.options["season_strategy"]=season
                states["sensor.room"]=self.room(temp)
                states[entity]=unit(role,target)
                states[entity].attributes["hvac_action"]="idle"
                with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=0):
                    self.assertTrue(c.arm())
                    await c._evaluate()
                self.assertEqual(c.attrs["requested_hvac_mode"],role)
                self.assertEqual(c.attrs["temperature_demand_mode"],"idle")
                self.assertEqual(c.attrs["native_standby_policy"],"scheduled")
                self.assertTrue(c.active_guard.armed)
                call.assert_not_awaited()

    async def test_native_standby_updates_schedule_while_satisfied(self):
        c,states,call,unit=self.coordinated_scope(heat_standby_policy="scheduled",pet_guard=True)
        c.options["season_strategy"]="heating"
        states["climate.test"]=unit("heat",23)
        states["sensor.room"]=self.room("23")
        self.assertTrue(c.arm())
        await c._evaluate()
        call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.test","temperature":22},blocking=True)

    async def test_protected_native_standby_uses_rounded_pet_guard_boundary(self):
        for season,role,entity,temp,expected in (("heating","heat","climate.test","22.4",19.5),
                                                ("cooling","cool","climate.ac","24.6",27)):
            with self.subTest(role=role):
                c,states,call,unit=self.coordinated_scope(heat_standby_policy="protected",
                    cool_standby_policy="protected",pet_guard=True)
                c.options["season_strategy"]=season
                states["sensor.room"]=self.room(temp)
                states[entity]=unit(role,22 if role=="heat" else 25)
                self.assertTrue(c.arm())
                await c._evaluate()
                call.assert_awaited_once_with("climate","set_temperature",
                    {"entity_id":entity,"temperature":expected},blocking=True)
                self.assertEqual(c.attrs["comfort_targets"][role][entity],22 if role=="heat" else 25)

    async def test_native_standby_preserves_demand_hysteresis_after_ack(self):
        c,states,call,unit=self.coordinated_scope(heat_standby_policy="protected",pet_guard=True)
        c.options["season_strategy"]="heating"
        states["climate.test"]=unit("heat",22)
        states["sensor.room"]=self.room("22.4")
        clock=[0]
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]):
            self.assertTrue(c.arm())
            await c._evaluate()
            call.assert_awaited_once_with("climate","set_temperature",
                {"entity_id":"climate.test","temperature":19.5},blocking=True)
            states["climate.test"]=unit("heat",19.5)
            states["sensor.room"]=self.room("21.9")
            clock[0]=60
            await c._evaluate()
            self.assertEqual(c.coordinator.machine.demand_role,"idle")
            self.assertEqual(c.coordinator.machine.desired_role,"heat")
            self.assertEqual(call.await_count,1)
            states["sensor.room"]=self.room("21.6")
            clock[0]=120
            await c._evaluate()
            self.assertEqual(call.await_count,2)
            self.assertEqual(call.await_args.args,("climate","set_temperature",
                {"entity_id":"climate.test","temperature":22}))

    async def test_native_standby_from_off_respects_dwell_and_remeha_split_start(self):
        c,states,call,unit=self.coordinated_scope(heat_standby_policy="scheduled",pet_guard=True)
        c.options["season_strategy"]="heating"
        states["sensor.room"]=self.room("22.4")
        states["climate.test"]=unit("off",None)
        registry=SimpleNamespace(async_get=lambda entity:SimpleNamespace(platform="remeha_home"))
        clock=[0]
        with patch("custom_components.thermal_rhythm.coordinated.er",SimpleNamespace(async_get=lambda _:registry)), \
             patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]):
            self.assertTrue(c.arm())
            await c._evaluate()
            clock[0]=299
            await c._evaluate()
            call.assert_not_awaited()
            clock[0]=300
            await c._evaluate()
            call.assert_awaited_once_with("climate","set_hvac_mode",
                {"entity_id":"climate.test","hvac_mode":"heat"},blocking=True)
            states["climate.test"]=unit("heat",6)
            clock[0]=330
            await c._evaluate()
            self.assertEqual(call.await_count,1)
            clock[0]=360
            await c._evaluate()
            self.assertEqual(call.await_count,2)
            self.assertEqual(call.await_args.args,("climate","set_temperature",
                {"entity_id":"climate.test","temperature":22}))
            states["climate.test"]=unit("heat",22)
            clock[0]=390
            await c._evaluate()
            self.assertTrue(c.active_guard.armed)
            self.assertIsNone(c.active_guard.pending)
            self.assertEqual(c.attrs["temperature_demand_mode"],"idle")
            self.assertEqual(call.await_count,2)

    async def test_native_standby_keeps_break_before_make_for_protection(self):
        c,states,call,unit=self.coordinated_scope(heat_standby_policy="scheduled",
            cool_standby_policy="scheduled",pet_guard=True,pet_guard_cross_season=True)
        c.options["season_strategy"]="heating"
        states["climate.test"]=unit("heat",22)
        states["sensor.room"]=self.room("22.4")
        clock=[0]
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]):
            self.assertTrue(c.arm())
            await c._evaluate()
            call.assert_not_awaited()
            states["sensor.room"]=self.room("28")
            clock[0]=10
            await c._evaluate()
            call.assert_awaited_once_with("climate","set_hvac_mode",
                {"entity_id":"climate.test","hvac_mode":"off"},blocking=True)
            states["climate.test"]=unit("off",None)
            clock[0]=40
            await c._evaluate()
            self.assertEqual(call.await_count,1)
            clock[0]=339
            await c._evaluate()
            self.assertEqual(call.await_count,1)
            clock[0]=340
            await c._evaluate()
            self.assertEqual(call.await_count,2)
            self.assertEqual(call.await_args.args,("climate","set_temperature",
                {"entity_id":"climate.ac","temperature":27,"hvac_mode":"cool"}))

    async def test_native_standby_never_writes_in_observe_or_after_master_pause(self):
        for mode in ("observe","standalone"):
            c,states,call,unit=self.coordinated_scope(mode,heat_standby_policy="scheduled")
            c.options["season_strategy"]="heating"
            states["sensor.room"]=self.room("22.4")
            states["climate.test"]=unit("heat",23)
            if mode=="standalone":
                self.assertTrue(c.arm())
                c.hass.data["thermal_rhythm_master"].enabled=False
            await c._evaluate()
            call.assert_not_awaited()

    async def test_native_standby_respects_activation_and_window_shutdown(self):
        c,states,call,unit=self.coordinated_scope("observe",heat_standby_policy="scheduled",
            activation_policy="room",activation_room_threshold_c=18)
        c.options["season_strategy"]="heating"
        monitor=SimpleNamespace(temperature_c=22.4)
        plan=SimpleNamespace(target_c=22,permits_write=True,reason="comfort_schedule")
        advice,_,_,valid=c.coordinator.calculate(plan,monitor)
        self.assertTrue(valid)
        self.assertEqual(advice.reason,"room_activation_threshold")
        c.options["activation_policy"]="off"
        plan.reason="window_open"
        advice,_,_,valid=c.coordinator.calculate(plan,monitor)
        self.assertTrue(valid)
        self.assertEqual((advice.mode,advice.reason),("idle","ventilation"))
        call.assert_not_awaited()

    async def test_winter_suppresses_ordinary_cooling_but_allows_high_protection(self):
        c,states,call,_=self.coordinated_scope("observe")
        c.options.update(season_strategy="auto",outdoor_temperature_entity="sensor.outdoor",
            pet_guard=True,protected_min_c=19.5,protected_max_c=27,rhythm_enabled=False)
        states["sensor.outdoor"]=self.room("-2")
        states["sensor.room"]=self.room("25.5")
        await c._evaluate()
        self.assertEqual(c.attrs["weather_season_preference"],"winter")
        self.assertNotEqual(c.attrs["requested_hvac_mode"],"cool")
        states["sensor.room"]=self.room("28")
        await c._evaluate()
        self.assertEqual(c.attrs["requested_hvac_mode"],"idle")
        self.assertEqual(c.attrs["hvac_decision_reason"],"protection_unserved_high")
        c.options["pet_guard_cross_season"]=True
        await c._evaluate()
        self.assertEqual(c.attrs["requested_hvac_mode"],"cool")
        self.assertEqual(c.attrs["hvac_decision_reason"],"protected_high")
        self.assertEqual(c.attrs["cooling_targets"]["climate.ac"],27)
        call.assert_not_awaited()

    async def test_summer_cools_normally_and_heats_only_for_low_protection(self):
        c,states,call,_=self.coordinated_scope("observe")
        c.options.update(season_strategy="auto",outdoor_temperature_entity="sensor.outdoor",
            pet_guard=True,protected_min_c=19.5,protected_max_c=27,cool_comfort_c=20,rhythm_enabled=False)
        states["sensor.outdoor"]=self.room("30")
        states["sensor.room"]=self.room("22")
        await c._evaluate()
        self.assertEqual(c.attrs["weather_season_preference"],"summer")
        self.assertEqual(c.attrs["requested_hvac_mode"],"cool")
        states["sensor.room"]=self.room("19")
        await c._evaluate()
        self.assertEqual(c.attrs["requested_hvac_mode"],"idle")
        self.assertEqual(c.attrs["hvac_decision_reason"],"protection_unserved_low")
        c.options["pet_guard_cross_season"]=True
        await c._evaluate()
        self.assertEqual(c.attrs["requested_hvac_mode"],"heat")
        self.assertEqual(c.attrs["hvac_decision_reason"],"protected_low")
        self.assertEqual(c.attrs["heating_targets"]["climate.test"],19.5)
        call.assert_not_awaited()

    async def test_explicit_cross_season_pet_guard_only_on_breach(self):
        c,states,call,_=self.coordinated_scope("observe",pet_guard=True,pet_guard_cross_season=True)
        c.options.update(season_strategy="cooling",cool_comfort_c=24)
        for temp,reason,mode in ((18.5,"pet_protection_low","heat"),(22,"comfort_schedule","idle")):
            states["sensor.room"]=self.room(str(temp))
            await c._evaluate()
            if temp<19.5:
                self.assertEqual(c.attrs["reason"],reason)
            else:
                self.assertNotIn(c.attrs["reason"],("pet_protection_low","pet_protection_high"))
            self.assertEqual(c.attrs["requested_hvac_mode"],mode)
        c.options["season_strategy"]="heating"
        states["sensor.room"]=self.room("28")
        await c._evaluate()
        self.assertEqual(c.attrs["reason"],"pet_protection_high")
        self.assertEqual(c.attrs["requested_hvac_mode"],"cool")
        self.assertEqual(c.attrs["cooling_targets"]["climate.ac"],27)
        c.options["pet_guard_cross_season"]=False
        await c._evaluate()
        self.assertNotEqual(c.attrs["requested_hvac_mode"],"cool")
        call.assert_not_awaited()

    async def test_cross_season_pet_guard_does_not_override_explicit_pause(self):
        c,states,call,_=self.coordinated_scope("observe",pet_guard=True,pet_guard_cross_season=True,
            hold_entity="input_boolean.pause",presence_entities=["person.test"])
        c.options["season_strategy"]="cooling"
        states["sensor.room"]=self.room("18.5")
        states["person.test"]=SimpleNamespace(state="unknown")
        states["input_boolean.pause"]=SimpleNamespace(state="on")
        self.assertFalse(c._policy().permits_write)
        states["input_boolean.pause"].state="off"
        self.assertEqual(c._policy().reason,"pet_protection_low")
        states["person.test"].state="not_home"
        self.assertEqual(c._policy().reason,"pet_protection_low")
        self.assertIs(c.inputs.household_home,False)
        c.options["season_strategy"]="suspended"
        self.assertFalse(c._policy().permits_write)
        call.assert_not_awaited()

    async def test_remeha_off_to_heat_uses_two_acknowledged_commands(self):
        c,states,call,unit=self.coordinated_scope()
        states["sensor.room"]=self.room("20")
        states["climate.test"]=unit("off",None)
        states["climate.test"].attributes["hvac_action"]="off"
        registry=SimpleNamespace(async_get=lambda entity:SimpleNamespace(
            platform="remeha_home" if entity=="climate.test" else "smartir"))
        clock=[0]
        async def service(domain,action,data,blocking=True):
            # Reproduce the incompatible provider: set_temperature is ignored
            # while OFF, even when the payload also contains hvac_mode.
            if action=="set_hvac_mode":
                states["climate.test"]=unit("heat",6)
                states["climate.test"].attributes["hvac_action"]="idle"
            elif action=="set_temperature" and states["climate.test"].state=="heat":
                states["climate.test"].attributes["temperature"]=data["temperature"]
        call.side_effect=service
        with patch("custom_components.thermal_rhythm.coordinated.er",SimpleNamespace(async_get=lambda _:registry)), \
             patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]):
            self.assertTrue(c.arm())
            await c._evaluate()
            clock[0]=300
            await c._evaluate()
            call.assert_awaited_once_with("climate","set_hvac_mode",{"entity_id":"climate.test","hvac_mode":"heat"},blocking=True)
            clock[0]=330
            await c._evaluate()
            self.assertTrue(c.coordinator.machine.pending.mode_only)
            self.assertEqual(call.await_count,1)
            clock[0]=360
            await c._evaluate()
            self.assertEqual(call.await_count,2)
            self.assertEqual(call.await_args.args,("climate","set_temperature",{"entity_id":"climate.test","temperature":22}))
            clock[0]=390
            await c._evaluate()
            self.assertTrue(c.active_guard.armed)
            self.assertIsNone(c.active_guard.pending)
            self.assertEqual(call.await_count,2)

    async def test_remeha_split_start_in_reported_activity_fixed_reserve_scope(self):
        c,states,call,unit=self.coordinated_scope(backup_heat_entity="climate.panel",
            emergency_fixed_heater=True,backup_heat_approved=True,parallel_load_verified=True,
            fixed_backup_reported_activity=True,failover_policy="automatic",pet_guard=True,
            reference_temperature_c=23)
        c.options["heat_activity_entity"]=None
        c.options["cool_activity_entity"]=None
        states["sensor.room"]=self.room("22.1")
        states["climate.test"]=unit("off",None)
        states["climate.test"].attributes["hvac_action"]="off"
        states["climate.test"].last_reported=datetime.now(timezone.utc)
        states["climate.ac"].attributes["assumed_state"]=True
        states["climate.ac"].last_reported=datetime.now(timezone.utc)
        states["climate.panel"]=unit("off",20)
        states["climate.panel"].attributes.update(hvac_modes=["off","heat"],min_temp=10,max_temp=45,target_temp_step=1)
        c.emergency.storage_ok=True
        c.emergency.store=SimpleNamespace(async_save=AsyncMock())
        registry=SimpleNamespace(async_get=lambda entity:SimpleNamespace(
            platform="remeha_home" if entity=="climate.test" else "smartir"))
        clock=[0]
        with patch("custom_components.thermal_rhythm.coordinated.er",SimpleNamespace(async_get=lambda _:registry)), \
             patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]), \
             patch("custom_components.thermal_rhythm.emergency_ir.monotonic",side_effect=lambda:clock[0]), \
             patch("custom_components.thermal_rhythm.failover.live_dependencies",return_value={"references":[],"unavailable_indexes":[]}):
            self.assertTrue(c.arm())
            self.assertTrue(c.emergency.armed)
            await c._evaluate()
            clock[0]=300
            await c._evaluate()
            call.assert_awaited_once_with("climate","set_hvac_mode",{"entity_id":"climate.test","hvac_mode":"heat"},blocking=True)
            states["climate.test"]=unit("heat",6)
            states["climate.test"].attributes["hvac_action"]="idle"
            states["climate.test"].last_reported=datetime.now(timezone.utc)
            clock[0]=330
            await c._evaluate()
            self.assertTrue(c.active_guard.pending.mode_only)
            self.assertEqual(call.await_count,1)
            clock[0]=360
            await c._evaluate()
            self.assertEqual(call.await_count,2)
            self.assertEqual(call.await_args.args,("climate","set_temperature",{"entity_id":"climate.test","temperature":23}))
            states["climate.test"].attributes.update(temperature=23,hvac_action="heating")
            states["climate.test"].last_reported=datetime.now(timezone.utc)
            clock[0]=390
            await c._evaluate()
            self.assertTrue(c.active_guard.armed)
            self.assertIsNone(c.active_guard.pending)
            self.assertTrue(c.emergency.armed)
            self.assertEqual(call.await_count,2)
            self.assertEqual(states["climate.panel"].state,"off")
            self.assertEqual(states["climate.ac"].state,"off")

    async def test_separate_start_selects_registry_platform_and_off_heat_only(self):
        c,states,call,unit=self.coordinated_scope()
        registry=SimpleNamespace(async_get=lambda entity:SimpleNamespace(platform="smartir"))
        with patch("custom_components.thermal_rhythm.coordinated.er",SimpleNamespace(async_get=lambda _:registry)):
            self.assertEqual(c.coordinator.separate_heat_starts(c.coordinator.states(),"heat"),())
            self.assertEqual(c.coordinator.separate_heat_starts(c.coordinator.states(),"cool"),())
        registry.async_get=lambda entity:SimpleNamespace(platform="remeha_home")
        with patch("custom_components.thermal_rhythm.coordinated.er",SimpleNamespace(async_get=lambda _:registry)):
            self.assertEqual(c.coordinator.separate_heat_starts(c.coordinator.states(),"heat"),("climate.test",))
            states["climate.test"]=unit("heat",22)
            self.assertEqual(c.coordinator.separate_heat_starts(c.coordinator.states(),"heat"),())
        call.assert_not_awaited()

    async def test_remeha_mode_ack_does_not_override_global_pause(self):
        c,states,call,unit=self.coordinated_scope()
        states["sensor.room"]=self.room("20")
        registry=SimpleNamespace(async_get=lambda entity:SimpleNamespace(platform="remeha_home"))
        clock=[0]
        with patch("custom_components.thermal_rhythm.coordinated.er",SimpleNamespace(async_get=lambda _:registry)), \
             patch("custom_components.thermal_rhythm.coordinated.monotonic",side_effect=lambda:clock[0]):
            self.assertTrue(c.arm())
            await c._evaluate()
            clock[0]=300
            await c._evaluate()
            call.assert_awaited_once_with("climate","set_hvac_mode",{"entity_id":"climate.test","hvac_mode":"heat"},blocking=True)
            states["climate.test"]=unit("heat",6)
            c.hass.data["thermal_rhythm_master"].enabled=False
            clock[0]=360
            await c._evaluate()
            self.assertEqual(call.await_count,1)
            self.assertFalse(c.active_guard.armed)

    async def test_coordinated_start_and_manual_conflict(self):
        c,states,call,unit=self.coordinated_scope()
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=0):
            self.assertTrue(c.arm())
            await c._evaluate()
        call.assert_not_awaited()
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=300):
            await c._evaluate()
        call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.ac","temperature":25,"hvac_mode":"cool"},blocking=True)
        states["climate.ac"]=unit("cool",25)
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=330):
            await c._evaluate()
        states["climate.test"]=unit("heat",22)
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=360):
            await c._evaluate()
        self.assertFalse(c.active_guard.armed)
        self.assertEqual(call.await_count,1)

    async def test_scope_refuses_missing_physical_proof(self):
        c,states,call,_=self.coordinated_scope()
        states.pop("binary_sensor.cool_active")
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()

    async def test_scope_protected_deadband(self):
        c,states,call,_=self.coordinated_scope(pet_guard=True,protected_min_c=23,protected_max_c=24)
        self.assertFalse(c.arm())
        await c._evaluate()
        self.assertFalse(c.attrs["scope_valid"])
        call.assert_not_awaited()

    async def test_native_preset_and_discrete_script_once(self):
        c,states,call,unit=self.coordinated_scope(profile_device="climate.ac",profile_preset="eco",
            profile_script="script.smart_saver",profile_script_verified=True)
        states["climate.ac"]=unit("cool",25)
        states["climate.ac"].attributes.update({"supported_features":ClimateEntityFeature.TARGET_TEMPERATURE|ClimateEntityFeature.PRESET_MODE,"preset_modes":["eco"],"preset_mode":"none"})
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=0):
            self.assertTrue(c.arm())
            await c._evaluate()
        call.assert_awaited_once_with("climate","set_preset_mode",{"entity_id":"climate.ac","preset_mode":"eco"},blocking=True)
        states["climate.ac"].attributes["preset_mode"]="eco"
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=30):
            await c._evaluate()
        self.assertEqual(call.await_count,2)
        self.assertEqual(call.await_args.args,("script","smart_saver",{}))
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=60):
            await c._evaluate()
        self.assertEqual(call.await_count,2)

    async def test_duplicate_scope_ownership(self):
        c,states,call,_=self.coordinated_scope()
        c.hass.config_entries=SimpleNamespace(async_entries=lambda _: [
            SimpleNamespace(entry_id="another",data={"climate_entity":"climate.ac"},options={"control_mode":"standalone"})
        ])
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()

    async def test_legacy_peer_reserved_against_independent_cooling(self):
        c,states,call,_=self.coordinated_scope()
        c.hass.config_entries=SimpleNamespace(async_entries=lambda _: [
            SimpleNamespace(entry_id="legacy",data={"climate_entity":"climate.other_heat"},
                options={"control_mode":"standalone","cooling_peer_entity":"climate.ac"})
        ])
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()

    def resilient_scope(self,mode="standalone",**options):
        config=dict(backup_heat_entity="climate.fixed_backup",backup_heat_approved=True,
            backup_heat_activity_entity="binary_sensor.backup_active",mains_power_entity="binary_sensor.mains",
            backup_transfer_entity="binary_sensor.transfer",transfer_interlock_verified=True,
            heat_fault_entity="binary_sensor.boiler_fault",primary_recovery_entity="binary_sensor.recovered",
            failover_policy="automatic",restoration_grace_minutes=1,fault_grace_minutes=1,
            resilience_notifications=False)
        config.update(options)
        c,states,call,unit=self.coordinated_scope(mode,**config)
        states["climate.fixed_backup"]=unit("off",19.5)
        states["sensor.room"]=self.room("18")
        for key in ("backup_active","mains","transfer","boiler_fault","recovered"):
            states["binary_sensor."+key]=SimpleNamespace(state="on" if key=="mains" else "off",last_reported=datetime.now(timezone.utc))
        return c,states,call,unit

    async def resilient_tick(self,c,states,at):
        # Keep independent physical reports fresh; a test can remove one explicitly.
        stamp=datetime.now(timezone.utc)
        for key,state in states.items():
            if key.startswith("binary_sensor.") or key=="sensor.room":
                state.last_reported=stamp
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=at):
            await c._evaluate()

    async def resilient_arm(self,c,states,at):
        await self.resilient_tick(c,states,at)
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=at):
            return c.arm()

    async def test_resilience_observe_never_acts(self):
        c,states,call,_=self.resilient_scope("observe")
        states["binary_sensor.boiler_fault"].state="on"
        states["binary_sensor.transfer"].state="on"
        await self.resilient_tick(c,states,0)
        await self.resilient_tick(c,states,61)
        self.assertFalse(c.arm())
        self.assertEqual(c.attrs["equipment_health"]["primary_heat"]["state"],"failed")
        call.assert_not_awaited()

    async def test_automatic_backup_waits_for_isolation_and_dwell(self):
        c,states,call,unit=self.resilient_scope()
        states["climate.test"]=unit("heat",22)
        await self.resilient_tick(c,states,0)
        self.assertTrue(await self.resilient_arm(c,states,61))
        states["climate.test"]=SimpleNamespace(state="unavailable",attributes={})
        await self.resilient_tick(c,states,70)
        await self.resilient_tick(c,states,131)
        self.assertTrue(c.active_guard.armed)
        self.assertEqual(c.attrs["failover_phase"],"waiting_for_confirmation")
        call.assert_not_awaited()
        states["binary_sensor.transfer"].state="on"
        await self.resilient_tick(c,states,160)
        self.assertEqual(c.attrs["selected_backup"],"heat")
        call.assert_not_awaited()
        await self.resilient_tick(c,states,460)
        call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.fixed_backup","temperature":19.5,"hvac_mode":"heat"},blocking=True)
        states["climate.fixed_backup"]=unit("heat",19.5)
        await self.resilient_tick(c,states,490)
        states["binary_sensor.transfer"].state="off"
        await self.resilient_tick(c,states,520)
        self.assertFalse(c.active_guard.armed)
        self.assertEqual(c.attrs["failover_phase"],"transfer_lost")
        self.assertEqual(call.await_count,1)

    async def test_power_outage_while_ha_running(self):
        c,states,call,unit=self.resilient_scope()
        states["climate.test"]=unit("heat",22)
        await self.resilient_tick(c,states,0)
        self.assertTrue(await self.resilient_arm(c,states,61))
        states["binary_sensor.mains"].state="off"
        states["climate.test"]=SimpleNamespace(state="unavailable",attributes={})
        await self.resilient_tick(c,states,70)
        self.assertTrue(c.active_guard.armed)
        states["binary_sensor.mains"].state="on"
        states["binary_sensor.transfer"].state="on"
        states["binary_sensor.boiler_fault"].state="on"
        await self.resilient_tick(c,states,100)
        self.assertEqual(c.attrs["power_status"],"startup_grace")
        call.assert_not_awaited()
        await self.resilient_tick(c,states,161)
        self.assertEqual(c.attrs["selected_backup"],"heat")
        await self.resilient_tick(c,states,461)
        self.assertEqual(call.await_args.args[2]["entity_id"],"climate.fixed_backup")

    async def test_no_backup_without_approval_or_physical_off(self):
        c,states,call,unit=self.resilient_scope(failover_policy="manual")
        states["climate.test"]=unit("heat",22)
        await self.resilient_tick(c,states,0)
        self.assertTrue(await self.resilient_arm(c,states,61))
        states["binary_sensor.boiler_fault"].state="on"
        states["binary_sensor.transfer"].state="on"
        await self.resilient_tick(c,states,70)
        self.assertEqual(c.attrs["failover_phase"],"approval_required")
        self.assertTrue(c.coordinator.failover.approve("heat",70))
        states["binary_sensor.heat_active"].state="on"
        await self.resilient_tick(c,states,80)
        self.assertEqual(c.attrs["failover_phase"],"waiting_for_confirmation")
        call.assert_not_awaited()
        states["binary_sensor.heat_active"].state="off"
        await self.resilient_tick(c,states,90)
        self.assertEqual(c.attrs["selected_backup"],"heat")
        call.assert_not_awaited()

    async def test_unapproved_backup_and_restart(self):
        c,states,call,_=self.resilient_scope(backup_heat_approved=False)
        states["binary_sensor.boiler_fault"].state="on"
        states["binary_sensor.transfer"].state="on"
        await self.resilient_tick(c,states,0)
        self.assertFalse(await self.resilient_arm(c,states,61))
        call.assert_not_awaited()
        new,states2,call2,_=self.resilient_scope()
        states2["binary_sensor.boiler_fault"].state="on"
        states2["binary_sensor.transfer"].state="on"
        await self.resilient_tick(new,states2,0)
        await self.resilient_tick(new,states2,400)
        self.assertFalse(new.active_guard.armed)
        call2.assert_not_awaited()

    async def test_recovery_requires_verified_signal_and_safe_stop(self):
        c,states,call,unit=self.resilient_scope(recovery_observation_minutes=5)
        states["binary_sensor.boiler_fault"].state="on"
        states["binary_sensor.transfer"].state="on"
        await self.resilient_tick(c,states,0)
        self.assertTrue(await self.resilient_arm(c,states,61))
        await self.resilient_tick(c,states,62)
        await self.resilient_tick(c,states,362)
        states["climate.fixed_backup"]=unit("heat",19.5)
        await self.resilient_tick(c,states,392)
        states["binary_sensor.boiler_fault"].state="off"
        await self.resilient_tick(c,states,450)
        self.assertEqual(c.attrs["failover_phase"],"backup_active")
        states["binary_sensor.recovered"].state="on"
        await self.resilient_tick(c,states,500)
        await self.resilient_tick(c,states,801)
        self.assertEqual(call.await_args.args,("climate","set_hvac_mode",{"entity_id":"climate.fixed_backup","hvac_mode":"off"}))
        states["climate.fixed_backup"]=unit("off",19.5)
        await self.resilient_tick(c,states,831)
        await self.resilient_tick(c,states,1132)
        self.assertEqual(c.attrs["failover_phase"],"recovery_ready")
        self.assertFalse(c.active_guard.armed)
        call_count=call.await_count
        await self.resilient_tick(c,states,1162)
        self.assertEqual(call.await_count,call_count)

    def bridge_scope(self,**options):
        config=dict(compatibility_verified=True,compatibility_target_entity="input_number.rhythm_target",
            resilience_notifications=False)
        config.update(options)
        c,states,call=self.make("compatibility",**config)
        states["input_number.rhythm_target"]=SimpleNamespace(state="20",attributes={
            "unit_of_measurement":"°C","min":5,"max":30,"step":0.5})
        return c,states,call

    async def test_compatibility_only_writes_helper(self):
        c,states,call=self.bridge_scope()
        self.assertTrue(c.arm())
        await c._evaluate()
        call.assert_awaited_once_with("input_number","set_value",
            {"entity_id":"input_number.rhythm_target","value":22},blocking=True)
        states["input_number.rhythm_target"].state="22"
        await c._evaluate()
        self.assertTrue(c.active_guard.armed)
        states["input_number.rhythm_target"].state="21"
        await c._evaluate()
        self.assertFalse(c.active_guard.armed)
        self.assertEqual(call.await_count,1)

    async def test_compatibility_grid_and_feedback_loop(self):
        c,states,call=self.bridge_scope(pet_guard=True,protected_min_c=19.5,
            room_temperature_entity="sensor.room",profile="eco")
        states["sensor.room"]=self.room("20")
        states["input_number.rhythm_target"].attributes["step"]=1
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()
        c,states,call=self.bridge_scope(comfort_temperature_entity="input_number.rhythm_target")
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()

    async def test_import_review_blocks_arming(self):
        c,states,call=self.bridge_scope(migration_review=["unresolved calibration"])
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()

    async def test_dynamic_fallback_guest_and_party(self):
        c,states,call=self.make("observe",presence_entities=["person.test"],guest_entity="input_boolean.guest",
            comfort_temperature_entity="input_number.comfort",dynamic_fallback=True,
            party_entities=["timer.party"],party_temperature_c=23,resilience_notifications=False)
        states["person.test"]=SimpleNamespace(state="not_home")
        states["input_boolean.guest"]=SimpleNamespace(state="on")
        states["timer.party"]=SimpleNamespace(state="idle")
        states["input_number.comfort"]=SimpleNamespace(state="unavailable",attributes={})
        await c._evaluate()
        self.assertEqual(c.value,22)
        states["timer.party"].state="active"
        await c._evaluate()
        self.assertEqual(c.value,23)
        self.assertEqual(c.attrs["reason"],"party")
        call.assert_not_awaited()

    async def test_yaml_migration_no_action_execution(self):
        from custom_components.thermal_rhythm.migration import preview_import
        preview=preview_import("""use_blueprint:
  path: panhans/advanced_heating_control.yaml
  input:
    input_trvs: [climate.test]
    input_temperature_comfort_static: 22
    input_custom_action:
      - action: switch.turn_on
""","climate.test")
        self.assertEqual(preview.options["reference_temperature_c"],22)
        self.assertEqual(preview.options["control_mode"],"observe")
        self.assertEqual(len(preview.review),1)
        for raw in ("a: &a [1]\nb: *a","a: !!python/object:test {}","a: 1\na: 2"):
            with self.assertRaises(ValueError):
                preview_import(raw,"climate.test")

    async def test_native_calibration_serialized(self):
        c,states,call=self.make("standalone",calibration_mode="native",calibration_verified=True,
            calibration_entity="number.offset",room_temperature_entity="sensor.room",resilience_notifications=False)
        states["number.offset"]=SimpleNamespace(state="0",attributes={"unit_of_measurement":"°C","min":-5,"max":5,"step":0.5})
        states["sensor.room"]=self.room("21")
        states["climate.test"].attributes["current_temperature"]=23
        self.assertTrue(c.arm())
        await c._evaluate()
        call.assert_awaited_once_with("number","set_value",{"entity_id":"number.offset","value":-2},blocking=True)
        await c._evaluate()
        self.assertEqual(call.await_count,1)
        states["number.offset"].state="-2"
        states["climate.test"].attributes["current_temperature"]=21
        await c._evaluate()
        self.assertEqual(call.await_count,2)
        self.assertEqual(call.await_args.args[0:2],("climate","set_temperature"))

    async def test_observe_calibration_and_valve_no_writes(self):
        c,states,call=self.make("observe",calibration_mode="native",calibration_verified=True,
            calibration_entity="number.offset",room_temperature_entity="sensor.room",
            valve_curve="regular",resilience_notifications=False)
        states["number.offset"]=SimpleNamespace(state="0",attributes={"unit_of_measurement":"°C","min":-5,"max":5,"step":0.5})
        states["sensor.room"]=self.room("21")
        states["climate.test"].attributes["current_temperature"]=23
        await c._evaluate()
        self.assertEqual(c.attrs["recommended_calibration_offset"],-2)
        self.assertEqual(c.attrs["recommended_valve_percent"],35)
        call.assert_not_awaited()

    async def test_force_max_protection(self):
        c,states,call=self.make("observe",force_max_entity="input_boolean.force_max",
            force_max_temperature_c=30,pet_guard=True,protected_max_c=26,room_temperature_entity="sensor.room",
            resilience_notifications=False)
        states["sensor.room"]=self.room("21")
        states["input_boolean.force_max"]=SimpleNamespace(state="on")
        await c._evaluate()
        self.assertEqual(c.value,26)
        call.assert_not_awaited()

    async def test_native_valve_only_after_temperature_ack(self):
        c,states,call=self.make("standalone",valve_control=True,valve_verified=True,
            valve_entity="number.valve",valve_curve="regular",room_temperature_entity="sensor.room",
            resilience_notifications=False)
        states["number.valve"]=SimpleNamespace(state="0",attributes={"unit_of_measurement":"%","min":0,"max":100,"step":5})
        states["sensor.room"]=self.room("21")
        states["climate.test"].attributes["temperature"]=22
        self.assertTrue(c.arm())
        await c._evaluate()
        call.assert_awaited_once_with("number","set_value",{"entity_id":"number.valve","value":35},blocking=True)
        await c._evaluate()
        self.assertEqual(call.await_count,1)
        states["number.valve"].state="35"
        await c._evaluate()
        self.assertEqual(call.await_count,1)
        states["number.valve"].state="20"
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        self.assertEqual(call.await_count,1)

    async def test_native_maintenance_requires_storage_and_no_repeat(self):
        c,states,call=self.make("standalone",maintenance_enabled=True,maintenance_native=True,
            maintenance_verified=True,maintenance_button_entity="button.exercise",
            maintenance_weekday=0,maintenance_time="12:00",room_temperature_entity="sensor.room",
            resilience_notifications=False)
        states["button.exercise"]=SimpleNamespace(state="2026-11-30T12:00:00+00:00")
        states["sensor.room"]=self.room("21")
        states["climate.test"].attributes["temperature"]=22
        self.assertFalse(c.arm())
        c.trv.store=SimpleNamespace(async_save=AsyncMock())
        c.trv.storage_ready=True
        self.assertTrue(c.arm())
        with patch("custom_components.thermal_rhythm.trv_adapter.dt_util.now",return_value=datetime(2026,12,7,12,5,tzinfo=timezone.utc)):
            await c._evaluate()
            await c._evaluate()
        c.trv.store.async_save.assert_awaited_once()
        saved=c.trv.store.async_save.await_args.args[0]
        self.assertEqual(saved["last_attempt"],"2026-W50")
        self.assertGreater(saved["quiet_until"],datetime.now(timezone.utc).timestamp())
        call.assert_awaited_once_with("button","press",{"entity_id":"button.exercise"},blocking=True)

    async def test_native_virtual_compatibility_only_virtual_writer(self):
        c,states,call=self.bridge_scope(compatibility_transport="native_climate",
            compatibility_controller="better_thermostat",compatibility_underlying_entities=["climate.physical"])
        states["climate.physical"]=climate(19)
        with patch("custom_components.thermal_rhythm.compatibility.registered_platform",return_value="better_thermostat"):
            self.assertTrue(c.arm())
            await c._evaluate()
        call.assert_awaited_once_with("climate","set_temperature",{"entity_id":"climate.test","temperature":22},blocking=True)

    async def test_native_compatibility_rejects_wrong_registry_platform(self):
        c,states,call=self.bridge_scope(compatibility_transport="native_climate",
            compatibility_controller="versatile_thermostat",compatibility_underlying_entities=["climate.physical"])
        states["climate.physical"]=climate(19)
        with patch("custom_components.thermal_rhythm.compatibility.registered_platform",return_value="generic_thermostat"):
            self.assertFalse(c.arm())
            await c._evaluate()
        call.assert_not_awaited()

    async def test_ahc_bridge_requires_enabled_automation(self):
        c,states,call=self.bridge_scope(compatibility_controller="ahc",
            compatibility_automation_entity="automation.ahc")
        states["automation.ahc"]=SimpleNamespace(state="off")
        self.assertFalse(c.arm())
        states["automation.ahc"].state="on"
        self.assertTrue(c.arm())
        await c._evaluate()
        self.assertEqual(call.await_args.args[0:2],("input_number","set_value"))

    async def test_native_maintenance_quiet_period_blocks_rearm(self):
        c,states,call=self.make("standalone",maintenance_enabled=True,maintenance_native=True,
            maintenance_verified=True,maintenance_button_entity="button.exercise",
            room_temperature_entity="sensor.room",resilience_notifications=False)
        states["button.exercise"]=SimpleNamespace(state="2026-11-30T12:00:00+00:00")
        states["sensor.room"]=self.room("21")
        c.trv.storage_ready=True
        c.trv.maintenance_quiet_until=datetime.now(timezone.utc).timestamp()+300
        self.assertFalse(c.arm())
        call.assert_not_awaited()

    async def test_circulation_is_independently_armed(self):
        c,states,call=self.make("standalone",fan_entities=["fan.tower"],fan_verified=True,
            fan_mode="comfort",fan_quiet_enabled=False,presence_entities=["person.test"],
            room_temperature_entity="sensor.room",resilience_notifications=False)
        states["person.test"]=SimpleNamespace(state="home")
        states["sensor.room"]=self.room("25")
        states["fan.tower"]=SimpleNamespace(state="off")
        self.assertTrue(c.circulation.arm())
        self.assertFalse(c.active_guard.armed)
        await c._evaluate()
        call.assert_awaited_once_with("fan","turn_on",{"entity_id":"fan.tower"},blocking=True)
        states["fan.tower"].state="on"
        await c._evaluate()
        c.circulation.stop()
        await c._evaluate()
        self.assertEqual(call.await_args.args,("fan","turn_off",{"entity_id":"fan.tower"}))
        self.assertFalse(c.active_guard.armed)

    async def test_circulation_observe_no_write(self):
        c,states,call=self.make("observe",fan_entities=["fan.tower"],fan_verified=True,
            fan_mode="comfort",fan_quiet_enabled=False,presence_entities=["person.test"],
            room_temperature_entity="sensor.room",resilience_notifications=False)
        states["person.test"]=SimpleNamespace(state="home")
        states["sensor.room"]=self.room("25")
        states["fan.tower"]=SimpleNamespace(state="off")
        self.assertFalse(c.circulation.arm())
        await c._evaluate()
        self.assertTrue(c.attrs["fan_requested"])
        call.assert_not_awaited()

    async def test_settings_section_preserves_other_options(self):
        from custom_components.thermal_rhythm.config_flow import _merge_section,_section_schema,SETTINGS_GROUPS,QUICK_SETUP_FIELDS
        values={**DEFAULTS,"reference_temperature_c":22,"room_temperature_entity":"sensor.room",
            "fan_secondary_sensor":"sensor.upper","weekly_adjustments":[{"days":[0],"time":"12:00:00","comfort":22}]}
        result=_merge_section(values,"circulation",{"fan_mode":"off","fan_entities":[]})
        self.assertEqual(result["room_temperature_entity"],"sensor.room")
        self.assertNotIn("fan_secondary_sensor",result)
        self.assertEqual(result["reference_temperature_c"],22)
        all_keys={key.schema for key in _options_schema(values).schema}
        grouped=[k for keys in SETTINGS_GROUPS.values() for k in keys]
        self.assertEqual(set(grouped),all_keys)
        self.assertEqual(len(grouped),len(set(grouped)))
        self.assertEqual({key.schema for key in _section_schema(values,"circulation").schema},set(SETTINGS_GROUPS["circulation"]))
        quick=_merge_section(values,"quick_setup",{"equipment_mode":"heating","reference_temperature_c":23})
        self.assertEqual(quick["fan_mode"],values["fan_mode"])
        self.assertEqual(quick["weekly_adjustments"],values["weekly_adjustments"])
        self.assertEqual(quick["reference_temperature_c"],23)
        self.assertEqual({key.schema for key in _section_schema(values,"quick_setup").schema},set(QUICK_SETUP_FIELDS))

    async def test_comfort_helper_can_be_cleared_to_use_curve(self):
        from custom_components.thermal_rhythm.config_flow import _merge_section,_section_schema
        values={**DEFAULTS,"reference_temperature_c":23,"comfort_temperature_entity":"input_number.comfort",
            "eco_temperature_entity":"input_number.eco","curve_points":[{"time":"08:30","heat":22,"cool":24,"transition_minutes":30}]}
        validated=_section_schema(values,"advanced")({})
        self.assertNotIn("comfort_temperature_entity",validated)
        self.assertEqual(validated["eco_temperature_entity"],"input_number.eco")
        merged=_merge_section(values,"advanced",validated)
        self.assertNotIn("comfort_temperature_entity",merged)
        self.assertEqual(merged["reference_temperature_c"],23)
        self.assertEqual(merged["curve_points"],values["curve_points"])

    def manual_scope(self,**options):
        config=dict(manual_override_enabled=True,manual_override_verified=True,
            manual_override_policy="duration",manual_override_minutes=180,
            resilience_notifications=False)
        config.update(options)
        return self.make("standalone",**config)

    async def test_manual_next_period_includes_dated_shifted_curve_point(self):
        from zoneinfo import ZoneInfo
        c,states,call=self.manual_scope(manual_override_policy="next_period",
            rhythm_enabled=True,wake_time="07:35:00",wake_entity="input_datetime.wake",
            curve_points=[{"time":"08:30:00","heat":22,"cool":24,"transition_minutes":30}])
        states["input_datetime.wake"]=SimpleNamespace(state="2026-12-05 08:35:00")
        now=datetime(2026,12,5,8,45,tzinfo=ZoneInfo("Europe/Budapest"))
        with patch("custom_components.thermal_rhythm.manual_adapter.dt_util.now",return_value=now):
            self.assertTrue(c.manual._begin(c.manual.hold,"heat",24))
        self.assertEqual(c.manual.hold.until,datetime(2026,12,5,9,30,tzinfo=now.tzinfo).timestamp())
        call.assert_not_awaited()

    async def test_wall_thermostat_hold_then_expiry(self):
        c,states,call=self.manual_scope(manual_override_return_minutes=0)
        states["climate.test"]=climate(22)
        self.assertTrue(c.arm())
        await c._evaluate()
        states["climate.test"]=climate(24)
        await c._evaluate()
        self.assertTrue(c.guard.armed)
        self.assertEqual(c.value,24)
        self.assertEqual(c.attrs["manual_override_status"],"holding")
        self.assertEqual(c.attrs["adaptive_reference_c"],22)
        call.assert_not_awaited()
        c.manual.hold.until=datetime.now(timezone.utc).timestamp()-1
        await c._evaluate()
        call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.test","temperature":22},blocking=True)

    async def test_override_away_immediate_eco(self):
        c,states,call=self.manual_scope(presence_entities=["person.test"])
        states["person.test"]=SimpleNamespace(state="home")
        states["climate.test"]=climate(22)
        self.assertTrue(c.arm())
        states["climate.test"]=climate(24)
        await c._evaluate()
        states["person.test"].state="not_home"
        await c._evaluate()
        self.assertIsNone(c.manual.hold.role)
        self.assertEqual(c.value,19)
        call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.test","temperature":19},blocking=True)

    async def test_manual_not_adopted_during_pending_command(self):
        c,states,call=self.manual_scope()
        self.assertTrue(c.arm())
        await c._evaluate()
        states["climate.test"]=climate(24)
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        self.assertIsNone(c.manual.hold.role)
        self.assertEqual(call.await_count,1)

    async def test_indirect_automation_and_explicit_off_disarm(self):
        c,states,call=self.manual_scope()
        states["climate.test"]=climate(22)
        self.assertTrue(c.arm())
        states["climate.test"]=climate(24)
        states["climate.test"].context=SimpleNamespace(parent_id="automation")
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        self.assertIsNone(c.manual.hold.role)
        call.assert_not_awaited()
        c,states,call=self.manual_scope()
        self.assertTrue(c.arm())
        states["climate.test"]=climate(24,"off")
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        call.assert_not_awaited()

    async def test_manual_protection_rejects_out_of_range(self):
        c,states,call=self.manual_scope(pet_guard=True,room_temperature_entity="sensor.room",protected_max_c=26)
        states["sensor.room"]=self.room("21")
        states["climate.test"]=climate(22)
        self.assertTrue(c.arm())
        states["climate.test"]=climate(28)
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        self.assertEqual(c.guard.status,"manual_protection_conflict")
        call.assert_not_awaited()

    async def test_manual_persistence_rearm_matching_only(self):
        c,states,call=self.manual_scope()
        states["climate.test"]=climate(22)
        c.manual.store=SimpleNamespace(async_save=AsyncMock())
        self.assertTrue(c.arm())
        states["climate.test"]=climate(24)
        await c._evaluate()
        record=c.manual.store.async_save.await_args.args[0]
        new,states2,call2=self.manual_scope()
        self.assertTrue(new.manual.hold.restore(record["hold"],datetime.now(timezone.utc).timestamp()))
        new.manual.entity=record["entity"]
        states2["climate.test"]=climate(24)
        await new._evaluate()
        self.assertFalse(new.guard.armed)
        call2.assert_not_awaited()
        self.assertTrue(new.arm())
        await new._evaluate()
        self.assertEqual(new.value,24)
        call2.assert_not_awaited()
        await new.manual.resume()
        await new._evaluate()
        self.assertEqual(new.value,22)
        call2.assert_awaited_once()

    async def test_automatic_season_ignores_legacy_gate_only_when_selected(self):
        c,states,call=self.make("standalone",season_entity="input_boolean.winter",
            season_gate_mode="automatic",resilience_notifications=False)
        states["input_boolean.winter"]=SimpleNamespace(state="off")
        self.assertTrue(c.arm())
        await c._evaluate()
        self.assertEqual(c.value,22)
        call.assert_awaited_once()
        c,states,call=self.make("standalone",season_entity="input_boolean.winter",
            season_gate_mode="legacy",resilience_notifications=False)
        states["input_boolean.winter"]=SimpleNamespace(state="off")
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()

    async def test_coordinated_manual_preserves_deadband(self):
        c,states,call,unit=self.coordinated_scope(manual_override_enabled=True,
            manual_override_verified=True,resilience_notifications=False)
        states["sensor.room"]=self.room("21")
        states["climate.test"]=unit("heat",22)
        self.assertTrue(c.arm())
        states["climate.test"]=unit("heat",24)
        await c._evaluate()
        self.assertTrue(c.active_guard.armed)
        self.assertEqual(c.attrs["manual_override_role"],"heat")
        self.assertEqual(c.attrs["heating_targets"]["climate.test"],24)
        self.assertGreaterEqual(c.attrs["cooling_targets"]["climate.ac"],26)
        call.assert_not_awaited()

    async def test_global_pause_blocks_arming_and_existing_commands(self):
        c,states,call=self.make("standalone")
        self.assertTrue(c.arm())
        c.hass.data["thermal_rhythm_master"].enabled=False
        c.pause_master()
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        self.assertFalse(c.arm())
        self.assertEqual(c.attrs["master_enabled"],False)
        call.assert_not_awaited()
        c.hass.data["thermal_rhythm_master"].enabled=True
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        call.assert_not_awaited()
        self.assertTrue(c.arm())
        await c._evaluate()
        call.assert_awaited_once()

    async def test_global_pause_blocks_coordinated_and_compatibility_writers(self):
        c,states,call,_=self.coordinated_scope()
        c.hass.data["thermal_rhythm_master"].enabled=False
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()
        c,states,call=self.bridge_scope()
        c.hass.data["thermal_rhythm_master"].enabled=False
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()

    async def test_global_pause_stops_only_owned_fan(self):
        c,states,call=self.make("standalone",fan_entities=["fan.tower"],fan_verified=True,
            fan_mode="comfort",fan_quiet_enabled=False,presence_entities=["person.test"],
            room_temperature_entity="sensor.room",resilience_notifications=False)
        states["person.test"]=SimpleNamespace(state="home")
        states["sensor.room"]=self.room("25")
        states["fan.tower"]=SimpleNamespace(state="off")
        self.assertTrue(c.circulation.arm())
        await c._evaluate()
        states["fan.tower"].state="on"
        await c._evaluate()
        c.hass.data["thermal_rhythm_master"].enabled=False
        c.pause_master()
        await c._evaluate()
        self.assertEqual(call.await_args.args,("fan","turn_off",{"entity_id":"fan.tower"}))
        self.assertFalse(c.circulation.arm())
        self.assertFalse(c.active_guard.armed)

    async def test_master_persistence_and_no_silent_rearm(self):
        from custom_components.thermal_rhythm.master import Master
        c,states,call=self.make("standalone")
        with patch("custom_components.thermal_rhythm.master.Store",return_value=SimpleNamespace(
            async_load=AsyncMock(return_value={"enabled":False}),async_save=AsyncMock())):
            manager=Master(c.hass)
            c.hass.data["thermal_rhythm_master"]=manager
            await manager.load()
            manager.add(c)
            self.assertFalse(c.arm())
            await manager.set_enabled(True)
            self.assertFalse(c.guard.armed)
            self.assertTrue(c.arm())
            await manager.set_enabled(False)
            manager.store.async_save.assert_awaited_with({"enabled":False})
            self.assertFalse(c.guard.armed)
            await c._evaluate()
            call.assert_not_awaited()

    async def test_incident_worker_sends_once_and_persists_before_dispatch(self):
        c,states,call=self.make(pet_guard=True,room_temperature_entity="sensor.room",incident_breach_seconds=0,
            incident_recovery_seconds=0,incident_mobile_services=["mobile_app_test"])
        c.incidents.store=SimpleNamespace(async_save=AsyncMock())
        c.incidents.storage_ok=True
        c.hass.services.has_service=lambda d,s: True
        c.incidents.quiet=lambda _:False
        states["sensor.room"]=self.room("18")
        with patch.object(c.incidents,"local"):
            await c._evaluate()
            c.incidents.latest=(dict(c.attrs),c.monitor)
            await c.incidents.run()
            call.assert_awaited_once()
            self.assertTrue(c.incidents.incident.deliveries["mobile:mobile_app_test"]["rank"]==3)
            self.assertGreaterEqual(c.incidents.store.async_save.await_count,2)
            c.incidents.latest=(dict(c.attrs),c.monitor)
            await c.incidents.run()
            self.assertEqual(call.await_count,1)
            await c.incidents.action("ack")
            self.assertTrue(c.incidents.details()["acknowledged"])
            states["sensor.room"]=self.room("22")
            await c._evaluate()
            c.incidents.latest=(dict(c.attrs),c.monitor)
            await c.incidents.run()
            self.assertEqual(call.await_count,2)
            self.assertEqual(c.incidents.incident.severity,"normal")
            self.assertEqual(len(c.incidents.history),1)

    async def test_dashboard_generator_uses_registry_ids_and_no_storage_write(self):
        from custom_components.thermal_rhythm.dashboard import dashboard_spec
        c,states,call=self.make("standalone",room_temperature_entity="sensor.room")
        c.entry.domain="thermal_rhythm"
        c.entry.runtime_data=c
        c.hass.config_entries=SimpleNamespace(async_entries=lambda _: [c.entry])
        c.hass.data["thermal_rhythm_master"].entity=SimpleNamespace(entity_id="switch.master_renamed")
        ids={("switch","test_entry_heating_control"):"switch.zone_renamed",
            ("sensor","test_entry_recommended_temperature"):"sensor.target_renamed",
            ("sensor","test_entry_incident"):"sensor.incident_renamed",
            ("button","test_entry_incident_ack"):"button.ack_renamed",
            ("button","test_entry_incident_snooze"):"button.snooze_renamed",
            ("sensor","test_entry_household_status"):"sensor.status_renamed"}
        for entity in ids.values():
            states[entity]=SimpleNamespace(state="on")
        states["sensor.room"]=self.room("21")
        registry=SimpleNamespace(async_get_entity_id=lambda domain,platform,unique_id:ids.get((domain,unique_id)))
        with patch("custom_components.thermal_rhythm.dashboard.er.async_get",return_value=registry):
            spec=dashboard_spec(c.hass)
            self.assertEqual(spec,dashboard_spec(c.hass))
            from custom_components.thermal_rhythm.dashboard_update import _refresh_views
            old = dashboard_spec(c.hass, prior_131=True)
            legacy = dashboard_spec(c.hass, legacy=True)
            updated, _ = _refresh_views(old, spec, legacy, {}, prior_131=old)
            self.assertEqual(updated, spec)
            edited = {**old["views"][0], "title": "Personal overview"}
            custom = {**old, "views": [edited, *old["views"][1:]]}
            updated, _ = _refresh_views(custom, spec, legacy, {}, prior_131=old)
            self.assertEqual(updated["views"][0], edited)
            self.assertEqual(updated["views"][1:], spec["views"][1:])
        cards = [card for section in spec["views"][0]["sections"] for card in section["cards"]]
        master = next(card for card in cards if card.get("title") == "Control permissions")
        self.assertEqual(master["entities"], [{"entity": "switch.master_renamed", "name": "Global automatic control permission"}])
        thermostat = next(card for card in cards if card["type"] == "custom:thermal-rhythm-household-card")
        self.assertEqual(thermostat["heat"], "sensor.target_renamed")
        self.assertEqual(thermostat["zone_control"],"switch.zone_renamed")
        rows = [r["entity"] for card in cards if card["type"] == "entities" for r in card["entities"]]
        self.assertNotIn("switch.zone_renamed", rows)
        self.assertNotIn("sensor.target_renamed", rows)
        sections=spec["views"][0]["sections"]
        self.assertEqual(sections[0]["cards"],[thermostat])
        self.assertEqual(spec["views"][3]["cards"][0],thermostat)
        self.assertIn(master,sections[1]["cards"])
        self.assertEqual(master["type"], "custom:thermal-rhythm-summary-card")
        self.assertEqual(master["devices"], [card["entity"] for card in spec["views"][3]["cards"]
                                             if card["type"]=="custom:thermal-rhythm-equipment-card"])
        self.assertFalse(any(row["entity"]=="switch.zone_renamed" for card in sections[1]["cards"] if card["type"]=="entities" for row in card["entities"]))
        self.assertEqual(sections[2]["column_span"],2)
        self.assertEqual(sections[2]["cards"][0]["type"],"custom:thermal-rhythm-schedule-card")
        health=[card for section in spec["views"][2]["sections"] for card in section["cards"]]
        incident_card=next(card for card in health if card["type"]=="custom:thermal-rhythm-health-card")
        self.assertEqual(incident_card["incident"],"sensor.incident_renamed")
        self.assertEqual(incident_card["status"],"sensor.status_renamed")
        self.assertEqual(incident_card["ack"],"button.ack_renamed")
        self.assertEqual(incident_card["snooze"],"button.snooze_renamed")
        call.assert_not_awaited()

    async def test_dashboard_includes_only_configured_equipment_once(self):
        from custom_components.thermal_rhythm.dashboard import dashboard_spec
        c,states,call=self.make("observe",equipment_mode="combined",
            additional_cooling_entities=["climate.ac"])
        c.entry.domain="thermal_rhythm"
        c.entry.runtime_data=c
        c.hass.config_entries=SimpleNamespace(async_entries=lambda _: [c.entry])
        c.hass.data["thermal_rhythm_master"].entity=SimpleNamespace(entity_id="switch.master")
        states["climate.ac"]=climate(mode="off")
        states["climate.unrelated"]=climate(mode="off")
        registry=SimpleNamespace(async_get_entity_id=lambda *args:None)
        with patch("custom_components.thermal_rhythm.dashboard.er.async_get",return_value=registry):
            spec=dashboard_spec(c.hass)
        cards=spec["views"][3]["cards"]
        equipment=[card["entity"] for card in cards if card["type"]=="custom:thermal-rhythm-equipment-card"]
        self.assertEqual(equipment,["climate.test","climate.ac"])
        call.assert_not_awaited()

    async def test_notification_failure_does_not_disarm_or_retry(self):
        c,states,call=self.make("standalone",pet_guard=True,room_temperature_entity="sensor.room",
            incident_breach_seconds=0,incident_mobile_services=["mobile_app_test"])
        states["sensor.room"]=self.room("18")
        states["climate.test"]=climate(22)
        self.assertTrue(c.arm())
        c.incidents.store=SimpleNamespace(async_save=AsyncMock())
        c.hass.services.has_service=lambda d,s: True
        c.incidents.quiet=lambda _:False
        with patch.object(c.incidents,"local"):
            await c._evaluate()
            call.reset_mock()
            call.side_effect=RuntimeError("test notification transport failure")
            c.incidents.latest=(dict(c.attrs),c.monitor)
            await c.incidents.run()
            self.assertTrue(c.guard.armed)
            self.assertEqual(c.incidents.delivery_status["mobile:mobile_app_test"],"failed_or_uncertain")
            self.assertEqual(c.incidents.delivery_summary(),"attention")
            c.incidents.latest=(dict(c.attrs),c.monitor)
            await c.incidents.run()
            call.assert_awaited_once()

    async def test_distinct_zones_claim_shared_equipment_before_arming(self):
        c,states,call=self.make("standalone")
        other=SimpleNamespace(entry_id="other",data={"climate_entity":"climate.test"},options={"control_mode":"standalone"})
        c.hass.config_entries=SimpleNamespace(async_entries=lambda _: [c.entry,other])
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()
        other.options["control_mode"]="observe"
        self.assertTrue(c.arm())
        other.options["control_mode"]="standalone"
        await c._evaluate()
        self.assertFalse(c.guard.armed)
        call.assert_not_awaited()

    async def test_unexpected_evaluation_error_disarms_and_notifies_listeners(self):
        c,states,call=self.make("standalone")
        self.assertTrue(c.arm())
        listener=MagicMock()
        c.subscribe(listener)
        c.dirty=True
        with patch.object(c,"_evaluate",side_effect=RuntimeError("test")):
            with self.assertLogs("custom_components.thermal_rhythm.controller",level="ERROR"):
                await c._run()
        self.assertFalse(c.active_guard.armed)
        self.assertEqual(c.attrs["control_status"],"evaluation_failed")
        listener.assert_called_once()
        call.assert_not_awaited()

    async def test_listener_failure_does_not_break_other_entities(self):
        c,states,call=self.make()
        c.subscribe(MagicMock(side_effect=RuntimeError("test listener")))
        listener=MagicMock()
        c.subscribe(listener)
        with self.assertLogs("custom_components.thermal_rhythm.controller",level="ERROR"):
            await c._evaluate()
        listener.assert_called_once()
        call.assert_not_awaited()

    async def test_conflict_remains_critical_during_pet_breach(self):
        c,states,call=self.make(pet_guard=True,room_temperature_entity="sensor.room")
        states["sensor.room"]=self.room("18")
        monitor=c._monitor()
        for status in ("external_hvac_conflict","physical_activity_conflict","physical_shutdown_timeout"):
            self.assertEqual(c.health.severity(monitor,"normal",False,status),("critical",status))
        self.assertEqual(c.health.severity(monitor,"transfer_lost",False),("critical","transfer_lost"))
        call.assert_not_awaited()

    async def test_backup_health_alerts_follow_season_without_hiding_protection(self):
        from custom_components.thermal_rhythm.resilience import Health
        c,states,call=self.make(pet_guard=True,room_temperature_entity="sensor.room")
        states["sensor.room"]=self.room("22")
        c.health.backups={"climate.backup":frozenset(("heat",))}
        c.health.status={"primary_heat":Health("normal","available"),"backup_heat":Health("failed","unavailable")}
        monitor=c._monitor()
        self.assertEqual(c.health.severity(monitor,"normal",False,season="winter"),("warning","equipment_failed"))
        self.assertEqual(c.health.severity(monitor,"normal",False,season="summer"),("normal","normal"))
        self.assertEqual(c.health.severity(monitor,"normal",False,season="unknown"),("warning","equipment_failed"))
        self.assertEqual(c.health.severity(monitor,"normal",False,season="summer",backup_selected=True),("warning","equipment_failed"))
        self.assertEqual(c.health.severity(monitor,"waiting_for_confirmation",False,"transfer_not_primary_safe",season="summer"),("normal","normal"))
        self.assertEqual(c.health.severity(monitor,"waiting_for_confirmation",False,"transfer_not_primary_safe",season="winter"),("warning","waiting_for_confirmation"))
        c.health.backups={"climate.backup":frozenset(("cool",))}
        c.health.status={"primary_cool":Health("normal","available"),"backup_cool":Health("failed","unavailable")}
        self.assertEqual(c.health.severity(monitor,"normal",False,season="winter"),("warning","equipment_failed"))
        self.assertEqual(c.health.severity(monitor,"normal",False,season="summer"),("warning","equipment_failed"))
        c.health.backups={"climate.backup":frozenset(("heat",))}
        c.health.status={"primary_heat":Health("normal","available"),"backup_heat":Health("failed","unavailable")}
        c.health.status["primary_heat"]=Health("failed","unavailable")
        self.assertEqual(c.health.severity(monitor,"normal",False,season="summer"),("warning","equipment_failed"))
        states["sensor.room"]=self.room("19.4")
        self.assertEqual(c.health.severity(c._monitor(),"normal",False,season="summer"),("emergency","protected_temperature_unserved"))
        call.assert_not_awaited()

    async def test_master_storage_failure_fails_closed(self):
        from homeassistant.exceptions import HomeAssistantError
        from custom_components.thermal_rhythm.master import Master
        c,states,call=self.make("standalone")
        with patch("custom_components.thermal_rhythm.master.Store",return_value=SimpleNamespace(
            async_load=AsyncMock(return_value={"enabled":True}),async_save=AsyncMock(side_effect=OSError("disk failure")))):
            manager=Master(c.hass)
            c.hass.data["thermal_rhythm_master"]=manager
            await manager.load()
            manager.add(c)
            self.assertTrue(c.arm())
            with self.assertRaises(HomeAssistantError):
                await manager.set_enabled(False)
            self.assertFalse(manager.enabled)
            self.assertFalse(manager.storage_ok)
            self.assertFalse(c.guard.armed)
            with self.assertRaises(HomeAssistantError):
                await manager.set_enabled(True)
            self.assertFalse(c.arm())
            await c._evaluate()
            call.assert_not_awaited()

    async def test_master_pause_during_inflight_temperature_command(self):
        import asyncio
        c,states,call=self.make("standalone")
        dispatched=asyncio.Event()
        release=asyncio.Event()
        async def service(*args,**kwargs):
            dispatched.set()
            await release.wait()
        call.side_effect=service
        self.assertTrue(c.arm())
        task=asyncio.create_task(c._evaluate())
        try:
            await asyncio.wait_for(dispatched.wait(),2)
            c.hass.data["thermal_rhythm_master"].enabled=False
            c.pause_master()
            self.assertFalse(c.guard.armed)
            release.set()
            await task
            states["climate.test"]=climate(22)
            await c._evaluate()
            self.assertEqual(call.await_count,1)
            self.assertFalse(c.guard.armed)
        finally:
            release.set()
            await task

    async def test_changed_config_cannot_write_before_reload(self):
        for factory in (lambda:self.make("standalone"), self.bridge_scope):
            c,states,call=factory()
            self.assertTrue(c.arm())
            c.entry.options={**c.entry.options,"control_mode":"observe"}
            self.assertFalse(c.configuration_current)
            await c._evaluate()
            self.assertFalse(c.active_guard.armed)
            self.assertFalse(c.arm())
            call.assert_not_awaited()

    async def test_named_legacy_controller_must_be_off_before_standalone_writes(self):
        c,states,call=self.make("standalone",compatibility_automation_entity="automation.ahc")
        states["automation.ahc"]=SimpleNamespace(state="on")
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()
        states["automation.ahc"].state="off"
        self.assertTrue(c.arm())
        states["automation.ahc"].state="on"
        await c._evaluate()
        self.assertFalse(c.active_guard.armed)
        self.assertEqual(c.active_guard.status,"external_controller_active")
        call.assert_not_awaited()

    async def test_changed_config_blocks_coordinated_dispatch(self):
        c,states,call,_=self.coordinated_scope()
        self.assertTrue(c.arm())
        c.entry.options={**c.entry.options,"control_mode":"observe"}
        await c.coordinator._call("climate","set_temperature",{"entity_id":c.source,"temperature":24})
        self.assertFalse(c.active_guard.armed)
        call.assert_not_awaited()

    async def test_shared_boiler_room_demand_one_writer(self):
        c,states,call=self.make("standalone",shared_heat_room_entities=["climate.room"],
            shared_heat_verified=True,room_temperature_entity="sensor.room",heat_activity_entity="binary_sensor.heat_active",
            space_heating_off_safe=True,season_strategy="heating")
        states["climate.test"]=climate(22,"off")
        states["climate.test"].attributes["hvac_modes"]=["off","heat"]
        states["sensor.room"]=self.room("22")
        states["climate.room"]=climate(21)
        states["climate.room"].attributes["current_temperature"]=19
        states["climate.room"].last_reported=datetime.now(timezone.utc)
        states["binary_sensor.heat_active"]=SimpleNamespace(state="off",last_reported=datetime.now(timezone.utc))
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=0):
            self.assertTrue(c.arm())
            await c._evaluate()
        self.assertEqual(c.attrs["requested_hvac_mode"],"heat")
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=300):
            await c._evaluate()
        call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.test","temperature":22,"hvac_mode":"heat"},blocking=True)
        states["climate.room"].last_reported=datetime.now(timezone.utc)-timedelta(days=1)
        await c._evaluate()
        self.assertFalse(c.active_guard.armed)
        self.assertEqual(call.await_count,1)

    async def test_missing_ownership_registry_fails_closed(self):
        c,states,call=self.make("standalone")
        del c.hass.config_entries
        self.assertFalse(c.arm())
        await c._evaluate()
        call.assert_not_awaited()

    async def test_shared_room_monitor_survives_suspended_policy(self):
        c,states,call=self.make(shared_heat_room_entities=["climate.room"],
            shared_heat_verified=True,room_temperature_entity="sensor.room",heat_activity_entity="binary_sensor.heat_active",
            space_heating_off_safe=True,season_strategy="suspended",pet_guard=True)
        states["climate.test"]=climate(22,"off")
        states["sensor.room"]=self.room("22")
        states["climate.room"]=climate(21)
        states["climate.room"].attributes["current_temperature"]=28
        states["climate.room"].last_reported=datetime.now(timezone.utc)
        await c._evaluate()
        self.assertEqual(c.attrs["shared_heat_rooms"]["climate.room"]["temperature_c"],28)
        from custom_components.thermal_rhythm.incidents import assess
        self.assertEqual(assess(c.attrs,c.monitor,c.options),("critical","shared_room_too_hot",0))
        call.assert_not_awaited()

    async def test_shared_heat_health_tracks_remote_demand(self):
        c,states,call=self.make("standalone",shared_heat_room_entities=["climate.room"],
            shared_heat_verified=True,room_temperature_entity="sensor.room",heat_activity_entity="binary_sensor.heat_active",
            space_heating_off_safe=True,season_strategy="heating")
        states["climate.test"]=climate(22)
        states["climate.test"].attributes["hvac_modes"]=["off","heat"]
        states["sensor.room"]=self.room("22")
        states["climate.room"]=climate(21)
        states["climate.room"].attributes["current_temperature"]=18
        states["climate.room"].last_reported=datetime.now(timezone.utc)
        states["binary_sensor.heat_active"]=SimpleNamespace(state="off",last_reported=datetime.now(timezone.utc))
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=0):
            await c._evaluate()
        with patch("custom_components.thermal_rhythm.coordinated.monotonic",return_value=901):
            await c._evaluate()
        self.assertEqual(c.attrs["equipment_health"]["primary_heat"]["reason"],"failed_start")
        call.assert_not_awaited()

    async def test_optional_static_window_setback_preserves_protection(self):
        c,states,call=self.make("standalone",window_entities=["binary_sensor.window"],
            window_setback_c=12,pet_guard=True,room_temperature_entity="sensor.room")
        states["binary_sensor.window"]=SimpleNamespace(state="on")
        states["sensor.room"]=self.room("21")
        self.assertTrue(c.arm())
        await c._evaluate()
        self.assertEqual(c.value,19.5)
        call.assert_awaited_once_with("climate","set_temperature",
            {"entity_id":"climate.test","temperature":19.5},blocking=True)

    async def test_guarded_heating_demand_and_away_shutdown(self):
        c,states,call=self.make("standalone",heating_demand_control=True,off_when_away=True,
            presence_entities=["person.test"],room_temperature_entity="sensor.room",
            heat_activity_entity="binary_sensor.heat_active",space_heating_off_safe=True,season_strategy="heating")
        states["climate.test"]=climate(22)
        states["climate.test"].attributes["hvac_modes"]=["off","heat"]
        states["sensor.room"]=self.room("18")
        states["person.test"]=SimpleNamespace(state="home")
        states["binary_sensor.heat_active"]=SimpleNamespace(state="on",last_reported=datetime.now(timezone.utc))
        self.assertTrue(c.arm())
        await c._evaluate()
        call.assert_not_awaited()
        states["person.test"].state="not_home"
        await c._evaluate()
        call.assert_awaited_once_with("climate","set_hvac_mode",
            {"entity_id":"climate.test","hvac_mode":"off"},blocking=True)

    async def test_startup_delay_and_independent_calibration_gate(self):
        c,states,call=self.make("standalone",startup_delay_seconds=60)
        self.assertFalse(c.arm())
        c.loaded_at-=61
        self.assertTrue(c.arm())
        c,states,call=self.make("standalone",calibration_mode="generic",calibration_enable_entity="input_boolean.calibrate",
            room_temperature_entity="sensor.room")
        states["sensor.room"]=self.room("18")
        states["input_boolean.calibrate"]=SimpleNamespace(state="off")
        self.assertEqual(c._policy().target_c,22)
        states["input_boolean.calibrate"].state="on"
        self.assertNotEqual(c._policy().target_c,22)

    async def test_frost_demand_takes_priority_over_away_shutdown(self):
        c,states,call=self.make("standalone",heating_demand_control=True,off_when_away=True,
            presence_entities=["person.test"],room_temperature_entity="sensor.room",frost_after_hours=1,
            frost_temperature_c=10,heat_activity_entity="binary_sensor.heat_active",space_heating_off_safe=True,season_strategy="heating")
        states["climate.test"]=climate(10)
        states["climate.test"].attributes["hvac_modes"]=["off","heat"]
        states["sensor.room"]=self.room("7")
        states["person.test"]=SimpleNamespace(state="not_home")
        states["binary_sensor.heat_active"]=SimpleNamespace(state="on",last_reported=datetime.now(timezone.utc))
        c.inputs.absent_since=0
        c.loaded_at=0  # Keep startup and absence clocks in the patched monotonic timeline.
        with patch("custom_components.thermal_rhythm.controller.monotonic",return_value=4000):
            self.assertTrue(c.arm())
            await c._evaluate()
        self.assertEqual(c.attrs["reason"],"frost_after_absence")
        self.assertEqual(c.attrs["requested_hvac_mode"],"heat")
        call.assert_not_awaited()

    async def test_combined_away_offset_keeps_cooling_eco_and_pet_floor(self):
        c,states,call=self.make(equipment_mode="combined",additional_cooling_entities=["climate.ac"],
            presence_entities=["person.test"],away_offset_c=7,away_schedule_offset=True,
            pet_guard=True,room_temperature_entity="sensor.room",season_strategy="year_round")
        states["climate.ac"]=climate(mode="off")
        states["person.test"]=SimpleNamespace(state="not_home")
        states["sensor.room"]=self.room("21")
        plan=c._policy()
        self.assertEqual((plan.reason,plan.target_c),("away",15))
        self.assertEqual(c.coordinator._cool_target(plan),c.options["cool_eco_c"])
        self.assertEqual(c.coordinator._target("climate.test",plan.target_c,19.5,27).target,19.5)
        await c._evaluate()
        call.assert_not_awaited()
        self.assertFalse(c.coordinator.machine.armed)

    async def test_combined_frost_keeps_cooling_eco_and_pet_floor(self):
        c,states,call=self.make(equipment_mode="combined",additional_cooling_entities=["climate.ac"],
            presence_entities=["person.test"],frost_after_hours=1,frost_temperature_c=7,
            pet_guard=True,room_temperature_entity="sensor.room",season_strategy="year_round")
        states["climate.ac"]=climate(mode="off")
        states["person.test"]=SimpleNamespace(state="not_home")
        states["sensor.room"]=self.room("21")
        c.inputs.absent_since=0
        with patch("custom_components.thermal_rhythm.controller.monotonic",return_value=4000):
            plan=c._policy()
            self.assertEqual((plan.reason,plan.target_c),("frost_after_absence",7))
            self.assertEqual(c.coordinator._cool_target(plan),c.options["cool_eco_c"])
            self.assertEqual(c.coordinator._target("climate.test",plan.target_c,19.5,27).target,19.5)
            await c._evaluate()
        call.assert_not_awaited()
        self.assertFalse(c.coordinator.machine.armed)

    async def test_reversible_away_and_return_do_not_change_cooling_comfort(self):
        c,states,call=self.make(equipment_mode="reversible",presence_entities=["person.test"],
            away_offset_c=7,away_schedule_offset=True,frost_after_hours=1,frost_temperature_c=7,
            season_strategy="year_round")
        states["person.test"]=SimpleNamespace(state="not_home")
        away=c._policy()
        self.assertEqual((away.reason,away.target_c),("away",15))
        self.assertEqual(c.coordinator._cool_target(away),c.options["cool_eco_c"])
        states["person.test"].state="home"
        home=c._policy()
        self.assertNotEqual(home.reason,"away")
        self.assertIsNone(c.inputs.absent_since)
        self.assertEqual(c.coordinator._cool_target(home),c.options["cool_comfort_c"])
        call.assert_not_awaited()

    async def test_proximity_delay_is_independent_and_can_preheat_empty_room(self):
        c,states,call=self.make(presence_entities=["person.test"],presence_on_seconds=900,
            room_presence_entities=["binary_sensor.room"],proximity_distance_entity="sensor.distance",
            proximity_direction_entity="sensor.direction",proximity_distance_km=0.5,proximity_seconds=600)
        states["person.test"]=SimpleNamespace(state="not_home")
        states["binary_sensor.room"]=SimpleNamespace(state="off")
        states["sensor.distance"]=SimpleNamespace(state="300",attributes={"unit_of_measurement":"m"})
        states["sensor.direction"]=SimpleNamespace(state="towards",attributes={})
        self.assertIsNone(c.inputs.evaluate(0,())[0])
        self.assertTrue(c.inputs.evaluate(600,())[0])
        states["sensor.direction"].state="away_from"
        self.assertFalse(c.inputs.evaluate(601,())[0])
        call.assert_not_awaited()

    async def test_room_presence_still_applies_when_a_person_is_home(self):
        c,states,call=self.make(presence_entities=["person.test"],room_presence_entities=["binary_sensor.room"],
            proximity_distance_entity="sensor.distance",proximity_direction_entity="sensor.direction")
        states["person.test"]=SimpleNamespace(state="home")
        states["binary_sensor.room"]=SimpleNamespace(state="off")
        states["sensor.distance"]=SimpleNamespace(state="0",attributes={"unit_of_measurement":"m"})
        states["sensor.direction"]=SimpleNamespace(state="arrived",attributes={})
        self.assertFalse(c.inputs.evaluate(0,())[0])
        call.assert_not_awaited()

    async def test_approaching_person_overrides_empty_room_even_when_someone_home(self):
        c,states,call=self.make(presence_entities=["person.test"],room_presence_entities=["binary_sensor.room"],
            proximity_distance_entity="sensor.distance",proximity_direction_entity="sensor.direction",
            proximity_distance_km=0.5,proximity_seconds=0)
        states["person.test"]=SimpleNamespace(state="home")
        states["binary_sensor.room"]=SimpleNamespace(state="off")
        states["sensor.distance"]=SimpleNamespace(state="300",attributes={"unit_of_measurement":"m"})
        states["sensor.direction"]=SimpleNamespace(state="towards",attributes={})
        self.assertTrue(c.inputs.evaluate(0,())[0])
        states["person.test"].state="not_home"
        states["sensor.direction"].state="unavailable"
        self.assertIsNone(c.inputs.evaluate(1,())[0])
        call.assert_not_awaited()

    async def test_two_people_approaching_is_independently_confirmed(self):
        c,states,call=self.make(presence_entities=["person.first"],room_presence_entities=["binary_sensor.room"],
            proximity_distance_entity="sensor.first_distance",proximity_direction_entity="sensor.first_direction",
            proximity_second_distance_entity="sensor.second_distance",proximity_second_direction_entity="sensor.second_direction",
            proximity_distance_km=0.5,proximity_seconds=600,proximity_off_seconds=600)
        states["person.first"]=SimpleNamespace(state="home")
        states["binary_sensor.room"]=SimpleNamespace(state="off")
        states["sensor.first_distance"]=SimpleNamespace(state="0",attributes={"unit_of_measurement":"m"})
        states["sensor.first_direction"]=SimpleNamespace(state="arrived",attributes={})
        states["sensor.second_distance"]=SimpleNamespace(state="300",attributes={"unit_of_measurement":"m"})
        states["sensor.second_direction"]=SimpleNamespace(state="towards",attributes={})
        self.assertFalse(c.inputs.evaluate(0,())[0])
        self.assertFalse(c.inputs.evaluate(599,())[0])
        self.assertTrue(c.inputs.evaluate(600,())[0])
        states["sensor.second_direction"].state="away_from"
        self.assertTrue(c.inputs.evaluate(601,())[0])
        self.assertFalse(c.inputs.evaluate(1201,())[0])
        call.assert_not_awaited()

    async def test_native_hold_requests_follow_coordinator_and_never_dispatch_directly(self):
        c,states,call,unit=self.coordinated_scope(manual_override_enabled=True,manual_override_verified=True)
        states["sensor.room"]=self.room("21")
        states["climate.test"]=unit("heat",22)
        self.assertFalse(await c.manual.request_target("heat",24))
        self.assertTrue(c.arm())
        self.assertTrue(await c.manual.request_target("heat",24))
        call.assert_not_awaited()
        self.assertEqual(c.manual.hold.target,24)
        self.assertFalse(await c.manual.request_target("heat",41))
        self.assertEqual(c.manual.hold.target,24)
        await c._evaluate()
        self.assertEqual(c.attrs["heating_targets"]["climate.test"],24)
        self.assertGreaterEqual(c.attrs["cooling_targets"]["climate.ac"],26)
        c.hass.data["thermal_rhythm_master"].enabled=False
        c.pause_master()
        self.assertFalse(await c.manual.request_target("cool",25))
        self.assertIsNone(c.manual.hold.role)

    async def test_native_cooling_hold_accepts_only_consistent_physical_evidence(self):
        c,states,call,unit=self.coordinated_scope(manual_override_enabled=True,manual_override_verified=True)
        states["climate.ac"]=unit("cool",25)
        self.assertTrue(c.arm())
        self.assertTrue(await c.manual.request_target("cool",24))
        call.assert_not_awaited()
        states.pop("binary_sensor.heat_active")
        self.assertFalse(await c.manual.request_target("cool",23))
        self.assertEqual(c.manual.hold.target,24)

    async def test_recipient_preferences_override_channel_not_destinations(self):
        c,states,call=self.make(incident_mobile_services=["mobile_app_one","mobile_app_two"],
            incident_mobile_minimum="warning",incident_recipient_off=["mobile:mobile_app_one"],
            incident_recipient_critical=["mobile:mobile_app_two"])
        c.hass.services.has_service=lambda d,s: True
        self.assertEqual(c.incidents.routes(),[("mobile:mobile_app_one","off","mobile_app_one"),
            ("mobile:mobile_app_two","critical","mobile_app_two")])
        c.options["incident_recipient_advisory"]=["mobile:mobile_app_two"]
        self.assertEqual(c.incidents.routes(),[])
        call.assert_not_awaited()

    async def test_critical_notifications_never_enter_grouping_queue(self):
        c,states,call=self.make(incident_mobile_services=["mobile_app_test"],incident_group_related=True)
        c.hass.services.has_service=lambda d,s: True
        c.incidents.incident.severity="critical"
        c.incidents.incident.reason="physical_activity_conflict"
        with patch("custom_components.thermal_rhythm.incident_adapter.batcher") as grouping:
            await c.incidents.send("mobile:mobile_app_test","mobile_app_test","alert",c.monitor)
            grouping.assert_not_called()
        call.assert_awaited_once()
        self.assertEqual(c.incidents.delivery_status["mobile:mobile_app_test"],"submitted")

    async def test_warning_excludes_inactive_heat_backup_from_message(self):
        c,states,call=self.make(incident_mobile_services=["mobile_app_test"])
        c.hass.services.has_service=lambda d,s: True
        c.incidents.incident.severity="warning"
        c.incidents.incident.reason="equipment_failed"
        attrs={"incident_inactive_backup":"backup_heat","equipment_health":{
            "backup_heat":{"state":"failed","reason":"unavailable"},
            "primary_cool":{"state":"failed","reason":"unavailable"}}}
        await c.incidents.send("mobile:mobile_app_test","mobile_app_test","alert",c.monitor,attrs)
        message=call.await_args.args[2]["message"]
        self.assertIn("primary cool: unavailable",message)
        self.assertNotIn("backup heat: unavailable",message)

    async def test_activation_thresholds_use_existing_coordinator_without_unsafe_start(self):
        c,states,call,unit=self.coordinated_scope(activation_policy="outdoor",
            activation_outdoor_threshold_c=15,outdoor_temperature_entity="sensor.outside")
        states["sensor.room"]=self.room("28")
        states["sensor.outside"]=self.room("12")
        self.assertTrue(c.arm())
        await c._evaluate()
        self.assertEqual(c.attrs["hvac_decision_reason"],"outdoor_activation_threshold")
        call.assert_not_awaited()
        states.pop("sensor.outside")
        await c._evaluate()
        self.assertEqual(c.attrs["hvac_decision_reason"],"activation_outdoor_unknown")
        self.assertFalse(c.active_guard.armed)
        call.assert_not_awaited()

    async def test_migration_structural_limits_and_untrusted_review_labels(self):
        from custom_components.thermal_rhythm.migration import preview_import
        for raw in ("x: "+"["*30+"0"+"]"*30,
                    "x: "+'['+",".join(["0"]*4097)+']',
                    "a: &a [1]\nb: *a","a: !!str 1"):
            with self.assertRaises(ValueError):
                preview_import(raw,"climate.test")
        preview=preview_import('{"<img>":"untrusted","input_temperature_comfort_static":23}',"climate.test")
        self.assertEqual(preview.options["reference_temperature_c"],23)
        self.assertNotIn("<img>"," ".join(preview.review))

    async def test_safe_yaml_composition_preserves_duplicate_and_scalar_key_checks(self):
        from custom_components.thermal_rhythm.migration import preview_import
        for raw in ('a: 1\n"a": 2','x: {a: 1, a: 2}','true: 1','x: {1: 2}','x: {<<: {a: 1}}'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):
                preview_import(raw,"climate.test")
        preview=preview_import('input_temperature_comfort_static: 23\nunknown_field: "'+'['*30+'"',"climate.test")
        self.assertEqual(preview.options["reference_temperature_c"],23)
