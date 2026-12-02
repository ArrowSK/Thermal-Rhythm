"""Isolated adapter tests with real HA imports and fake states/services; no physical devices."""
import unittest
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.const import UnitOfTemperature
from custom_components.thermal_rhythm.controller import ZoneController
from custom_components.thermal_rhythm.config_flow import _options_schema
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
            config=SimpleNamespace(units=SimpleNamespace(temperature_unit=UnitOfTemperature.CELSIUS)),
            states=SimpleNamespace(get=states.get),
            services=SimpleNamespace(async_call=AsyncMock()),
        )
        entry = SimpleNamespace(entry_id="test_entry", title="Test", data={"climate_entity":"climate.test", CONF_REFERENCE_C:22},
                                options={"control_mode":mode, **options})
        controller = ZoneController(hass, entry)
        controller.request = MagicMock()
        return controller, states, hass.services.async_call

    async def test_observe_never_writes(self):
        c, states, call = self.make()
        self.assertFalse(c.arm())
        await c._evaluate()
        self.assertEqual(c.value,22)
        call.assert_not_awaited()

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

    async def test_native_alerts_and_notification_transitions(self):
        c, states, call = self.make(room_temperature_entity="sensor.room", temperature_notifications=True)
        c.entry.runtime_data = c
        low = TemperatureAlert(c.entry,"low","low")
        high = TemperatureAlert(c.entry,"high","high")
        fault = TemperatureAlert(c.entry,"fault","fault")
        with patch("custom_components.thermal_rhythm.controller.persistent_notification.async_create") as create, patch("custom_components.thermal_rhythm.controller.persistent_notification.async_dismiss") as dismiss:
            states["sensor.room"] = self.room("18")
            await c._evaluate()
            self.assertTrue(low.is_on)
            self.assertFalse(high.is_on)
            self.assertFalse(fault.is_on)
            await c._evaluate()
            create.assert_called_once()
            states["sensor.room"] = self.room("22")
            await c._evaluate()
            self.assertFalse(low.is_on)
            dismiss.assert_called_once()
            states.pop("sensor.room")
            await c._evaluate()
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

    async def test_coordinated_observe(self):
        c,states,call,_=self.coordinated_scope("observe")
        self.assertFalse(c.arm())
        await c._evaluate()
        self.assertEqual(c.attrs["requested_hvac_mode"],"cool")
        self.assertEqual(c.attrs["cooling_targets"]["climate.ac"],25)
        call.assert_not_awaited()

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
