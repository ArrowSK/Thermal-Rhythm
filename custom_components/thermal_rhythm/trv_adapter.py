"""Explicit native number calibration adapter, serialized with the heating writer."""
import asyncio
from homeassistant.const import UnitOfTemperature
from homeassistant.util.unit_conversion import TemperatureConverter
from .engine import finite_number
from .heating import CommandGuard
from .trv import calibration_offset, valve_target, maintenance_due

class TRVAdapter:
    def __init__(self,zone):
        self.z=zone
        self.o=zone.options
        self.guard=CommandGuard()
        self.status="disabled"
        self.last_attempt=None
        self.last_report=None
        self.last_maintenance=None

    def _number(self):
        entity=self.o.get("calibration_entity")
        if not entity or not entity.startswith("number."):
            return None
        return self.z.hass.states.get(entity)

    def calibration(self,state,room):
        number=self._number()
        if number is None or state is None or number.attributes.get("unit_of_measurement") not in ("°C","K"):
            return None
        raw=finite_number(state.attributes.get("current_temperature"))
        existing=finite_number(number.state)
        if raw is None or existing is None:
            return None
        measured=TemperatureConverter.convert(raw,self.z.unit,UnitOfTemperature.CELSIUS)
        value=calibration_offset(room,measured,existing,self.o["calibration_limit_c"],self.o["calibration_threshold_c"],self.o["calibration_sign"])
        attrs=number.attributes
        if value is None or any(finite_number(attrs.get(k)) is None for k in ("min","max","step")):
            return None
        from .rhythm import protected_target
        return protected_target(value,attrs["min"],attrs["max"],attrs["step"],
            lower=-self.o["calibration_limit_c"],upper=self.o["calibration_limit_c"]).target

    def arm(self):
        self.guard.stop()
        self.last_report=None
        if self.o["calibration_mode"]!="native":
            return True
        state=self._number()
        if not self.o["calibration_verified"] or state is None or not self.o.get("room_temperature_entity") or self.z.coordinator or self.z.bridge:
            return False
        return self.guard.arm(finite_number(state.state))

    def stop(self):
        self.guard.stop()

    async def evaluate(self,state,monitor,plan,now,allowed):
        """Return True if a calibration command is pending/sent; no parallel setpoint command."""
        if self.o["calibration_mode"]!="native" or not self.o["calibration_verified"]:
            return False
        if not allowed or not self.z.guard.armed:
            self.guard.stop()
            return False
        number=self._number()
        observed=finite_number(number.state) if number else None
        if not self.guard.armed or observed is None:
            self.z.guard.stop("calibration_unavailable")
            return True
        if not self.guard.inspect(observed,now):
            if not self.guard.armed:
                self.z.guard.stop("calibration_"+self.guard.status)
            return True
        if self.z.guard.pending is not None or not self.z.guard.inspect(finite_number(state.attributes.get("temperature")),now):
            return False
        if plan.reason not in ("comfort_schedule","adaptive_rhythm","forced_comfort","party"):
            return False
        if monitor.status!="normal":
            return False
        target=self.calibration(state,monitor.temperature_c)
        if target is None:
            self.z.guard.stop("calibration_unavailable")
            return True
        # A new independent measurement is required after each correction.
        _,report=self.z._temperature_report(self.o.get("room_temperature_entity"),self.o["sensor_max_age_minutes"]*60)
        if report is None or (self.last_report is not None and report<=self.last_report):
            return False
        if self.last_attempt is not None and now-self.last_attempt<self.o["calibration_interval_minutes"]*60:
            return False
        if self.z.guard.sent_at is not None and now-self.z.guard.sent_at<60:
            return False
        if self.guard.ready(target,observed,now):
            self.last_attempt,self.last_report=now,report
            try:
                async with asyncio.timeout(30):
                    await self.z.hass.services.async_call("number","set_value",
                        {"entity_id":self.o["calibration_entity"],"value":target},blocking=True)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.guard.stop("command_failed")
                self.z.guard.stop("calibration_command_failed")
            return True
        return False

    def diagnostics(self,state,monitor,plan,now):
        o=self.o
        calibration=self.calibration(state,monitor.temperature_c) if o["calibration_mode"]=="native" else None
        valve=valve_target(plan.target_c,monitor.temperature_c,o["valve_full_difference_c"],
            o["valve_max_percent"],o["valve_step_percent"],o["valve_curve"]) if plan.permits_write and o["valve_curve"]!="off" else None
        due=o["maintenance_enabled"] and maintenance_due(now,o["maintenance_weekday"],o["maintenance_time"])
        return {"recommended_calibration_offset":calibration,"calibration_status":self.guard.status,
                "recommended_valve_percent":valve,"valve_maintenance_due":due}
