"""Explicitly armed, single-attempt emergency heat for unconfirmed IR devices."""
from __future__ import annotations

import asyncio
import logging
from time import monotonic

from homeassistant.helpers.storage import Store
from homeassistant.const import UnitOfTemperature
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .resilience import FixedHeaterFailover, UnservedHeatWatch, UnverifiedHeatAttempt
from .rhythm import protected_target
from .engine import finite_number
from .restart import configuration_fingerprint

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
        self.recovery_report=None
        self.recovery_source=None
        self.off_baseline=None
        self.heat_sent_at=None
        self.heat_target=None
        self.heat_state_seen=False
        self.fixed_failover=FixedHeaterFailover()
        self.fixed_sent_at=None
        self.resume_authorized=False
        self.resume_requested=False
        self.restored_session=False
        self.saved_target=None
        self.stop_attempted=False

    async def load(self):
        try:
            if self.store is None:
                self.store=Store(self.hass,1,f"thermal_rhythm.emergency_ir.{self.z.entry.entry_id}")
            data=await self.store.async_load()
            if data is not None and (not isinstance(data,dict) or type(data.get("attempted")) is not bool):
                raise ValueError("Invalid emergency attempt state")
            if data is not None and type(data.get("resume_authorized",False)) is not bool:
                raise ValueError("Invalid backup authorization")
            if data is not None and type(data.get("stop_attempted",False)) is not bool:
                raise ValueError("Invalid backup shutdown record")
            # Never resume a partially sent operation after a reload or restart.
            self.attempt=UnverifiedHeatAttempt(attempt_recorded=data["attempted"] if data else False)
            # Retain unresolved attempts, but never restore permission against
            # an unknown or changed configuration.
            self.resume_authorized=bool(data and data.get("resume_authorized")
                and data.get("resume_configuration")==configuration_fingerprint(self.o))
            self.stop_attempted=bool(data and data.get("stop_attempted"))
            self.saved_target=(data.get("fixed_target") if data and data.get("fixed_entity")==self.o.get("backup_heat_entity") else None)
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
        self.recovery_report=None
        self.recovery_source=None
        self.off_baseline=None
        self.heat_sent_at=None
        self.heat_target=None
        self.heat_state_seen=False
        self.watch=UnservedHeatWatch()
        self.fixed_failover=FixedHeaterFailover()
        self.fixed_sent_at=None
        self.restored_session=False

    def eligible(self, *, require_cooling=True):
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
        cooling_safe=True
        if fixed and scope and any("cool" in roles for roles in scope.primary_roles.values()):
            if self.o.get("fixed_backup_reported_activity") and not self.o.get("cool_activity_entity"):
                # This is an assumed HA state, not independent physical proof.
                cooling_safe=True
            else:
                cooling_safe=self.z.health.value("cool_activity_entity",monotonic()) is False
            def reported_off(entity):
                current=self.hass.states.get(entity)
                if current is None or current.state!="off" or current.attributes.get("hvac_action") in ("cooling","drying"):
                    return False
                if not (self.o.get("fixed_backup_reported_activity") and not self.o.get("cool_activity_entity")):
                    return True
                reported=getattr(current,"last_reported",None) or getattr(current,"last_updated",None)
                if reported is None:
                    return False
                age=(dt_util.utcnow()-reported).total_seconds()
                restart=getattr(self.z,"restart",None)
                if restart is not None and restart.reported_cooling_allowed and current.attributes.get("assumed_state") is True:
                    return age>=0 and restart.reported_cooler(entity,current)
                return 0<=age<=self.o.get("activity_max_age_minutes",10)*60
            cooling_safe=cooling_safe and all(reported_off(entity)
                for entity,roles in scope.primary_roles.items() if "cool" in roles)
            # Explicit degraded-heating consent also permits an independently
            # authorized fixed reserve. Unknown cooling is not evidence of OFF.
            # A positive conflict still blocks any new reserve start.
            restart=getattr(self.z,"restart",None)
            if (not cooling_safe and self.resume_authorized and restart is not None
                    and restart.heat_only_allowed and not scope.cooling_conflict()):
                record=restart.pending
                quiet_checkpoint=(record is not None and
                    (record.get("cooling_reported_quiet") is True if record.get("heat_only") is True
                     else all(isinstance(record["equipment"].get(e),dict)
                              and record["equipment"][e].get("mode")=="off"
                              for e in scope.cooling_roles)))
                cooling_safe=bool(scope.heat_only and (scope.machine.armed or self.restored_session) or quiet_checkpoint)
        permitted_mode=(self.o.get("control_mode")=="emergency_only" or
            self.o.get("control_mode")=="standalone" and fixed)
        return bool(permitted_mode and backup_profile_ok
            and self.o.get("parallel_load_verified") and self.o.get("backup_heat_approved")
            and self.o.get("pet_guard") and self.o.get("room_temperature_entity")
            and self.o.get("failover_policy")=="automatic" and entity and scope
            and entity!=self.z.source and scope.capable({entity:frozenset(("heat",))})
            and self.z.health.power_ready and mains_safe
            and backup_fault_clear and (cooling_safe or not require_cooling)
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
        if self.o.get("emergency_fixed_heater") and self.attempt.attempt_recorded and not self.stop_attempted and self.saved_target is not None:
            state=self.hass.states.get(self.o["backup_heat_entity"])
            try:
                matches=state is not None and state.state=="heat" and abs(float(state.attributes.get("temperature"))-float(self.saved_target))<1e-6
            except (TypeError,ValueError):
                matches=False
            if matches:
                self.heat_target=float(self.saved_target)
                self.fixed_failover.owned=True
                self.status="heat_attempt_unconfirmed"
        return True

    async def persist(self):
        try:
            data={"attempted":self.attempt.attempt_recorded}
            if self.o.get("emergency_fixed_heater"):
                data.update(resume_authorized=self.resume_authorized,
                    resume_configuration=configuration_fingerprint(self.o),
                    fixed_target=self.heat_target if self.heat_target is not None else self.saved_target,
                    fixed_entity=self.o.get("backup_heat_entity"),stop_attempted=self.stop_attempted)
            await self.store.async_save(data)
            self.storage_ok=True
            return True
        except Exception:
            self.storage_ok=False
            self.stop("storage_unavailable")
            _LOGGER.exception("Emergency heating attempt could not be recorded")
            return False

    def permitted(self,monitor,*,cold=False,require_cooling=True):
        target=min(self.o["protected_max_c"],max(self.o["protected_min_c"],self.o["backup_heat_target_c"]))
        return bool(self.armed and self.storage_ok and self.z.dispatch_permitted
            and monitor.temperature_c is not None and (not cold or monitor.temperature_c<target) and self.eligible(require_cooling=require_cooling))

    @property
    def fixed_wait_seconds(self):
        started=self.fixed_failover.unavailable_since
        if self.status!="waiting_for_boiler" or started is None:
            return None
        return max(0,round(self.o["fixed_backup_delay_minutes"]*60-(monotonic()-started)))

    def _confirmed_cold(self,monitor,now):
        target=min(self.o["protected_max_c"],max(self.o["protected_min_c"],self.o["backup_heat_target_c"]))
        return self.watch.update(now,monitor.temperature_c,self.z.monitor_report,target,
            self.o["failed_start_minutes"]*60,source=self.z.monitor_source)=="temperature_unserved"

    def _clear_recovery(self):
        self.recovery_since=self.recovery_report=self.recovery_source=None

    def _confirmed_recovery(self,now):
        report=finite_number(self.z.monitor_report)
        source=self.z.monitor_source
        if report is None or not isinstance(source,str) or not source:
            self._clear_recovery()
            return False
        if (self.recovery_since is None or self.recovery_source!=source
                or now<self.recovery_since or report<self.recovery_report):
            self.recovery_since,self.recovery_report,self.recovery_source=now,report,source
        delay=self.o["recovery_observation_minutes"]*60
        return (now-self.recovery_since>=delay and report-self.recovery_report>=delay
                and report>self.recovery_report)

    async def evaluate(self,monitor):
        if not self.armed:
            return
        heater_managed=(self.o.get("emergency_fixed_heater") and (self.fixed_failover.owned or self.fixed_failover.start_pending or self.fixed_failover.stop_pending))
        heater=self.hass.states.get(self.o.get("backup_heat_entity")) if heater_managed else None
        if (heater_managed and (heater is None or heater.state in ("unknown","unavailable"))
                and self.storage_ok and self.z.dispatch_permitted):
            # Loss of communication is not evidence that the heater was
            # manually changed or switched off. Reconcile when it returns.
            self.fixed_failover.reset_recovery()
            self.status="emergency_conditions_unavailable"
            return
        if (self.o.get("emergency_fixed_heater") and monitor.temperature_c is None
                and self.storage_ok and self.z.dispatch_permitted
                and self.eligible(require_cooling=not heater_managed)):
            # Keep authorization and any ownership while readings are missing.
            # Do not let an unobserved outage count towards a later start.
            if not heater_managed:
                self.fixed_failover.unavailable_since=None
            self.fixed_failover.reset_recovery()
            self.status="emergency_conditions_unavailable"
            return
        if not self.permitted(monitor,require_cooling=not heater_managed):
            restart=getattr(self.z,"restart",None)
            scope=self.z.coordinator
            current=self.hass.states.get(self.o.get("backup_heat_entity"))
            transient=(restart is not None and restart.durable and scope is not None
                and (current is None or current.state in ("unknown","unavailable")
                    or monitor.temperature_c is None or not self.z.health.power_ready
                    or scope.cooling_conflict()
                    or restart.reported_cooling_allowed and restart.unavailable_reported_cooling()))
            if (self.o.get("emergency_fixed_heater") and restart is not None
                    and restart.durable and restart.enabled and self.resume_authorized
                    and self.storage_ok and self.z.dispatch_permitted and transient
                    and not scope.ownership_conflict() and not scope.failover.competing_writer()):
                # Retain authority but do not dispatch or count an unobserved
                # outage toward a later start. Recheck when evidence returns.
                self.fixed_failover.unavailable_since=None
                self.fixed_failover.reset_recovery()
                self.status="emergency_conditions_unavailable"
                return
            self.stop("emergency_conditions_unavailable")
            return
        if self.o.get("emergency_fixed_heater"):
            await self.evaluate_fixed(monitor)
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
            if self._confirmed_recovery(now) and self.attempt.attempt_recorded:
                self.attempt.reset_after_recovery(fresh_temperature=True,sustained_recovery=True)
                if await self.persist():
                    self.heat_sent_at=None
                    self.heat_target=None
                    self.heat_state_seen=False
                    self.status="armed"
            return
        self._clear_recovery()
        if not self._confirmed_cold(monitor,now):
            return
        state=self.hass.states.get(self.o["backup_heat_entity"])
        mode=state.state if state else "unknown"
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
            latest=self.z._monitor()
            if not self.permitted(latest,cold=True) or not self._confirmed_cold(latest,monotonic()):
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
            latest=self.z._monitor()
            if not self.permitted(latest,cold=True) or not self._confirmed_cold(latest,monotonic()):
                self.stop("emergency_conditions_unavailable")
                return
            self.status="heat_attempt_unconfirmed"
            self.heat_sent_at=now
            self.heat_target=choice.target
            await self.command("set_temperature",{"entity_id":self.o["backup_heat_entity"],"hvac_mode":"heat","temperature":choice.target})

    def _fixed_boiler_observation(self,boiler):
        """Reported boiler availability/action; never evidence of isolation."""
        if boiler is None or boiler.state in ("unknown","unavailable"):
            return False,None
        report=getattr(boiler,"last_reported",None) or getattr(boiler,"last_updated",None)
        age=(dt_util.utcnow()-report).total_seconds() if report else None
        action=boiler.attributes.get("hvac_action")
        if (age is None or not 0<=age<=self.o.get("activity_max_age_minutes",10)*60
                or action=="heating" and boiler.state!="heat"
                or action in ("cooling","drying")):
            return None,None
        return True,action

    async def evaluate_fixed(self, monitor):
        """Use boiler availability for a stationary heater's backup episode."""
        now=monotonic()
        boiler=self.hass.states.get(self.z.source)
        heater=self.hass.states.get(self.o["backup_heat_entity"])
        available,boiler_action=self._fixed_boiler_observation(boiler)
        heater_state=heater.state if heater is not None else "unavailable"
        target=min(self.o["protected_max_c"],max(self.o["protected_min_c"],self.o["backup_heat_target_c"]))
        plan=self.z._policy()
        recovery_target=(max(self.o["protected_min_c"],plan.target_c)
            if plan.permits_write and plan.target_c is not None else None)
        if self.stop_attempted and not self.fixed_failover.stop_pending:
            if heater_state=="off":
                self.stop_attempted=False
                self.attempt.attempt_recorded=False
                if await self.persist():
                    self.status="backup_stopped"
            else:
                self.status="previous_attempt_unconfirmed"
            return
        if self.attempt.attempt_recorded and not (self.fixed_failover.owned or self.fixed_failover.start_pending or self.fixed_failover.stop_pending):
            self.status="previous_attempt_unconfirmed"
            return
        if self.fixed_sent_at is not None and now-self.fixed_sent_at>=90 and (self.fixed_failover.start_pending or self.fixed_failover.stop_pending):
            self.stop("emergency_external_change")
            return
        if (self.fixed_failover.start_pending or self.fixed_failover.owned) and heater_state=="heat":
            try:
                matches=abs(float(heater.attributes.get("temperature"))-self.heat_target)<1e-6
            except (TypeError,ValueError):
                matches=False
            if not matches:
                if self.resume_authorized:
                    self.resume_authorized=False
                    await self.persist()
                self.stop("emergency_external_change")
                return
        action=self.fixed_failover.update(now,available=available,
            delay=self.o["fixed_backup_delay_minutes"]*60,heater_state=heater_state,
            room_c=monitor.temperature_c,target_c=recovery_target,start_below_c=target,
            boiler_action=boiler_action,
            recovery_delay=self.o["recovery_observation_minutes"]*60,
            room_report=self.z.monitor_report,room_source=self.z.monitor_source,
            permitted=self.permitted(monitor,require_cooling=not (self.fixed_failover.owned or self.fixed_failover.start_pending or self.fixed_failover.stop_pending)))
        if action in ("awaiting_start","backup_active_unconfirmed","waiting_for_recovery"):
            self.status="heat_attempt_unconfirmed"
        elif action=="awaiting_stop":
            self.status="stop_attempt_unconfirmed"
        elif action=="heater_unknown":
            self.status="emergency_conditions_unavailable"
        else:
            self.status=action
        if action=="backup_stopped":
            self.attempt.attempt_recorded=False
            self.stop_attempted=False
            self.fixed_sent_at=None
            await self.persist()
        elif action in ("manual_or_external_change","heater_not_available_for_control"):
            if self.resume_authorized:
                self.resume_authorized=False
                await self.persist()
            self.stop("emergency_external_change")
        elif action=="start_backup":
            attrs=heater.attributes if heater else {}
            cv=lambda value:TemperatureConverter.convert(value,UnitOfTemperature.CELSIUS,self.z.unit)
            choice=protected_target(cv(target),attrs.get("min_temp"),attrs.get("max_temp"),attrs.get("target_temp_step"),
                lower=cv(self.o["protected_min_c"]),upper=cv(self.o["protected_max_c"]),available=heater is not None)
            if choice.target is None:
                self.stop("unsupported_backup_target")
                return
            self.attempt.attempt_recorded=True
            self.heat_target=choice.target
            if not await self.persist():
                return
            latest_monitor=self.z._monitor()
            if not self.permitted(latest_monitor,cold=True):
                if self.permitted(latest_monitor):
                    # The room warmed while recording the intent; no command
                    # was sent, so preserve the outage timer and allow a later attempt.
                    self.attempt.attempt_recorded=False
                    self.heat_target=None
                    if await self.persist():
                        self.status="waiting_for_cold"
                else:
                    self.stop("emergency_conditions_unavailable")
                return
            current_boiler=self.hass.states.get(self.z.source)
            if current_boiler is not None and current_boiler.state not in ("unknown","unavailable"):
                self.attempt.attempt_recorded=False
                await self.persist()
                self.fixed_failover.unavailable_since=None
                self.status="normal"
                return
            self.fixed_failover.start_pending=True
            self.fixed_sent_at=now
            self.status="heat_attempt_unconfirmed"
            await self.command("set_temperature",{"entity_id":self.o["backup_heat_entity"],"hvac_mode":"heat","temperature":choice.target},cold=True)
        elif action=="stop_backup":
            self.stop_attempted=True
            if not await self.persist():
                return
            current=self.hass.states.get(self.o["backup_heat_entity"])
            try:
                unchanged=current is not None and current.state=="heat" and abs(float(current.attributes.get("temperature"))-self.heat_target)<1e-6
            except (TypeError,ValueError):
                unchanged=False
            if not self.permitted(self.z._monitor(),require_cooling=False) or not unchanged:
                self.stop("emergency_external_change")
                return
            current_boiler=self.hass.states.get(self.z.source)
            current_available,current_action=self._fixed_boiler_observation(current_boiler)
            current_plan=self.z._policy()
            current_room=self.z._monitor().temperature_c
            current_target=(max(self.o["protected_min_c"],current_plan.target_c)
                if current_plan.permits_write and current_plan.target_c is not None else None)
            recovery_confirmed=(current_available is True
                and self.fixed_failover.recovery_confirmed(monotonic(),room_c=current_room,
                    target_c=current_target,start_below_c=target,
                    boiler_action=current_action,
                    recovery_delay=self.o["recovery_observation_minutes"]*60,
                    room_report=self.z.monitor_report,room_source=self.z.monitor_source))
            if not recovery_confirmed:
                self.stop_attempted=False
                self.fixed_failover.reset_recovery()
                await self.persist()
                self.status="heat_attempt_unconfirmed"
                return
            self.fixed_failover.stop_pending=True
            self.fixed_sent_at=now
            self.status="stop_attempt_unconfirmed"
            await self.command("set_hvac_mode",{"entity_id":self.o["backup_heat_entity"],"hvac_mode":"off"},cold=False,require_cooling=False)

    async def command(self,service,data,*,cold=True,require_cooling=True):
        if not self.permitted(self.z._monitor(),cold=cold,require_cooling=require_cooling):
            self.stop("emergency_conditions_unavailable")
            return
        try:
            async with asyncio.timeout(30):
                await self.hass.services.async_call("climate",service,data,blocking=True)
        except Exception:
            self.stop("emergency_command_failed")
            _LOGGER.exception("Emergency heating command failed; it will not be retried automatically")
