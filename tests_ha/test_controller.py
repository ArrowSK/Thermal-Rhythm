"""Isolated adapter tests with real HA imports and fake states/services; no physical devices."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.const import UnitOfTemperature
from custom_components.thermal_rhythm.controller import ZoneController
from custom_components.thermal_rhythm.config_flow import _options_schema
from custom_components.thermal_rhythm.const import DEFAULTS, CONF_REFERENCE_C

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
        entry = SimpleNamespace(data={"climate_entity":"climate.test", CONF_REFERENCE_C:22},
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
