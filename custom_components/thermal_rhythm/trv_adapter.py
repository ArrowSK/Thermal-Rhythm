"""Explicit native number calibration adapter, serialized with the heating writer."""
import asyncio
from homeassistant.const import UnitOfTemperature
from homeassistant.util.unit_conversion import TemperatureConverter
from .engine import finite_number
from .heating import CommandGuard, same
from .rhythm import protected_target
from homeassistant.util import dt as dt_util
import logging

_LOGGER=logging.getLogger(__name__)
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
        self.store=None
        self.storage_ready=False
        self.maintenance_until=None
        self.maintenance_quiet_until=None
        self.maintenance_status="not_requested"

    @property
    def native_kind(self):
        return "calibration" if self.o["calibration_mode"]=="native" else "valve" if self.o["valve_control"] else None

    def _number(self,kind="calibration"):
        entity=self.o.get(kind+"_entity")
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

    def native_valve(self,decision,monitor):
        number=self._number("valve")
        if number is None or number.attributes.get("unit_of_measurement")!="%" or decision.target is None:
            return None
        target_c=TemperatureConverter.convert(decision.target,self.z.unit,UnitOfTemperature.CELSIUS)
        value=valve_target(target_c,monitor.temperature_c,self.o["valve_full_difference_c"],
            self.o["valve_max_percent"],self.o["valve_step_percent"],self.o["valve_curve"])
        if value is None:
            return None
        # A local thermostat, not this adapter, must retain ultimate authority.
        if self.o["pet_guard"] and monitor.status=="too_cold":
            value=self.o["valve_max_percent"]
        elif self.o["pet_guard"] and monitor.status=="too_hot":
            value=0
        attrs=number.attributes
        lo,hi,step=map(finite_number,(attrs.get("min"),attrs.get("max"),attrs.get("step")))
        if lo!=0 or hi is None or hi>100 or hi<=0 or step is None or step<=0:
            return None
        return protected_target(value,lo,hi,step,lower=0,upper=self.o["valve_max_percent"]).target

    async def async_load(self):
        if not self.o["maintenance_native"]:
            return
        try:
            from homeassistant.helpers.storage import Store
            self.store=Store(self.z.hass,1,"thermal_rhythm.maintenance."+self.z.entry.entry_id)
            value=await self.store.async_load()
            if value is not None and not isinstance(value,dict):
                return
            self.last_maintenance=value.get("last_attempt") if value else None
            self.maintenance_quiet_until=finite_number(value.get("quiet_until")) if value else None
            if value and "quiet_until" in value and self.maintenance_quiet_until is None:
                return
            self.storage_ready=True
        except Exception:
            self.storage_ready=False
            _LOGGER.exception("Thermal Rhythm maintenance history unavailable")

    def arm(self):
        self.guard.stop()
        self.last_report=None
        kind=self.native_kind
        if self.o["valve_control"] and self.o["calibration_mode"]!="off":
            return False
        if self.o["maintenance_native"]:
            entity=self.o.get("maintenance_button_entity","")
            state=self.z.hass.states.get(entity)
            if (kind or self.o["calibration_mode"]!="off" or (self.maintenance_quiet_until is not None and dt_util.utcnow().timestamp()<self.maintenance_quiet_until) or not self.o["maintenance_enabled"] or not self.o["maintenance_verified"]
                    or not self.storage_ready or not entity.startswith("button.") or state is None
                    or state.state in ("unavailable","unknown") or not self.o.get("room_temperature_entity")
                    or self.z.coordinator or self.z.bridge):
                return False
        if not kind:
            return True
        state=self._number(kind)
        if not self.o[kind+"_verified"] or state is None or not self.o.get("room_temperature_entity") or self.z.coordinator or self.z.bridge:
            return False
        entity=self.o[kind+"_entity"]
        if entity in [self.o.get(k) for k in ("comfort_temperature_entity","eco_temperature_entity","party_temperature_entity","window_temperature_entity","comfort_fallback_entity","eco_fallback_entity")]:
            return False
        return self.guard.arm(finite_number(state.state))

    def stop(self):
        self.guard.stop()

    async def evaluate(self,state,monitor,plan,decision,now,allowed):
        """Return True if a calibration command is pending/sent; no parallel setpoint command."""
        kind=self.native_kind
        if self.maintenance_until is not None and now<self.maintenance_until:
            self.z.guard.inspect(finite_number(state.attributes.get("temperature")),now)
            return True
        if self.o["maintenance_native"] and not kind:
            return await self.maintenance(state,monitor,plan,decision,now,allowed)
        if not kind or not self.o[kind+"_verified"]:
            return False
        if not allowed or not self.z.guard.armed:
            self.guard.stop()
            return False
        number=self._number(kind)
        observed=finite_number(number.state) if number else None
        if not self.guard.armed or observed is None:
            self.z.guard.stop(kind+"_unavailable")
            return True
        if not self.guard.inspect(observed,now):
            if not self.guard.armed:
                self.z.guard.stop(kind+"_"+self.guard.status)
            return True
        if self.z.guard.pending is not None or not self.z.guard.inspect(finite_number(state.attributes.get("temperature")),now):
            return False
        if kind=="calibration":
            if not self.z.inputs.calibration_allowed():
                return False
            if plan.reason not in ("comfort_schedule","adaptive_rhythm","forced_comfort","party") or monitor.status!="normal":
                return False
            target=self.calibration(state,monitor.temperature_c)
        else:
            # Update setpoint first; never operate a valve against a pending target.
            if not same(finite_number(state.attributes.get("temperature")),decision.target):
                return False
            target=self.native_valve(decision,monitor)
        if target is None:
            self.z.guard.stop("calibration_unavailable")
            return True
        # A new independent measurement is required after each correction.
        _,report=self.z._temperature_report(self.o.get("room_temperature_entity"),self.o["sensor_max_age_minutes"]*60)
        if report is None or (self.last_report is not None and report<=self.last_report):
            return False
        if self.last_attempt is not None and now-self.last_attempt<self.o[kind+"_interval_minutes"]*60:
            return False
        if self.z.guard.sent_at is not None and now-self.z.guard.sent_at<60:
            return False
        from .coordinated import conflicts
        if self.z.dispatch_permitted and self.z.guard.armed and not conflicts(self.z.hass,self.z.entry,self.o) and self.guard.ready(target,observed,now):
            self.last_attempt,self.last_report=now,report
            try:
                async with asyncio.timeout(30):
                    await self.z.hass.services.async_call("number","set_value",
                        {"entity_id":self.o[kind+"_entity"],"value":target},blocking=True)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.guard.stop("command_failed")
                self.z.guard.stop(kind+"_command_failed")
            return True
        return False

    async def maintenance(self,state,monitor,plan,decision,now,allowed):
        """At most one stored attempt per local ISO week; no invented acknowledgement."""
        if not allowed or not self.z.guard.armed or not self.storage_ready or not self.o["maintenance_verified"]:
            return False
        if not self.z.guard.inspect(finite_number(state.attributes.get("temperature")),now):
            return self.z.guard.pending is not None
        if not same(finite_number(state.attributes.get("temperature")),decision.target) or monitor.status!="normal" or plan.reason in ("window_open","suspected_ventilation"):
            return False
        local=dt_util.now()
        if not maintenance_due(local,self.o["maintenance_weekday"],self.o["maintenance_time"]):
            return False
        iso=local.isocalendar()
        key=f"{iso.year}-W{iso.week}"
        if self.last_maintenance==key:
            return False
        entity=self.o.get("maintenance_button_entity","")
        button=self.z.hass.states.get(entity)
        if not entity.startswith("button.") or button is None or button.state=="unavailable":
            self.maintenance_status="button_unavailable"
            return False
        # Record before sending, so a failed or uncertain request cannot be retried on restart.
        try:
            quiet_until=dt_util.utcnow().timestamp()+self.o["maintenance_duration_minutes"]*60+30
            await self.store.async_save({"last_attempt":key,"quiet_until":quiet_until})
        except Exception:
            self.storage_ready=False
            self.maintenance_status="history_unavailable"
            return False
        self.last_maintenance=key
        self.maintenance_quiet_until=quiet_until
        if not self.z.dispatch_permitted or not self.z.guard.armed:
            self.maintenance_status="cancelled_before_dispatch"
            return True
        # Recheck the live safety policy after the asynchronous storage write.
        live=self.z.hass.states.get(self.z.source)
        self.z._environment(live)
        current=self.z._policy()
        actual=self.z._monitor()
        desired=self.z._recommendation(live,current)
        self.z.health.update(current,actual)
        from .coordinated import conflicts
        if (conflicts(self.z.hass,self.z.entry,self.o) or self.z.health.failed("heat")
                or not self.z._eligible(live) or not current.permits_write or actual.status!="normal"
                or current.reason in ("window_open","suspected_ventilation")
                or not self.z._peer_clear() or not self.z.health.power_ready
                or not same(finite_number(live.attributes.get("temperature")),desired.target)
                or not self.z.guard.inspect(finite_number(live.attributes.get("temperature")),now)):
            self.maintenance_status="cancelled_before_dispatch"
            return True
        self.maintenance_until=now+self.o["maintenance_duration_minutes"]*60+30
        self.maintenance_status="requested_unverified"
        try:
            async with asyncio.timeout(30):
                await self.z.hass.services.async_call("button","press",{"entity_id":entity},blocking=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            self.maintenance_status="request_failed_or_uncertain"
            self.z.guard.stop("maintenance_command_failed")
        return True

    def diagnostics(self,state,monitor,plan,now):
        o=self.o
        calibration=self.calibration(state,monitor.temperature_c) if o["calibration_mode"]=="native" else None
        valve=valve_target(plan.target_c,monitor.temperature_c,o["valve_full_difference_c"],
            o["valve_max_percent"],o["valve_step_percent"],o["valve_curve"]) if plan.permits_write and o["valve_curve"]!="off" else None
        due=o["maintenance_enabled"] and maintenance_due(now,o["maintenance_weekday"],o["maintenance_time"])
        return {"recommended_calibration_offset":calibration,"calibration_status":self.guard.status,
                "recommended_valve_percent":valve,"valve_control_status":self.guard.status if self.native_kind=="valve" else "advisory",
                "valve_maintenance_due":due,"valve_maintenance_status":self.maintenance_status}
