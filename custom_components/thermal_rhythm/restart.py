"""Opt-in restart authorization with separate stationary-reserve recovery.

No actuator calls. Native absolute heating commands can be reconciled from
fresh reported state; ambiguous commands never authorize writes or replay.
"""
import asyncio
import hashlib
import json
import logging
from time import monotonic

from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .coordinated import _claims
from .dependency_audit import live_dependencies
from .engine import finite_number
from .heating import same

_LOGGER=logging.getLogger(__name__)
MAX_AGE_SECONDS=1800
COMMAND_SETTLE_SECONDS=90
RESTART_MISMATCH_SETTLE_SECONDS=120
RECOVERY_WARNING_SECONDS=600
RECOVERY_REFRESH_SECONDS=60


def configuration_fingerprint(options):
    """Bind the permission to the effective configuration, not just an entity."""
    # The disabled new option must not invalidate an existing v1.2.10
    # authorization. Enabling it deliberately changes the fingerprint.
    effective=dict(options)
    if effective.get("modulating_boiler") is False:
        effective.pop("modulating_boiler")
    if effective.get("allow_reported_cooling_recovery") is False:
        effective.pop("allow_reported_cooling_recovery")
    if effective.get("allow_heat_resume_after_ac_off") is False:
        effective.pop("allow_heat_resume_after_ac_off")
    payload=json.dumps(effective,sort_keys=True,separators=(",",":"),allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


class RestartRestore:
    def __init__(self,zone):
        self.z=zone
        self.store=None
        self.pending=None
        self.stopping=False
        self.generation=0
        self.status="disabled"
        self.journal_pending=False
        # The user's permission is independent of the runtime guard and
        # command journal. Only an explicit switch action grants new authority.
        self.auto_requested=False
        self.awaiting_initial_arm=False
        self.mismatch_candidate=None
        self.mismatch_since=None
        self.waiting_since=None
        self.refresh_at=None
        self.refresh_task=None
        self.ac_wait=None
        self.ac_feedback_losses=0
        self.legacy_checkpoint=False

    @property
    def auto_mode(self):
        return self.enabled and self.supported and self.durable

    @property
    def enabled(self):
        return self.z.options.get("resume_after_restart") is True

    @property
    def durable(self):
        scope=self.z.coordinator
        return bool(scope and scope.failover.fixed_heater_parallel)

    @property
    def supported(self):
        o=self.z.options
        # A stationary reserve retains its own independent ownership protocol.
        return (o["control_mode"]=="standalone" and (not self.z.health.backups or self.durable)
                and o["calibration_mode"]=="off" and not o["valve_control"]
                and not o["maintenance_native"] and not o["maintenance_enabled"]
                and not o["fan_entities"] and not o.get("profile_script"))

    @property
    def heat_only_allowed(self):
        """Explicit opt-in for separate appliances and protected native standby."""
        scope=self.z.coordinator
        o=self.z.options
        return bool(self.enabled and self.supported and self.durable and scope
            and o.get("allow_heat_only_recovery") is True and o["equipment_mode"]=="combined"
            and o["pet_guard"] and o["heat_standby_policy"]=="protected"
            and scope.heating_roles and scope.cooling_roles
            and len(scope.heating_roles)+len(scope.cooling_roles)==len(scope.primary_roles))

    @property
    def reported_emergency_allowed(self):
        """Separate consent for best-effort emergency recovery of an assumed cooler."""
        o=self.z.options
        scope=self.z.coordinator
        return bool(self.heat_only_allowed and o.get("allow_reported_emergency_recovery") is True
            and o.get("fixed_backup_reported_activity") and o.get("pet_guard_cross_season")
            and not o.get("cool_activity_entity") and len(scope.cooling_roles)==1
            and not any(o.get(k) for k in ("profile_script","profile_fan","profile_swing","profile_preset")))

    @property
    def reported_cooling_allowed(self):
        """Explicit ordinary (not just emergency) assumed-state consent."""
        o=self.z.options
        scope=self.z.coordinator
        return bool(self.heat_only_allowed and o.get("allow_reported_cooling_recovery") is True
            and o.get("fixed_backup_reported_activity") and o.get("pet_guard_cross_season")
            and not o.get("cool_activity_entity") and len(scope.cooling_roles)==1
            and not any(o.get(k) for k in ("profile_script","profile_fan","profile_swing","profile_preset")))

    def reported_cooler(self,entity,state):
        """A usable software state, never independent physical evidence."""
        return bool(self.reported_cooling_allowed and entity in self.z.coordinator.cooling_roles
            and state is not None and state.state in ("off","cool")
            and state.attributes.get("assumed_state") is True
            and state.attributes.get("restored") is not True
            and state.attributes.get("hvac_action") not in ("heating","drying","fan")
            and not (state.state=="off" and state.attributes.get("hvac_action")=="cooling")
            and (state.state=="off" or finite_number(state.attributes.get("temperature")) is not None))

    def _valid_record(self,value):
        return (isinstance(value,dict) and value.get("authorized") is True
                and value.get("configuration")==configuration_fingerprint(self.z.options)
                and finite_number(value.get("at")) is not None
                and value["at"]<=dt_util.utcnow().timestamp()
                and isinstance(value.get("equipment"),dict) and bool(value["equipment"])
                and isinstance(value.get("dependencies"),list)
                and type(value.get("command_pending")) is bool)

    async def _prepare_durable_recovery(self,value,*,after_fault=False):
        self._clear_mismatch()
        if not self._valid_record(value):
            if value:
                await self._reject("checkpoint_rejected")
            return False
        if value["command_pending"] and not self._valid_intent(value):
            self.status="unresolved_command"
            return True
        if value.get("recovery_pending") is True and value.get("recovery_readonly") is not True:
            self.status="unresolved_recovery"
            return True
        # A read-only recovery can be attempted again; all dispatches first
        # replace this marker with a write-ahead command record.
        value={**value,"recovery_pending":True,"recovery_readonly":True}
        if after_fault:
            value["evidence_not_before"]=dt_util.utcnow().timestamp()
        await self.store.async_save(value)
        self.pending=value
        self.journal_pending=True
        self.status="waiting_for_fresh_evidence"
        return True

    async def begin_auto(self):
        """Persist Auto before an initial arm; no actuator can run yet."""
        if not self.auto_mode or self.store is None:
            return False
        if self.auto_requested:
            return True
        try:
            generation=self.generation
            await self.store.async_save({"auto_requested":True,"awaiting_initial_arm":True,
                "configuration":configuration_fingerprint(self.z.options)})
            if generation!=self.generation:
                await self.revoke()
                return False
            self.auto_requested=True
            self.awaiting_initial_arm=True
            self.status="waiting_for_initial_arm"
            return True
        except Exception:
            self.status="storage_unavailable"
            _LOGGER.exception("Thermal Rhythm Auto permission could not be saved")
            return False

    async def block_auto(self,status):
        """Keep the visible permission, but require explicit OFF/ON review.

        Never discard an interrupted command and then infer a clean initial arm.
        """
        self.cancel()
        self.awaiting_initial_arm=False
        if not self.auto_requested:
            return await self.revoke()
        try:
            await self.store.async_save({"auto_requested":True,"auto_blocked":True,
                "configuration":configuration_fingerprint(self.z.options),"blocked_reason":status})
            self.status=status
            return True
        except Exception:
            self.status="storage_unavailable"
            _LOGGER.exception("Thermal Rhythm blocked Auto state could not be saved")
            return False

    def unavailable_native_heating(self):
        scope=self.z.coordinator
        if not scope:
            return []
        return [entity for entity in scope.heating_roles
                if (state:=self.z.hass.states.get(entity)) is None or state.state in ("unknown","unavailable")]

    def unavailable_reported_cooling(self):
        scope=self.z.coordinator
        if not self.reported_cooling_allowed:
            return []
        season,_,cool=scope._season()
        # Also recover a lost active cooling report in winter; an unknown
        # previously active cooler cannot be treated as stopped.
        active_or_pending=(not scope.heat_only or self.pending is not None and
            any(v.get("mode")=="cool" for e,v in self.pending.get("equipment",{}).items() if e in scope.cooling_roles))
        if not (active_or_pending or cool and season!="winter" or self.z.monitor.temperature_c is not None
                and self.z.monitor.temperature_c>self.z.options["protected_max_c"]):
            return []
        return [entity for entity in scope.cooling_roles
                if (state:=self.z.hass.states.get(entity)) is None or state.state in ("unknown","unavailable")
                or state.attributes.get("restored") is True]

    def recovery_in_progress(self):
        z=self.z
        return bool(self.auto_mode and self.auto_requested and z.master_enabled and z.configuration_current
            and (not z.active_guard.armed and (self.pending is not None or self.awaiting_initial_arm)
                 or z.active_guard.armed and (self.unavailable_native_heating() or self.unavailable_reported_cooling())))

    def recovery_waiting(self,now):
        """Measure continuous failure, not time since HA boot."""
        waiting=self.recovery_in_progress()
        if not waiting:
            self.waiting_since=None
            return False
        if self.waiting_since is None:
            self.waiting_since=now
        return now-self.waiting_since>=RECOVERY_WARNING_SECONDS

    def request_refresh(self):
        """Ask HA to refresh native equipment; never issue a blind mode change."""
        z=self.z
        now=monotonic()
        if (not self.recovery_in_progress() or not z.dispatch_permitted
                or self.refresh_task is not None and not self.refresh_task.done()
                or self.refresh_at is not None and now-self.refresh_at<RECOVERY_REFRESH_SECONDS):
            return
        scope=z.coordinator
        entities=[]
        for entity in set(scope.heating_roles)|set(self.unavailable_reported_cooling()):
            state=z.hass.states.get(entity)
            if entity in scope.heating_roles and state is not None and state.attributes.get("assumed_state") is True:
                continue
            report=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
            if (state is None or state.state in ("unknown","unavailable") or state.attributes.get("restored") is True
                    or report is None or (dt_util.utcnow()-report).total_seconds()>z.options["activity_max_age_minutes"]*60
                    or self.status=="waiting_for_command_reconciliation"):
                entities.append(entity)
        if not entities or not z.hass.services.has_service("homeassistant","update_entity"):
            return
        self.refresh_at=now
        generation=self.generation
        async def refresh():
            try:
                if generation!=self.generation or not z.dispatch_permitted or not self.auto_requested:
                    return
                async with asyncio.timeout(15):
                    await z.hass.services.async_call("homeassistant","update_entity",{"entity_id":entities},blocking=True)
            except Exception:
                _LOGGER.debug("Native heating refresh did not complete; recovery will retry",exc_info=True)
        self.refresh_task=z.hass.async_create_task(refresh())

    async def try_initial_arm(self):
        """Re-evaluate an explicitly enabled but not yet started zone."""
        z=self.z
        if (not self.auto_mode or not self.auto_requested or not self.awaiting_initial_arm
                or self.pending is not None or z.active_guard.armed or not z.dispatch_permitted
                or monotonic()-z.loaded_at<z.options["startup_delay_seconds"]):
            return
        scope=z.coordinator
        if self.legacy_checkpoint:
            # Previously rejected 1.2.8 records lost the old ownership
            # baseline. Rebuild only if no potentially active dependency is
            # found and the absolute-command settlement window has elapsed.
            dependencies=self._dependencies()
            if (monotonic()-z.loaded_at<COMMAND_SETTLE_SECONDS or dependencies is None
                    or any(not ref[1].startswith("automation.") or ref[2]!="off" for ref in dependencies)
                    or dependencies and not z.options["dependency_review_confirmed"]):
                return
        z._refresh_monitor()
        if not z._monitor_allows_write(z._monitor()):
            return
        if self._snapshot() is None:
            # Unknown cooling is not proof of OFF. A new authorization may
            # narrow only on explicitly accepted and fresh reported quiet.
            if (not self.heat_only_allowed or scope.cooling_conflict()
                    or not scope.cooling_reported_quiet() or self._snapshot(heat_only=True) is None):
                return
            # Unlike recovery from a settled journal, initial arming has
            # no earlier quiet checkpoint. Require a current reported OFF.
            for entity in scope.cooling_roles:
                state=z.hass.states.get(entity)
                report=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
                if (state is None or state.attributes.get("restored") is True
                        or report is None or not 0<=dt_util.utcnow().timestamp()-report.timestamp()<=z.options["activity_max_age_minutes"]*60):
                    return
            scope.heat_only=True
            scope.heat_only_since=dt_util.utcnow().timestamp()
        if z.arm(restoring=True):
            if not await self.checkpoint():
                z.active_guard.stop("restart_storage_unavailable")
                await self.block_auto(self.status)
            else:
                self.awaiting_initial_arm=False
                self.legacy_checkpoint=False
                self.status="checkpoint_saved"
        elif scope.heat_only:
            scope.heat_only=False
            scope.heat_only_since=None

    def can_wait_for_ac(self):
        """Only an already settled heat-only session can enter this path."""
        z=self.z
        scope=z.coordinator
        m=scope.machine
        reserve=z.emergency
        fixed=reserve.fixed_failover
        if not (z.options.get("allow_heat_resume_after_ac_off") is True
                and self.heat_only_allowed and self.auto_requested and self.store
                and z.options.get("fixed_backup_reported_activity") and z.options.get("pet_guard_cross_season")
                and not z.options.get("cool_activity_entity") and len(scope.cooling_roles)==1
                and not any(z.options.get(k) for k in ("profile_script","profile_fan","profile_swing","profile_preset"))
                and scope.heat_only and m.armed and z.dispatch_permitted and z.health.power_ready
                and self.status in ("checkpoint_saved","restored_heat_only") and not self.journal_pending
                and not (m.pending or m.stopping_role or scope.profile_pending or scope.failover.selected
                         or scope.failover.waiting_fault or scope.ownership_conflict())
                and reserve.armed and reserve.resume_authorized and reserve.storage_ok
                and not (fixed.owned or fixed.start_pending or fixed.stop_pending or reserve.attempt.attempt_recorded)):
            return False
        state=z.hass.states.get(next(iter(scope.cooling_roles)))
        return bool(state and state.state in ("heat","cool","dry","fan_only","auto","heat_cool")
                    and state.attributes.get("assumed_state") is True and not state.attributes.get("restored"))

    async def wait_for_ac(self):
        """Keep the original checkpoint in memory only. Reboot requires review."""
        z=self.z
        generation=self.generation
        started=dt_util.utcnow().timestamp()
        losses=self.ac_feedback_losses
        try:
            record=await self.store.async_load()
        except Exception:
            record=None
        if generation!=self.generation or not self.auto_requested:
            return
        if not await self.block_auto("heat_only_cooling_conflict"):
            return
        if (generation+1!=self.generation or losses!=self.ac_feedback_losses or not self.auto_requested or not z.dispatch_permitted
                or not self._valid_record(record) or record.get("command_pending") is not False
                or record.get("heat_only") is not True or record.get("cooling_reported_quiet") is not True
                or record.get("recovery_pending") or record.get("auto_requested") is not True):
            return
        self.pending={**record,"evidence_not_before":started}
        self.ac_wait={"started":started,"off_since":None,"changed":None,"losses":losses}
        self.status="waiting_for_ac_off"

    def ac_off_ready(self):
        z=self.z
        scope=z.coordinator
        wait=self.ac_wait
        state=z.hass.states.get(next(iter(scope.cooling_roles)))
        if (wait["losses"]!=self.ac_feedback_losses or state is None or state.state in ("unknown","unavailable")
                or state.attributes.get("assumed_state") is not True or state.attributes.get("restored")
                or not z.dispatch_permitted or not z.emergency.resume_authorized
                or not z.emergency.storage_ok or scope.ownership_conflict()):
            self.cancel()
            self.status="heat_only_cooling_conflict"
            return False
        now=dt_util.utcnow().timestamp()
        changed=state.last_changed.timestamp()
        report=state.last_reported.timestamp()
        if (state.state!="off" or scope.cooling_conflict() or changed<=wait["started"]
                or not changed<=report<=now or now-report>z.options["activity_max_age_minutes"]*60):
            wait["off_since"]=None
            self.status="waiting_for_ac_off"
            return False
        if wait["off_since"] is None or wait["changed"]!=changed:
            wait.update(off_since=monotonic(),changed=changed)
        self.status="waiting_for_ac_settlement"
        delay=60*max(5,z.options["changeover_minutes"],z.options["compressor_off_minutes"])
        return (monotonic()-wait["off_since"]>=delay and scope.fixed_reserve_off_fresh()
                and z.health.power_ready and z.emergency.eligible() and not z.emergency.attempt.attempt_recorded
                and self._snapshot(after=wait["started"],heat_only=True)==self.pending["equipment"])

    async def defer_after_fault(self):
        """Retain a settled authorization through a recoverable live fault."""
        if not (self.enabled and self.durable and self.supported and self.store):
            return False
        try:
            return await self._prepare_durable_recovery(await self.store.async_load(),after_fault=True)
        except Exception:
            self.pending=None
            self.status="storage_unavailable"
            _LOGGER.exception("Thermal Rhythm fault recovery journal unavailable")
            return True

    async def load(self,first_setup):
        if not self.enabled:
            return
        if not self.supported:
            self.status="unsupported"
            return
        try:
            self.store=Store(self.z.hass,1,"thermal_rhythm.restart."+self.z.entry.entry_id)
            value=await self.store.async_load()
            if self.durable:
                self.status="no_checkpoint"
                matching=isinstance(value,dict) and value.get("configuration")==configuration_fingerprint(self.z.options)
                explicit=matching and value.get("auto_requested") is True
                self.auto_requested=bool(explicit or first_setup and self._valid_record(value))
                if not matching or not first_setup and not explicit:
                    await self.store.async_save({})
                    return
                if explicit and value.get("auto_blocked") is True:
                    if value.get("blocked_reason")=="checkpoint_changed" and "equipment" not in value:
                        # Migrate the old lossy mismatch record as a pending
                        # request, never as restored authority. Other ambiguous
                        # command/review blocks remain untouched.
                        self.awaiting_initial_arm=True
                        self.legacy_checkpoint=True
                        self.status="waiting_for_initial_arm"
                    else:
                        self.status=value.get("blocked_reason") or "auto_review_required"
                    return
                if explicit and value.get("awaiting_initial_arm") is True and "equipment" not in value:
                    self.awaiting_initial_arm=True
                    self.status="waiting_for_initial_arm"
                    return
                await self._prepare_durable_recovery(value,after_fault=not first_setup)
                return
            if value is not None:
                # Consume the checkpoint BEFORE considering any command.
                # A subsequent crash cannot replay a consumed authorization.
                await self.store.async_save({})
            self.status="no_checkpoint"
            if not value:
                return
            at=finite_number(value.get("at")) if isinstance(value,dict) else None
            if (first_setup and self.z.master_enabled and at is not None
                    and 0<=dt_util.utcnow().timestamp()-at<=MAX_AGE_SECONDS
                    and value.get("configuration")==configuration_fingerprint(self.z.options)
                    and isinstance(value.get("equipment"),dict) and value["equipment"]
                    and isinstance(value.get("dependencies"),list)):
                self.pending=value
                self.status="waiting_for_fresh_evidence"
            else:
                self.status="checkpoint_rejected"
        except Exception:
            self.pending=None
            self.store=None
            self.status="storage_unavailable"
            _LOGGER.exception("Thermal Rhythm restart checkpoint unavailable")

    def cancel(self):
        self.ac_wait=None
        self._clear_mismatch()
        self.generation+=1
        if self.pending is not None:
            self.pending=None
            self.status="cancelled"

    async def revoke(self):
        """Explicit pause/disarm can invalidate a checkpoint during shutdown."""
        self.cancel()
        self.auto_requested=False
        self.awaiting_initial_arm=False
        self.legacy_checkpoint=False
        if (self.stopping or self.durable) and self.store is not None:
            try:
                await self.store.async_save({})
                self.journal_pending=False
                self.status="revoked"
            except Exception:
                self.status="storage_unavailable"
                _LOGGER.exception("Thermal Rhythm restart checkpoint could not be revoked")
                return False
        return True

    async def _reject(self,status):
        # A rejected journal must not regain authorization on a later reboot
        # merely because external equipment or dependencies revert.
        if self.auto_requested and self.z.master_enabled and self.z.configuration_current:
            await self.block_auto(status)
        elif await self.revoke():
            self.status=status

    def _snapshot(self,after=None,*,baseline=False,heat_only=False):
        z=self.z
        scope=z.coordinator
        roles=(scope.heating_roles if heat_only else scope.primary_roles) if scope else {z.source:{"heat"}}
        result={}
        for entity,allowed in roles.items():
            state=z.hass.states.get(entity)
            # An assumed IR mode does not establish physical shutdown after
            # an outage. Only independent, fresh inactive evidence can do so.
            reported=self.reported_cooler(entity,state)
            assumed_allowed=reported or (self.durable and allowed==frozenset(("cool",))
                and state is not None and state.state=="off"
                and scope is not None and scope.independent_cooling_off(after))
            if (state is None or state.state not in ("off",*allowed)
                    or state.attributes.get("assumed_state") is True and not assumed_allowed
                    or state.attributes.get("restored") is True):
                return None
            report=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
            if report is None:
                return None
            stamp=report.timestamp()
            age=dt_util.utcnow().timestamp()-stamp
            # A one-way controller need not periodically re-report unchanged
            # software state. Retain its real timestamp; native evidence
            # and independent sensors still require fresh reports.
            if age<0 or (not reported and (age>z.options["activity_max_age_minutes"]*60
                    or after is not None and stamp<after)):
                return None
            target=finite_number(state.attributes.get("temperature")) if state.state!="off" else None
            if state.state!="off" and target is None:
                return None
            if baseline:
                if scope:
                    old=scope.machine.baseline.get(entity)
                    if old is None or old.mode!=state.state or (state.state!="off" and not same(old.target,target)):
                        return None
                elif state.state!="heat" or not same(z.guard.baseline,target):
                    return None
            result[entity]={"mode":state.state,"target":target}
        return result

    def _valid_intent(self,record):
        """Recognize only absolute native heating commands on saved equipment."""
        intent=record.get("command_intent")
        scope=self.z.coordinator
        if not isinstance(intent,dict) or not scope:
            return False
        entity=intent.get("entity")
        expected=intent.get("expected")
        role=("heat" if entity in scope.heating_roles else "cool" if self.reported_cooling_allowed and entity in scope.cooling_roles
              and intent.get("reported_absolute") is True else None) if isinstance(entity,str) else None
        return (role is not None
            and entity in record["equipment"] and isinstance(expected,dict)
            and set(expected)=={"mode","target"}
            and (expected["mode"]=="off" and expected["target"] is None
                 or expected["mode"]==role and finite_number(expected["target"]) is not None))

    def _command_intent(self,command,evidence):
        if not command or not self.z.coordinator:
            return None
        domain,service,data=command
        entity=data.get("entity_id")
        if domain!="climate" or not isinstance(entity,str) or entity not in evidence:
            return None
        role="heat" if entity in self.z.coordinator.heating_roles else "cool" if self.reported_cooler(entity,self.z.hass.states.get(entity)) else None
        if role is None:
            return None
        if service=="set_hvac_mode" and data.get("hvac_mode")=="off":
            expected={"mode":"off","target":None}
        elif (service=="set_temperature" and data.get("hvac_mode",evidence[entity]["mode"])==role
                and finite_number(data.get("temperature")) is not None):
            expected={"mode":role,"target":finite_number(data["temperature"])}
        else:
            return None
        return {"entity":entity,"expected":expected,**({"reported_absolute":True} if role=="cool" else {})}

    def _dependencies(self):
        audit=live_dependencies(self.z.hass,_claims(self.z.options))
        if audit.get("unavailable_indexes"):
            return None
        if self.durable:
            result=[]
            for ref in audit["references"]:
                consumer=self.z.hass.states.get(ref["consumer"])
                if consumer is None or consumer.state in ("unknown","unavailable"):
                    return None
                result.append([ref["entity_id"],ref["consumer"],consumer.state])
            return sorted(result)
        return sorted([r["entity_id"],r["consumer"]] for r in audit["references"])

    async def capture(self):
        """Run before HA stops integrations; close permission before awaiting."""
        z=self.z
        if self.store is None or not self.enabled or not self.supported:
            return
        if self.durable:
            self.stopping=True
            return
        permitted=z.dispatch_permitted
        self.stopping=True
        generation=self.generation
        async with z.lock:
            guard=z.active_guard
            scope=z.coordinator
            if (not permitted or not z.master_enabled or not z.configuration_current
                    or not z.external_controller_clear() or not z.custom_condition_clear
                    or not z.explicit_hold_clear or not z._policy().permits_write
                    or z.closed or not guard.armed or guard.pending is not None
                    or scope and (scope.profile_pending is not None or scope.machine.stopping_role
                                  or scope.failover.selected or scope.failover.waiting_fault)
                    or not z._monitor_allows_write(z._monitor()) or not z.health.power_ready
                    or generation!=self.generation):
                return
            evidence=self._snapshot(baseline=True)
            dependencies=self._dependencies()
            if evidence is None or dependencies is None:
                return
            if dependencies and not z.options["dependency_review_confirmed"]:
                return
            try:
                record={"at":dt_util.utcnow().timestamp(),
                        "configuration":configuration_fingerprint(z.options),
                        "equipment":evidence,"dependencies":dependencies}
                await self.store.async_save(record)
                if (generation!=self.generation or not z.master_enabled
                        or not z.configuration_current or not z.external_controller_clear()
                        or not z.custom_condition_clear or not z.explicit_hold_clear or not guard.armed or z.closed):
                    await self.store.async_save({})
                    self.status="cancelled"
                else:
                    self.status="checkpoint_saved"
            except Exception:
                self.status="storage_unavailable"
                _LOGGER.exception("Thermal Rhythm restart checkpoint could not be saved")

    def _clear_mismatch(self):
        self.mismatch_candidate=None
        self.mismatch_since=None

    def _ownership_compatible(self,saved,current):
        if saved==current:
            return True
        if not self.auto_mode or not self.auto_requested:
            return False
        previous={(row[0],row[1]):row[2] for row in saved}
        # Removed dependencies cannot issue writes. A known consumer that is
        # now OFF, or a new disabled automation, is not active competition.
        # New scripts and newly active consumers still block recovery.
        return all(previous.get((entity,consumer))==state
                   or state=="off" and ((entity,consumer) in previous or consumer.startswith("automation."))
                   for entity,consumer,state in current)

    def wait_detail(self):
        missing=self.unavailable_native_heating()+self.unavailable_reported_cooling()
        if missing:
            return "No current report from "+", ".join(missing)
        if self.mismatch_candidate and self.mismatch_candidate[0]=="dependencies":
            saved=self.pending.get("dependencies",[]) if self.pending else []
            current=self.mismatch_candidate[1]
            changed=[f"{row[1]} ({row[2]})" for row in current if row not in saved]
            return "Changed dependencies: "+", ".join(changed[:4]) if changed else "Waiting for dependency reconciliation"
        if self.status=="waiting_for_command_reconciliation":
            return "Waiting for equipment reports and the command settlement window"
        return self.z.last_arm_failure

    def _native_heating_drift(self,saved,evidence):
        """Only native heat-only members may differ from a settled journal.

        Ownership, cooling and pending unknown actions remain independent gates.
        The fresh snapshot has already excluded restored/assumed heater reports.
        """
        if not self.auto_mode or not self.auto_requested:
            return False
        if set(saved)!=set(evidence):
            return False
        changed={entity for entity in evidence if evidence[entity]!=saved[entity]}
        allowed=set(self.z.coordinator.heating_roles)
        allowed.update(e for e in self.z.coordinator.cooling_roles if self.reported_cooler(e,self.z.hass.states.get(e)))
        return bool(changed and changed<=allowed)

    async def _confirm_mismatch(self,kind,evidence):
        """Keep the original journal while startup reports settle; no writes."""
        if not self.durable:
            await self._reject("checkpoint_changed")
            return
        candidate=(kind,evidence)
        now=monotonic()
        if candidate!=self.mismatch_candidate:
            self.mismatch_candidate=candidate
            self.mismatch_since=now
        self.status="waiting_for_checkpoint_match"
        if now-self.mismatch_since>=RESTART_MISMATCH_SETTLE_SECONDS:
            if kind=="dependencies":
                # Keep the original ownership baseline and retry indefinitely.
                # A changed dependency is not permission to adopt new owners.
                self.status="waiting_for_ownership"
            else:
                # Do not let an uncertain cooling-side report become an
                # operator-only latch. Retain the journal and retry.
                self.status="waiting_for_checkpoint_match"

    async def try_restore(self):
        z=self.z
        record=self.pending
        if record is None:
            return
        if (not self.enabled or not self.supported or not z.master_enabled or not z.configuration_current
                or z.active_guard.armed
                or not self.durable and not 0<=dt_util.utcnow().timestamp()-record["at"]<=MAX_AGE_SECONDS):
            await self._reject("checkpoint_rejected")
            return
        if self.ac_wait is not None and not self.ac_off_ready():
            return
        if not z.dispatch_permitted:
            return
        if monotonic()-z.loaded_at<z.options["startup_delay_seconds"]:
            return
        scope=z.coordinator
        heat_only=record.get("heat_only") is True
        after=max(record["at"],finite_number(record.get("evidence_not_before")) or record["at"])
        evidence=None if heat_only else self._snapshot(after=after)
        saved=record["equipment"]
        if evidence is None and record.get("command_pending") and record.get("command_intent",{}).get("reported_absolute"):
            # Never narrow away an interrupted cooler command. Wait for its
            # software state and reconcile the absolute request first.
            self.status="waiting_for_cooling_reconciliation"
            return
        if heat_only or evidence is None and self.heat_only_allowed:
            if not self.heat_only_allowed:
                await self._reject("checkpoint_rejected")
                return
            # A full checkpoint may narrow to primary heat only. Never infer
            # physical cooling shutdown or silently expand a narrowed record.
            quiet=(record.get("cooling_reported_quiet") is True if heat_only else
                   all(isinstance(saved.get(e),dict) and saved[e].get("mode")=="off"
                       for e in scope.cooling_roles))
            if scope.cooling_conflict() or not (quiet or scope.independent_cooling_off(after)):
                self.status="waiting_for_cooling_reconciliation"
                return
            heat_only=True
            saved={e:v for e,v in saved.items() if e in scope.heating_roles}
            evidence=self._snapshot(after=after,heat_only=True)
        self.status="waiting_for_fresh_evidence"
        if evidence is None:
            self._clear_mismatch()
            return
        dependencies=self._dependencies()
        if dependencies is None:
            self._clear_mismatch()
            return
        if not self._ownership_compatible(record["dependencies"],dependencies):
            await self._confirm_mismatch("dependencies",dependencies)
            return
        if record.get("command_pending") is True:
            if not self._valid_intent(record):
                self.cancel()
                self.status="unresolved_command"
                return
            intent=record["command_intent"]
            expected={**saved,intent["entity"]:intent["expected"]}
            if intent.get("reported_absolute"):
                # The IR result is not physically acknowledged. Wait out the
                # normal settlement window and recalculate from the current
                # software state. Do not replay old commands or toggle power.
                if dt_util.utcnow().timestamp()<record["at"]+COMMAND_SETTLE_SECONDS:
                    self.status="waiting_for_command_reconciliation"
                    return
                if not self.reported_cooler(intent["entity"],z.hass.states.get(intent["entity"])) or not self._native_heating_drift(saved,evidence) and evidence not in (saved,expected):
                    self.status="waiting_for_cooling_reconciliation"
                    return
            elif evidence==expected:
                # The native equipment reports the journaled result. Adopt the
                # observed baseline, never resend the interrupted command.
                pass
            elif evidence==saved:
                # A non-applied command may still be in flight. Require a new
                # report after the normal acknowledgement timeout has elapsed.
                settled=max(after,record["at"]+COMMAND_SETTLE_SECONDS)
                if self._snapshot(after=settled,heat_only=heat_only)!=saved:
                    self.status="waiting_for_command_reconciliation"
                    return
            elif self._native_heating_drift(saved,evidence):
                # An absolute native command is safe to reconcile from a new
                # report after its acknowledgement window. Do not replay the
                # old intent: the ordinary controller recalculates demand.
                settled=max(after,record["at"]+COMMAND_SETTLE_SECONDS)
                if self._snapshot(after=settled,heat_only=heat_only)!=evidence:
                    self.status="waiting_for_command_reconciliation"
                    return
            else:
                await self._reject("checkpoint_changed")
                return
        elif evidence!=saved and not self._native_heating_drift(saved,evidence):
            await self._confirm_mismatch("equipment",evidence)
            return
        self._clear_mismatch()
        if self.durable:
            z._refresh_monitor()
        room=z.hass.states.get(z.monitor_source) if z.monitor_source else None
        # A valid independent room sample need not be newer than a boiler
        # command failure: the monitor already rejects restored/stale samples.
        # The equipment itself must still report after the journal/fault.
        if self.durable and (room is None or room.attributes.get("restored") is True
                or z.monitor_report is None):
            return
        if not z._monitor_allows_write(z._monitor()):
            return
        if scope is not None:
            scope.heat_only=heat_only
            scope.heat_only_since=dt_util.utcnow().timestamp() if heat_only else None
        if z.arm(restoring=True):
            self.ac_wait=None
            self.pending=None
            if self.durable:
                # Persist the new baseline before allowing the normal planner
                # to dispatch any recalculated target.
                generation=self.generation
                if not await self.checkpoint() or generation!=self.generation or not z.dispatch_permitted:
                    z.active_guard.stop("restart_storage_unavailable")
                    if generation==self.generation:
                        await self.block_auto("storage_unavailable")
                    return
            self.status="restored_heat_only" if heat_only else "restored"
        elif scope is not None:
            scope.heat_only=False
            scope.heat_only_since=None

    async def checkpoint(self, *, command_pending=False,command=None):
        """Durable permission with write-ahead marking of uncertain commands."""
        if not (self.enabled and self.supported and self.durable):
            return True
        if self.store is None:
            self.status="storage_unavailable"
            return False
        z=self.z
        scope=z.coordinator
        heat_only=bool(scope and scope.heat_only)
        evidence=self._snapshot(baseline=not command_pending,heat_only=heat_only)
        if evidence is None and not heat_only and self.heat_only_allowed:
            # Do not silently drop a pending cooler command or an active
            # cooling baseline from a full reported-state checkpoint.
            if self.reported_cooling_allowed and (command_pending and command and command[2].get("entity_id") in scope.cooling_roles
                    or not scope.cooling_reported_quiet(baseline=not command_pending)):
                self.status="checkpoint_evidence_unavailable"
                return False
            evidence=self._snapshot(baseline=not command_pending,heat_only=True)
            heat_only=True
        dependencies=self._dependencies()
        if evidence is None or dependencies is None or (dependencies and not z.options["dependency_review_confirmed"]):
            self.status="checkpoint_evidence_unavailable"
            return False
        try:
            record={"authorized":True,"auto_requested":self.auto_requested,"command_pending":command_pending,
                "at":dt_util.utcnow().timestamp(),"configuration":configuration_fingerprint(z.options),
                "equipment":evidence,"dependencies":dependencies}
            if heat_only:
                if not self.heat_only_allowed:
                    return False
                record.update(heat_only=True,cooling_reported_quiet=scope.cooling_reported_quiet(baseline=not command_pending))
            if command_pending:
                intent=self._command_intent(command,evidence)
                if intent is not None:
                    record["command_intent"]=intent
            await self.store.async_save(record)
            self.awaiting_initial_arm=False
            self.journal_pending=command_pending
            self.status="command_pending" if command_pending else "checkpoint_saved"
            return True
        except Exception:
            self.status="storage_unavailable"
            _LOGGER.exception("Thermal Rhythm primary authorization could not be saved")
            return False
