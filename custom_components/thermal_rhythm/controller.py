"""HA adapter: observe by default; explicitly armed, heat-setpoint-only control."""
from __future__ import annotations

import asyncio
from datetime import time, timedelta
from time import monotonic
import logging

from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.const import UnitOfTemperature
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import CONF_CLIMATE, CONF_REFERENCE_C, DEFAULTS, MODE_STANDALONE, OPTIONAL_ENTITIES
from .engine import finite_number, reference_target
from .heating import CommandGuard, in_period, policy

_LOGGER = logging.getLogger(__name__)

class ZoneController:
    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.options = {**DEFAULTS, **entry.data, **entry.options}
        if "eco_temperature_c" not in entry.options:
            self.options["eco_temperature_c"] = min(self.options[CONF_REFERENCE_C], self.options["eco_temperature_c"])
        self.source = self.options[CONF_CLIMATE]
        self.guard = CommandGuard()
        self.listeners = []
        self.unsub = []
        self.closed = False
        self.task = None
        self.dirty = False
        self.lock = asyncio.Lock()
        self.value = None
        self.attrs = {}
        self.unit = hass.config.units.temperature_unit

    @callback
    def start(self):
        entities = {self.source, *self.options["presence_entities"], *self.options["window_entities"]}
        entities.update(self.options[k] for k in OPTIONAL_ENTITIES if self.options.get(k))
        self.unsub = [
            async_track_state_change_event(self.hass, list(entities), self.request),
            async_track_time_interval(self.hass, self.request, timedelta(seconds=30)),
        ]
        self.request()

    @callback
    def stop(self):
        self.closed = True
        self.guard.stop("unloaded")
        for unsub in self.unsub:
            unsub()
        if self.task and not self.task.done():
            self.task.cancel()

    @callback
    def subscribe(self, listener):
        self.listeners.append(listener)
        return lambda: self.listeners.remove(listener)

    @callback
    def request(self, *_):
        if self.closed:
            return
        self.dirty = True
        if self.task is None or self.task.done():
            self.task = self.hass.async_create_task(self._run())

    def _state(self, entity_id, default="unknown"):
        if not entity_id:
            return default
        state = self.hass.states.get(entity_id)
        return state.state if state else "unknown"

    def _eligible(self, state):
        if state is None or state.state != "heat":
            return False
        attrs = state.attributes
        try:
            supported = int(attrs.get("supported_features", 0))
        except (ValueError, TypeError):
            return False
        return bool(supported & ClimateEntityFeature.TARGET_TEMPERATURE) and finite_number(attrs.get("temperature")) is not None

    def _policy(self):
        o = self.options
        if o.get("schedule_entity"):
            s = self._state(o["schedule_entity"])
            scheduled = {"on": True, "off": False}.get(s)
        elif o["daily_schedule"]:
            try:
                scheduled = in_period(dt_util.now().time(), time.fromisoformat(o["comfort_start"]), time.fromisoformat(o["comfort_end"]))
            except (TypeError, ValueError):
                scheduled = None
        else:
            scheduled = True
        return policy(o[CONF_REFERENCE_C], o["eco_temperature_c"], scheduled=scheduled,
            presence=tuple(self._state(x) for x in o["presence_entities"]),
            windows=tuple(self._state(x) for x in o["window_entities"]),
            season=self._state(o.get("season_entity"), "on"),
            hold=self._state(o.get("hold_entity"), "off"), profile=o["profile"])

    @callback
    def arm(self):
        state = self.hass.states.get(self.source)
        if (self.closed or self.options["control_mode"] != MODE_STANDALONE
                or not self._eligible(state) or not self._policy().permits_write
                or self.task is not None and not self.task.done()):
            return False
        result = self.guard.arm(finite_number(state.attributes.get("temperature")))
        self.request()
        return result

    @callback
    def disarm(self):
        self.guard.stop()
        self.request()

    async def _run(self):
        while self.dirty and not self.closed:
            self.dirty = False
            async with self.lock:
                await self._evaluate()

    async def _evaluate(self):
        state = self.hass.states.get(self.source)
        attrs = state.attributes if state else {}
        observed = finite_number(attrs.get("temperature"))
        plan = self._policy()
        self.unit = self.hass.config.units.temperature_unit
        requested = (TemperatureConverter.convert(plan.target_c, UnitOfTemperature.CELSIUS, self.unit)
                     if plan.target_c is not None else None)
        decision = reference_target(requested, attrs.get("min_temp"), attrs.get("max_temp"),
                                    attrs.get("target_temp_step"),
                                    available=state is not None and state.state not in ("unknown", "unavailable"))
        self.value = decision.target
        now = monotonic()
        if self.guard.armed:
            if not self._eligible(state) or self.options["control_mode"] != MODE_STANDALONE:
                self.guard.stop("not_in_heat_mode")
            elif not plan.permits_write or decision.target is None:
                self.guard.stop(plan.reason if not plan.permits_write else decision.reason)
            elif self.guard.ready(decision.target, observed, now):
                # No await between the current-state check and service dispatch.
                try:
                    async with asyncio.timeout(30):
                        await self.hass.services.async_call("climate", "set_temperature",
                            {"entity_id": self.source, "temperature": decision.target}, blocking=True)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.guard.stop("command_failed")
                    _LOGGER.exception("Thermal Rhythm stopped after a failed temperature command")
        self.attrs = {
            "control_mode": self.options["control_mode"],
            "armed": self.guard.armed,
            "control_status": self.guard.status,
            "reason": plan.reason,
            "device_limit_reason": decision.reason,
            "source_entity": self.source,
            "source_hvac_mode": state.state if state else None,
            "observed_target": observed,
            "observed_target_low": finite_number(attrs.get("target_temp_low")),
            "observed_target_high": finite_number(attrs.get("target_temp_high")),
            "observed_room_temperature": finite_number(attrs.get("current_temperature")),
            "reference_temperature_c": self.options[CONF_REFERENCE_C],
        }
        for listener in tuple(self.listeners):
            listener()
