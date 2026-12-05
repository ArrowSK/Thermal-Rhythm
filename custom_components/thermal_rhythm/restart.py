"""One-use, opt-in authorization for a clean Home Assistant restart.

No actuator calls. An unclean shutdown has no checkpoint; reloads, changed
configuration, missing evidence and unresolved commands never authorize writes.
"""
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


def configuration_fingerprint(options):
    """Bind the permission to the effective configuration, not just an entity."""
    payload=json.dumps(options,sort_keys=True,separators=(",",":"),allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


class RestartRestore:
    def __init__(self,zone):
        self.z=zone
        self.store=None
        self.pending=None
        self.stopping=False
        self.generation=0
        self.status="disabled"

    @property
    def enabled(self):
        return self.z.options.get("resume_after_restart") is True

    @property
    def supported(self):
        o=self.z.options
        # The existing fixed-heater recovery contract is separate. Never adopt
        # an active backup, an external controller or an auxiliary actuator.
        return (o["control_mode"]=="standalone" and not self.z.health.backups
                and o["calibration_mode"]=="off" and not o["valve_control"]
                and not o["maintenance_native"] and not o["maintenance_enabled"]
                and not o["fan_entities"] and not o.get("profile_script"))

    async def load(self,first_setup):
        if not self.enabled:
            return
        if not self.supported:
            self.status="unsupported"
            return
        try:
            self.store=Store(self.z.hass,1,"thermal_rhythm.restart."+self.z.entry.entry_id)
            value=await self.store.async_load()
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
        self.generation+=1
        if self.pending is not None:
            self.pending=None
            self.status="cancelled"

    async def revoke(self):
        """Explicit pause/disarm can invalidate a checkpoint during shutdown."""
        self.cancel()
        if self.stopping and self.store is not None:
            try:
                await self.store.async_save({})
            except Exception:
                self.status="storage_unavailable"
                _LOGGER.exception("Thermal Rhythm restart checkpoint could not be revoked")
                return False
        return True

    def _snapshot(self,after=None,*,baseline=False):
        z=self.z
        scope=z.coordinator
        roles=scope.primary_roles if scope else {z.source:{"heat"}}
        result={}
        for entity,allowed in roles.items():
            state=z.hass.states.get(entity)
            if (state is None or state.state not in ("off",*allowed)
                    or state.attributes.get("assumed_state") is True
                    or state.attributes.get("restored") is True):
                return None
            report=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
            if report is None:
                return None
            stamp=report.timestamp()
            if (not 0<=dt_util.utcnow().timestamp()-stamp<=z.options["activity_max_age_minutes"]*60
                    or after is not None and stamp<after):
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

    def _dependencies(self):
        audit=live_dependencies(self.z.hass,_claims(self.z.options))
        if audit.get("unavailable_indexes"):
            return None
        return sorted([r["entity_id"],r["consumer"]] for r in audit["references"])

    async def capture(self):
        """Run before HA stops integrations; close permission before awaiting."""
        z=self.z
        if self.store is None or not self.enabled or not self.supported:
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

    def try_restore(self):
        z=self.z
        record=self.pending
        if record is None:
            return
        if (not self.enabled or not self.supported or not z.dispatch_permitted
                or z.active_guard.armed
                or not 0<=dt_util.utcnow().timestamp()-record["at"]<=MAX_AGE_SECONDS):
            self.cancel()
            return
        if monotonic()-z.loaded_at<z.options["startup_delay_seconds"]:
            return
        evidence=self._snapshot(after=record["at"])
        if evidence is None:
            return
        dependencies=self._dependencies()
        if dependencies is None:
            return
        if evidence!=record["equipment"] or dependencies!=record["dependencies"]:
            self.cancel()
            self.status="checkpoint_changed"
            return
        if not z._monitor_allows_write(z._monitor()):
            return
        if z.arm(restoring=True):
            self.pending=None
            self.status="restored"
