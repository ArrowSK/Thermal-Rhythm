"""Explicitly armed, single-attempt emergency heat for unconfirmed IR devices."""
from __future__ import annotations

import asyncio
import logging
from time import monotonic

from homeassistant.helpers.storage import Store
from homeassistant.const import UnitOfTemperature
from homeassistant.util.unit_conversion import TemperatureConverter

from .resilience import UnservedHeatWatch, UnverifiedHeatAttempt
from .rhythm import protected_target

_LOGGER=logging.getLogger(__name__)


class EmergencyIR:
    """No hidden arming and no assumed IR state treated as physical evidence."""
    def __init__(self,zone):
        self.z=zone
        self.o=zone.options
        self.hass=zone.hass
        self.store=None
        self.storage_ok=False
        self.armed=False
        self.status="disarmed"
        self.watch=UnservedHeatWatch()
        self.attempt=UnverifiedHeatAttempt()
        self.recovery_since=None
        self.off_baseline=None
        self.heat_sent_at=None
        self.heat_target=None
        self.heat_state_seen=False

    async def load(self):
        try:
            if self.store is None:
                self.store=Store(self.hass,1,f"thermal_rhythm.emergency_ir.{self.z.entry.entry_id}")
            data=await self.store.async_load()
            if data is not None and (not isinstance(data,dict) or type(data.get("attempted")) is not bool):
                raise ValueError("Invalid emergency attempt state")
            # Never resume a partially sent operation after a reload or restart.
            self.attempt=UnverifiedHeatAttempt(attempt_recorded=data["attempted"] if data else False)
            self.storage_ok=True
        except Exception:
            self.storage_ok=False
            self.status="storage_unavailable"
            _LOGGER.exception("Emergency heating attempt storage is unavailable")

    def stop(self,reason="disarmed"):
        self.armed=False
        self.status=reason
        self.attempt.stop_requested_at=None
        self.recovery_since=None
        self.off_baseline=None
        self.heat_sent_at=None
        self.heat_target=None
        self.heat_state_seen=False
        self.watch=UnservedHeatWatch()

    def eligible(self):
        entity=self.o.get("backup_heat_entity")
        scope=self.z.coordinator
        state=self.hass.states.get(entity) if entity else None
        modes=set(state.attributes.get("hvac_modes",[])) if state else set()
        fixed=(self.o.get("emergency_fixed_heater") is True and state is not None
            and state.attributes.get("assumed_state") is not True and "heat" in modes
            and modes <= {"heat","off"})
        fault_key=self.o.get("backup_heat_fault_entity")
        backup_fault_clear=not fault_key or self.z.health.value("backup_heat_fault_entity",monotonic()) is False
        mains_key=self.o.get("mains_power_entity")
        mains_safe=not mains_key or self.z.health.value("mains_power_entity",monotonic()) is True
        backup_profile_ok=fixed if self.o.get("emergency_fixed_heater") else self.o.get("emergency_ir_unverified")
        return bool(self.o.get("control_mode")=="emergency_only" and backup_profile_ok
            and self.o.get("parallel_load_verified") and self.o.get("backup_heat_approved")
            and self.o.get("pet_guard") and self.o.get("room_temperature_entity")
            and self.o.get("failover_policy")=="automatic" and entity and scope
            and entity!=self.z.source and scope.capable({entity:frozenset(("heat",))})
            and self.z.health.power_ready and mains_safe
            and backup_fault_clear
            and not scope.ownership_conflict() and not scope.failover.competing_writer())

    def arm(self):
        if self.armed:
            return False
        if not self.storage_ok:
            self.status="storage_unavailable"
            return False
        if not self.z.dispatch_permitted:
            self.status="master_paused"
            return False
        if not self.eligible():
            self.status="emergency_setup_or_ownership"
            return False
        if self.z._monitor().temperature_c is None:
            self.status="emergency_conditions_unavailable"
            return False
        self.armed=True
        self.status="previous_attempt_unconfirmed" if self.attempt.attempt_recorded else "armed"
        return True

    async def persist(self):
        try:
            await self.store.async_save({"attempted":self.attempt.attempt_recorded})
            self.storage_ok=True
            return True
        except Exception:
            self.storage_ok=False
            self.stop("storage_unavailable")
            _LOGGER.exception("Emergency heating attempt could not be recorded")
            return False

    def permitted(self,monitor,*,cold=False):
        target=min(self.o["protected_max_c"],max(self.o["protected_min_c"],self.o["backup_heat_target_c"]))
        return bool(self.armed and self.storage_ok and self.z.dispatch_permitted
            and monitor.temperature_c is not None and (not cold or monitor.temperature_c<target) and self.eligible())

    async def evaluate(self,monitor):
        if not self.armed:
            return
        if not self.permitted(monitor):
            self.stop("emergency_conditions_unavailable")
            return
        now=monotonic()
        if (self.attempt.stop_requested_at is not None
                and now-self.attempt.stop_requested_at>(self.o["compressor_off_minutes"]+self.o["shutdown_timeout_minutes"])*60):
            self.stop("emergency_attempt_expired")
            return
        if self.heat_sent_at is not None:
            state=self.hass.states.get(self.o["backup_heat_entity"])
            try:
                reported=state is not None and state.state=="heat" and abs(float(state.attributes.get("temperature"))-self.heat_target)<1e-6
            except (TypeError,ValueError):
                reported=False
            if reported:
                self.heat_state_seen=True
            elif self.heat_state_seen or now-self.heat_sent_at>=90:
                self.stop("emergency_external_change")
                return
        target=min(self.o["protected_max_c"],max(self.o["protected_min_c"],self.o["backup_heat_target_c"]))
        if monitor.temperature_c>=target:
            self.watch=UnservedHeatWatch()
        if monitor.temperature_c>=target+0.5:
            self.recovery_since=now if self.recovery_since is None else self.recovery_since
            if self.attempt.attempt_recorded and now-self.recovery_since>=self.o["recovery_observation_minutes"]*60:
                self.attempt.reset_after_recovery(fresh_temperature=True,sustained_recovery=True)
                if await self.persist():
                    self.heat_sent_at=None
                    self.heat_target=None
                    self.heat_state_seen=False
                    self.status="armed"
            return
        self.recovery_since=None
        cold=self.watch.update(now,monitor.temperature_c,self.z.monitor_report,target,
            self.o["failed_start_minutes"]*60,source=self.z.monitor_source,require_new_report=False)
        if cold!="temperature_unserved":
            return
        state=self.hass.states.get(self.o["backup_heat_entity"])
        mode=state.state if state else "unknown"
        if self.o.get("emergency_fixed_heater") and not self.attempt.attempt_recorded:
            # A heater has no cooling compressor to stop. Never interrupt an
            # already operating heater or silently take over its thermostat.
            if mode!="off":
                self.stop("emergency_external_change")
                return
            attrs=state.attributes if state else {}
            cv=lambda value:TemperatureConverter.convert(value,UnitOfTemperature.CELSIUS,self.z.unit)
            choice=protected_target(cv(target),attrs.get("min_temp"),attrs.get("max_temp"),attrs.get("target_temp_step"),
                lower=cv(self.o["protected_min_c"]),upper=cv(self.o["protected_max_c"]),available=state is not None)
            if choice.target is None:
                self.stop("unsupported_backup_target")
                return
            if not self.attempt.record_stop(now) or not self.attempt.record_heat(now,0) or not await self.persist():
                return
            if not self.permitted(self.z._monitor(),cold=True):
                self.stop("emergency_conditions_unavailable")
                return
            self.status="heat_attempt_unconfirmed"
            self.heat_sent_at=now
            self.heat_target=choice.target
            await self.command("set_temperature",{"entity_id":self.o["backup_heat_entity"],"hvac_mode":"heat","temperature":choice.target})
            return
        if self.attempt.stop_requested_at is not None and mode!="off":
            if mode==self.off_baseline and now-self.attempt.stop_requested_at<90:
                return
            self.stop("emergency_external_change")
            return
        action=self.attempt.next_action(now,opted_in=self.o["emergency_ir_unverified"],armed=self.armed,
            master_enabled=self.z.dispatch_permitted,valid_temperature=True,sustained_cold=True,
            supported=self.z.coordinator.capable({self.o["backup_heat_entity"]:frozenset(("heat",))}),
            exclusive_owner=not self.z.coordinator.ownership_conflict() and not self.z.coordinator.failover.competing_writer(),
            load_verified=self.o["parallel_load_verified"],reported_mode=mode,
            dwell_seconds=self.o["compressor_off_minutes"]*60)
        if action=="equipment_unavailable":
            self.stop("emergency_conditions_unavailable")
            return
        if action=="persist_attempt_before_off":
            self.off_baseline=mode
            if not self.attempt.record_stop(now) or not await self.persist():
                return
            if not self.permitted(self.z._monitor(),cold=True):
                self.stop("emergency_conditions_unavailable")
                return
            self.status="off_attempt_unconfirmed"
            await self.command("set_hvac_mode",{"entity_id":self.o["backup_heat_entity"],"hvac_mode":"off"})
        elif action=="send_heat_once":
            current=self.hass.states.get(self.o["backup_heat_entity"])
            attrs=current.attributes if current else {}
            cv=lambda value:TemperatureConverter.convert(value,UnitOfTemperature.CELSIUS,self.z.unit)
            choice=protected_target(cv(target),attrs.get("min_temp"),attrs.get("max_temp"),attrs.get("target_temp_step"),
                lower=cv(self.o["protected_min_c"]),upper=cv(self.o["protected_max_c"]),available=current is not None)
            if choice.target is None:
                self.stop("unsupported_backup_target")
                return
            if not self.attempt.record_heat(now,self.o["compressor_off_minutes"]*60) or not await self.persist():
                return
            if not self.permitted(self.z._monitor(),cold=True):
                self.stop("emergency_conditions_unavailable")
                return
            self.status="heat_attempt_unconfirmed"
            self.heat_sent_at=now
            self.heat_target=choice.target
            await self.command("set_temperature",{"entity_id":self.o["backup_heat_entity"],"hvac_mode":"heat","temperature":choice.target})

    async def command(self,service,data):
        if not self.permitted(self.z._monitor(),cold=True):
            self.stop("emergency_conditions_unavailable")
            return
        try:
            async with asyncio.timeout(30):
                await self.hass.services.async_call("climate",service,data,blocking=True)
        except Exception:
            self.stop("emergency_command_failed")
            _LOGGER.exception("Emergency heating command failed; it will not be retried automatically")
