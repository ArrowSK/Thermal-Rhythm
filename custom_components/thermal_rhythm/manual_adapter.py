"""HA setpoint override adapter. Never arms equipment or calls an actuator."""
import logging
from copy import deepcopy
from time import monotonic
from datetime import datetime, time, timedelta
from homeassistant.const import UnitOfTemperature
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter
from .manual import ManualOverride, ORDINARY, expiry, next_boundary
from .rhythm import parse_anchor, Anchor, shifted_wake_point
from .heating import same
from .engine import finite_number

_LOGGER=logging.getLogger(__name__)

class ManualControl:
    def __init__(self,zone):
        self.z=zone
        self.o=zone.options
        self.hold=ManualOverride()
        self.store=None
        self.saved={}
        self.entity=None
        self.storage_status="disabled"

    @property
    def enabled(self):
        return self.o["manual_override_enabled"] and self.o["manual_override_verified"] and self.o["control_mode"]=="standalone" and not self.z.bridge and self.o["calibration_mode"]=="off" and not self.o["valve_control"] and not self.o["maintenance_native"]

    async def load(self):
        if not self.enabled:
            return
        try:
            from homeassistant.helpers.storage import Store
            self.store=Store(self.z.hass,1,"thermal_rhythm.manual."+self.z.entry.entry_id)
            value=await self.store.async_load()
            if isinstance(value,dict) and value.get("source")==self.z.source and isinstance(value.get("entity"),str) and self.hold.restore(value.get("hold"),dt_util.utcnow().timestamp()):
                self.entity=value["entity"]
                self.saved=value
            self.storage_status="ready"
        except Exception:
            self.storage_status="unavailable"
            _LOGGER.exception("Thermal Rhythm manual override history unavailable")

    async def save(self):
        value={"source":self.z.source,"entity":self.entity,"hold":self.hold.snapshot()} if self.hold.role else {}
        if self.store is None or value==self.saved:
            return
        try:
            await self.store.async_save(value)
            self.saved=value
            self.storage_status="ready"
        except Exception:
            self.storage_status="unavailable"
            _LOGGER.exception("Thermal Rhythm manual override history could not be saved")

    def celsius(self,value):
        value=finite_number(value)
        return TemperatureConverter.convert(value,self.z.unit,UnitOfTemperature.CELSIUS) if value is not None else None

    def permitted(self,plan,monitor):
        return (self.enabled and plan.permits_write and plan.reason in ORDINARY
                and self.z._monitor_allows_write(monitor)
                and not (self.o["pet_guard"] and monitor.status in ("too_cold","too_hot"))
                and not (self.o["manual_override_cancel_away"] and self.z.inputs.household_home is False))

    def _anchors(self,key,default,now):
        base=time.fromisoformat(self.o[default])
        a=None
        if self.o.get(key):
            try:
                a=parse_anchor(self.z._state(self.o[key]))
            except (TypeError,ValueError):
                pass
        result=[]
        for offset in range(-1,8):
            day=now.date()+timedelta(days=offset)
            result.append(Anchor(a.clock if a and a.day in (None,day) else base,day))
        return result

    def accept(self,state,role,observed,plan,monitor,entity=None):
        """Only callers with a known armed, settled command guard may accept."""
        if not self.permitted(plan,monitor) or state is None or state.state!=role:
            return False
        # A known parent context is evidence of an indirect/automation change.
        # Missing context does NOT prove a human adjustment; opt-in is essential.
        if getattr(getattr(state,"context",None),"parent_id",None):
            return False
        value=self.celsius(observed)
        if value is None or not 5<=value<=40:
            return False
        if self.o["pet_guard"] and not self.o["protected_min_c"]<=value<=self.o["protected_max_c"]:
            return False
        lo,hi=map(finite_number,(state.attributes.get("min_temp"),state.attributes.get("max_temp")))
        if lo is None or hi is None or not lo<=observed<=hi:
            return False
        accepted=self._begin(self.hold,role,value)
        if accepted:
            self.entity=entity or self.z.source
        return accepted

    def _schedule_periods(self,local):
        """Share configured calendar points with the manual hold expiry."""
        bed=self._anchors("bed_entity","bed_time",local)
        wake=self._anchors("wake_entity","wake_time",local)
        periods=[*bed,*wake] if self.o["rhythm_enabled"] else [time.fromisoformat(self.o["comfort_start"]),time.fromisoformat(self.o["comfort_end"])] if self.o["daily_schedule"] else []
        if self.o["rhythm_enabled"]:
            usual=time.fromisoformat(self.o["wake_time"])
            for anchor in wake:
                for point in self.o["curve_points"]:
                    shifted=shifted_wake_point(anchor.day,time.fromisoformat(point["time"]),usual,anchor)
                    periods.append(Anchor(shifted.time(),shifted.date()))
        # Compare actual timestamps in expiry(), not wall-clock order:
        # a missing DST hour can move a scheduled point into a later hour.
        for rule in self.o["weekly_adjustments"]:
            for offset in range(8):
                day=local.date()+timedelta(days=offset)
                if day.weekday() in rule["days"]:
                    periods.append(Anchor(time.fromisoformat(rule["time"]),day))
        return bed,periods

    def next_schedule_point(self,local):
        """Informational configured point, never a forecast of an actuator change."""
        if self.o["schedule_entities"] or self.o.get("schedule_entity"):
            return None
        try:
            # Unknown helper values cannot establish the next adjusted point.
            for key in ("wake_entity","bed_entity"):
                if self.o["rhythm_enabled"] and self.o.get(key):
                    parse_anchor(self.z._state(self.o[key]))
            _,periods=self._schedule_periods(local)
            return next_boundary(local,periods)
        except (ValueError,TypeError,KeyError,OverflowError):
            return None

    def next_schedule_targets(self,local,stamp):
        """Base schedule at the next configured point, not a future demand forecast."""
        o=self.o
        if stamp is None or any(o.get(key) for key in ("comfort_temperature_entity","eco_temperature_entity","schedule_entity","schedule_entities")):
            return {}
        try:
            from .advanced import adjusted_temperatures, smooth_weekly_temperatures
            from .rhythm import smooth_target
            from .heating import in_period
            when=datetime.fromtimestamp(stamp,local.tzinfo)
            adjust=smooth_weekly_temperatures if o["rhythm_enabled"] and o["continuous_curve"] and o["curve_points"] else adjusted_temperatures
            comfort,eco=adjust(when,o["reference_temperature_c"],o["eco_temperature_c"],o["weekly_adjustments"])
            if comfort is None or eco is None:
                return {}
            if o["rhythm_enabled"]:
                wake=parse_anchor(self.z._state(o["wake_entity"])) if o.get("wake_entity") else None
                bed=parse_anchor(self.z._state(o["bed_entity"])) if o.get("bed_entity") else None
                def target(c,s,cooling):
                    return smooth_target(when,c,s,time.fromisoformat(o["wake_time"]),time.fromisoformat(o["bed_time"]),o["rise_minutes"],o["fall_minutes"],wake,bed,cooling=cooling,extra_points=o["curve_points"],continuous_curve=o["continuous_curve"])
                heat,cool=target(comfort,o["sleep_temperature_c"],False),target(o["cool_comfort_c"],o["cool_sleep_c"],True)
            else:
                scheduled=not o["daily_schedule"] or in_period(when.time(),time.fromisoformat(o["comfort_start"]),time.fromisoformat(o["comfort_end"]))
                heat,cool=(comfort,o["cool_comfort_c"]) if scheduled else (eco,o["cool_eco_c"])
            values={}
            if o["equipment_mode"]!="cooling" and finite_number(heat) is not None:
                values["heat"]=heat
            if o["equipment_mode"]!="heating" and finite_number(cool) is not None:
                values["cool"]=cool
            return values
        except (ValueError,TypeError,KeyError,OverflowError):
            return {}

    def _begin(self,hold,role,value):
        local=dt_util.now()
        try:
            bed,periods=self._schedule_periods(local)
            end=expiry(local,self.o["manual_override_policy"],self.o["manual_override_minutes"],bed,periods,time.fromisoformat(self.o["manual_override_reset_time"]))
            return hold.begin(role,value,local.timestamp(),end,self.o["manual_override_return_minutes"])
        except (ValueError,TypeError,OverflowError):
            return False

    def request_entity(self,role):
        """One primary device per role; shared room inputs remain read-only."""
        scope=self.z.coordinator
        if not self.enabled:
            return None
        if not scope:
            return self.z.source if role=="heat" and self.o["equipment_mode"]=="heating" else None
        devices=[entity for entity,roles in scope.primary_roles.items() if role in roles]
        return devices[0] if len(devices)==1 else None

    def request_available(self,role):
        scope=self.z.coordinator
        z=self.z
        if not self.request_entity(role) or not z.dispatch_permitted or self.hold.status=="paused":
            return False
        if "comfort_roles" in z.attrs and role not in z.attrs["comfort_roles"]:
            return False
        if not scope:
            return z.guard.armed and z.guard.pending is None and not z.trv.guard.armed
        return bool(scope.machine.armed and not scope.machine.pending and not scope.machine.stopping_role
            and not scope.profile_pending and not scope.failover.selected and scope.failover.phase=="normal")

    async def request_target(self,role,observed):
        """Native HA number request changes policy only, never dispatches a service."""
        z=self.z
        async with z.lock:
            entity=self.request_entity(role)
            if not self.request_available(role):
                return False
            scope=z.coordinator
            now=monotonic()
            state=z.hass.states.get(z.source)
            z._environment(state)
            plan=z._policy(apply_rhythm=self.o["equipment_mode"]!="cooling")
            monitor=z._monitor()
            if not self.permitted(plan,monitor):
                return False
            if scope is None:
                from .coordinated import conflicts
                value=self.celsius(observed)
                lo,hi=map(finite_number,(state.attributes.get("min_temp"),state.attributes.get("max_temp"))) if state else (None,None)
                lower=self.o["protected_min_c"] if self.o["pet_guard"] else 5
                upper=self.o["protected_max_c"] if self.o["pet_guard"] else 40
                if (not z._eligible(state) or not z._peer_clear() or not z.health.power_ready
                        or z.health.failed("heat") or conflicts(z.hass,z.entry,z.options)
                        or not same(finite_number(state.attributes.get("temperature")),z.guard.baseline)
                        or value is None or not lower<=value<=upper or lo is None or hi is None or not lo<=observed<=hi):
                    return False
                from .heating import Policy
                if z._recommendation(state,Policy(value,"manual_override",True)).target is None:
                    return False
                candidate=deepcopy(self.hold)
                if not self._begin(candidate,role,value):
                    return False
                self.hold=candidate
                self.entity=entity
                await self.save()
                z.request()
                return True
            if not scope.eligible():
                return False
            season,heat,cool=scope._season()
            if season=="unknown" or not (heat if role=="heat" else cool):
                return False
            states=scope.states()
            machine=scope.machine
            proof=scope.proof(now)
            active={s.mode for s in states.values() if s.mode!="off"}
            if (not machine._valid(states,scope.roles) or set(states)!=set(machine.baseline)
                    or any(not machine._same_state(s,machine.baseline[e]) for e,s in states.items())
                    or set(proof)!=set().union(*scope.roles.values())
                    or any(v[0] for r,v in proof.items() if r not in active)
                    or any(s.mode=="off" and s.action in ("heating","cooling","drying") for s in states.values())):
                return False
            if not z.health.power_ready or any(z.health.failed(r) for r in proof):
                return False
            value=self.celsius(observed)
            native=z.hass.states.get(entity)
            lo,hi=map(finite_number,(native.attributes.get("min_temp"),native.attributes.get("max_temp"))) if native else (None,None)
            lower=self.o["protected_min_c"] if self.o["pet_guard"] else 5
            upper=self.o["protected_max_c"] if self.o["pet_guard"] else 40
            if value is None or not lower<=value<=upper or lo is None or hi is None or not lo<=observed<=hi:
                return False
            if scope._target(entity,value,lower,upper).target is None:
                return False
            candidate=deepcopy(self.hold)
            if not self._begin(candidate,role,value):
                return False
            if not scope.calculate(plan,monitor,override=candidate)[3]:
                return False
            self.hold=candidate
            self.entity=entity
            await self.save()
        z.request()
        return True

    def reconcile_arm(self,state):
        """After restart/reload, never reapply a stale or changed hold on explicit arm."""
        if self.hold.role is None:
            return
        if self.z.coordinator:
            scope=self.z.coordinator
            if scope.failover.selected or self.entity not in scope.primary_roles or self.hold.role not in scope.primary_roles[self.entity] or sum(self.hold.role in rs for rs in scope.primary_roles.values())!=1:
                self.hold.clear("restore_not_matching")
                return
            state=self.z.hass.states.get(self.entity)
        elif self.entity!=self.z.source:
            self.hold.clear("restore_not_matching")
            return
        observed=self.celsius(state.attributes.get("temperature")) if state else None
        now=dt_util.utcnow().timestamp()
        if (not self.enabled or state is None or state.state!=self.hold.role
                or not same(observed,self.hold.target)
                or self.hold.until is not None and now>=self.hold.until):
            self.hold.clear("restore_not_matching")
        else:
            self.hold.status="holding"

    def update(self,plan,monitor):
        if self.hold.role is None:
            return
        if self.o["manual_override_cancel_away"] and self.z.inputs.household_home is False and self.hold.until is not None:
            self.hold.clear("cancelled_away")
        elif not self.enabled:
            self.hold.clear("disabled")
        elif self.hold.until is not None and dt_util.utcnow().timestamp()>=self.hold.until+self.hold.release_minutes*60:
            self.hold.clear("expired")
        elif not self.permitted(plan,monitor):
            self.hold.status="paused"

    def target(self,role,base,plan,monitor):
        return self.hold.apply(role,base,dt_util.utcnow().timestamp(),self.permitted(plan,monitor))

    async def resume(self):
        async with self.z.lock:
            self.hold.clear("resumed")
            await self.save()
        self.z.request()

    def details(self):
        hold=self.hold
        now=dt_util.utcnow().timestamp()
        return {"manual_override_status":hold.status if self.z.active_guard.armed or hold.role is None else "disarmed_hold",
                "manual_override_role":hold.role,"manual_override_entity":self.entity if hold.role else None,"manual_override_target_c":hold.target,
                "manual_override_until":hold.until,
                "manual_override_remaining_seconds":max(0,int(hold.until-now)) if hold.until is not None else None,
                "manual_override_storage":self.storage_status}
