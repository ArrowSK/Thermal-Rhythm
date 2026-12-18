"""HA shared-scope adapter. No external equipment commands from Observe mode."""
from __future__ import annotations

import asyncio
import logging
from datetime import time
from time import monotonic

from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.const import UnitOfTemperature
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import CONF_CLIMATE, CONF_REFERENCE_C, DOMAIN, MODE_STANDALONE
from .coordination import (Changeover, Equipment, demand, scope_devices, configured_season_roles,
                           narrow_transition_roles, standby_configuration_valid, standby_role)
from .engine import finite_number
from .heating import same
from .resilience import backup_devices, essential_target
from .failover import Failover
from .rhythm import parse_anchor, protected_target, resolve_primary_step, smooth_target
from .shared_heat import Room, aggregate_heat, compatible as shared_heat_compatible
from .activation import restrict_demand

_LOGGER=logging.getLogger(__name__)

def _claims(options):
    if options.get("control_mode")=="emergency_only":
        return set(backup_devices(options))
    claimed=set(scope_devices(options)) | set(backup_devices(options))
    claimed.update(options.get("fan_entities",[]))
    for key in ("calibration_entity","valve_entity","maintenance_button_entity"):
        if options.get(key):
            claimed.add(options[key])
    if options.get("control_mode")=="compatibility":
        claimed.update(options.get("compatibility_underlying_entities",[]))
    if options.get("compatibility_target_entity"):
        claimed.add(options["compatibility_target_entity"])
    if options.get("cooling_peer_entity"):
        claimed.add(options["cooling_peer_entity"])
    return claimed

def conflicts(hass,entry,options):
    """Block overlapping Thermal Rhythm active ownership even across loaded entries."""
    registry=getattr(hass,"config_entries",None)
    if registry is None:
        return True  # ownership cannot be established
    try:
        mine=_claims(options)
        for other in registry.async_entries(DOMAIN):
            if other.entry_id==entry.entry_id:
                continue
            theirs={**other.data,**other.options}
            if theirs.get("control_mode") not in (MODE_STANDALONE,"compatibility","emergency_only"):
                continue
            if mine & _claims(theirs):
                return True
    except (AttributeError,RuntimeError,ValueError,TypeError):
        return True
    return False

class CoordinatedScope:
    def __init__(self,zone):
        self.zone=zone
        self.hass=zone.hass
        self.o=zone.options
        self.machine=Changeover()
        self.primary_roles=scope_devices(self.o)
        self.backup_roles=backup_devices(self.o)
        self.failover=Failover(self)
        self.profile_progress={}
        self.profile_pending=None
        self.profile_sent=None
        self.profile_token=None
        self.profile_status="not_applied"
        self.shared_rooms={}
        self.heat_start_threshold_c=None
        self.comfort_targets={}
        self.comfort_roles=[]
        # A recovered scope cannot issue cooling commands until revalidated.
        self.heat_only=False
        self.heat_only_since=None
        self.reported_cooling_recovery=False

    @property
    def roles(self):
        role=self.failover.selected
        if role:
            return {self.o["backup_"+role+"_entity"]:frozenset((role,))}
        return self.heating_roles if self.heat_only else self.primary_roles

    @property
    def heating_roles(self):
        return {entity:roles for entity,roles in self.primary_roles.items() if roles==frozenset(("heat",))}

    @property
    def cooling_roles(self):
        return {entity:roles for entity,roles in self.primary_roles.items() if roles==frozenset(("cool",))}

    def cooling_conflict(self):
        """Positive evidence blocks degraded heating; missing evidence is not OFF."""
        sensor=self.hass.states.get(self.o.get("cool_activity_entity")) if self.o.get("cool_activity_entity") else None
        if sensor is not None and sensor.state=="on":
            return True
        for entity in self.cooling_roles:
            state=self.hass.states.get(entity)
            if state is not None and (state.state not in ("off","unknown","unavailable")
                    or state.attributes.get("hvac_action") in ("cooling","heating","drying","fan")):
                return True
        return False

    def independent_cooling_off(self,after=None):
        """Fresh independent evidence only; never use an assumed/restored sensor."""
        entity=self.o.get("cool_activity_entity")
        state=self.hass.states.get(entity) if entity else None
        if (state is None or getattr(state,"attributes",{}).get("assumed_state") is True
                or getattr(state,"attributes",{}).get("restored") is True
                or self.zone.health.value("cool_activity_entity",monotonic()) is not False):
            return False
        report=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
        return report is not None and (after is None or report.timestamp()>=after)

    def cooling_reported_quiet(self,*,baseline=False):
        if self.cooling_conflict():
            return False
        if self.heat_only:
            # This is the already-authorized degraded scope, not physical proof.
            return True
        return self._reported_off(self.cooling_roles) and (not baseline or all(
            entity in self.machine.baseline and self.machine.baseline[entity].mode=="off"
            for entity in self.cooling_roles))

    async def narrow_unavailable_cooling(self):
        """Keep an authorized, settled heating session when its cooler disappears.

        Narrowing never proves physical OFF or expands control authority.
        The same explicit consent and durable checkpoint as restart recovery apply.
        """
        m=self.machine
        if (self.heat_only or not self.o.get("allow_heat_only_recovery") or not m.armed
                or m.pending or m.stopping_role or self.profile_pending
                or self.failover.selected or self.failover.waiting_fault
                or not self.zone.restart.heat_only_allowed
                or self.zone.restart.journal_pending or not self.zone.dispatch_permitted
                or not self.zone.health.power_ready or self.ownership_conflict()):
            return
        if (self.cooling_conflict() or not all(
                entity in m.baseline and m.baseline[entity].mode=="off"
                for entity in self.cooling_roles)):
            return
        if not any((state:=self.hass.states.get(entity)) is None
                or state.state in ("unknown","unavailable") for entity in self.cooling_roles):
            return
        if self.zone.restart._snapshot(baseline=True,heat_only=True) is None:
            return
        self.heat_only=True
        self.heat_only_since=dt_util.utcnow().timestamp()
        self.reported_cooling_recovery=False
        m.baseline={entity:state for entity,state in m.baseline.items()
                    if entity in self.heating_roles}
        m.quiet_since=None
        if not await self.zone.restart.checkpoint():
            m.stop("restart_storage_unavailable")
        else:
            m.status="heat_only_cooling_unavailable"

    def reported_emergency_ready(self,plan,monitor,now):
        """Opted-in protective rearm; reported AC mode is never physical proof."""
        restart=self.zone.restart
        if (not restart.reported_emergency_allowed or plan.reason!="pet_protection_high"
                or monitor.temperature_c is None or monitor.temperature_c<=self.o["protected_max_c"]):
            return False
        heat=restart._snapshot(after=self.heat_only_since,heat_only=True)
        proof=self.proof(now)
        if (not heat or any(v["mode"]!="off" for v in heat.values())
                or "heat" not in proof or proof["heat"][0]
                or not self.fixed_reserve_off_fresh()):
            return False
        reserve=self.zone.emergency.fixed_failover
        if reserve.owned or reserve.start_pending or reserve.stop_pending:
            return False
        if (activity:=self.o.get("heat_activity_entity")):
            attrs=getattr(self.hass.states.get(activity),"attributes",{})
            if attrs.get("restored") is True or attrs.get("assumed_state") is True:
                return False
        for entity in self.cooling_roles:
            state=self.hass.states.get(entity)
            if (state is None or state.state!="off" or state.attributes.get("assumed_state") is not True
                    or state.attributes.get("restored") is True):
                return False
            report=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
            if report is None or not 0<=(dt_util.utcnow()-report).total_seconds()<=self.o["activity_max_age_minutes"]*60:
                return False
        return True

    async def restore_full_scope(self,plan,monitor,now):
        """Restore original authority using fresh evidence or explicit protection consent."""
        m=self.machine
        restart=self.zone.restart
        if (not self.heat_only or not m.armed or m.pending or m.stopping_role
                or self.profile_pending or self.failover.selected or self.failover.waiting_fault
                or not restart.heat_only_allowed or restart.journal_pending
                or not self.zone.dispatch_permitted or not self.zone.health.power_ready
                or not plan.permits_write or monitor.temperature_c is None
                or self.ownership_conflict() or self.cooling_conflict()
                or not self.fixed_reserve_off_fresh()
                or not self._reported_off(self.cooling_roles)
                or not self.capable(self.primary_roles)):
            return
        if restart._snapshot(baseline=True,heat_only=True) is None:
            return
        reported=False
        if restart._snapshot(after=self.heat_only_since) is None:
            if not self.reported_emergency_ready(plan,monitor,now):
                return
            reported=True
        if any(v.state=="failed" or v.reason in ("fault_evidence_unknown","activity_evidence_unknown")
                for k,v in self.zone.health.status.items() if k.startswith("primary_")):
            return
        old_baseline=m.baseline
        self.heat_only=False
        states=self.states()
        proof=self.proof(now)
        active={s.mode for s in states.values() if s.mode!="off"}
        if (not self.eligible() or not m._valid(states,self.roles)
                or len(active)>1 or set(proof)!=set().union(*self.roles.values())
                or any(v[0] for role,v in proof.items() if role not in active)
                or not self.calculate(plan,monitor)[3]):
            self.heat_only=True
            return
        m.baseline=dict(states)
        m.quiet_since=None
        if not await restart.checkpoint():
            # No new commands are allowed after failed authorization storage.
            self.heat_only=True
            m.baseline=old_baseline
            m.stop("restart_storage_unavailable")
            return
        self.heat_only_since=None
        self.reported_cooling_recovery=reported
        m.status="full_scope_restored_reported_emergency" if reported else "full_scope_restored"

    def _heat_only_dispatch_safe(self,domain,service,data):
        if not self.heat_only:
            return True
        return (not self.cooling_conflict() and domain=="climate"
                and service in ("set_temperature","set_hvac_mode")
                and data.get("entity_id") in self.heating_roles
                and data.get("hvac_mode") in (None,"heat","off"))

    def reset_profile(self):
        self.profile_progress.clear()
        self.profile_pending=None
        self.profile_token=None
        self.profile_status="not_applied"

    def ownership_conflict(self):
        return conflicts(self.hass,self.zone.entry,self.o)

    def _reported_off(self,roles):
        for entity in roles:
            state=self.hass.states.get(entity)
            if state is None or state.state!="off" or state.attributes.get("hvac_action") in ("heating","cooling","drying"):
                return False
        return True

    def primary_reported_off(self):
        return self._reported_off(self.primary_roles)

    def backups_reported_off(self):
        return self._reported_off(self.backup_roles)

    def fixed_reserve_off_fresh(self):
        state=self.hass.states.get(self.o.get("backup_heat_entity"))
        if (state is None or state.state!="off" or state.attributes.get("assumed_state") is True
                or state.attributes.get("restored") is True
                or state.attributes.get("hvac_action") in ("heating","cooling","drying")):
            return False
        report=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
        if report is None:
            return False
        age=(dt_util.utcnow()-report).total_seconds()
        if not 0<=age<=self.o["activity_max_age_minutes"]*60:
            return False
        if (entity:=self.o.get("backup_heat_activity_entity")):
            attrs=getattr(self.hass.states.get(entity),"attributes",{})
            return (attrs.get("assumed_state") is not True and attrs.get("restored") is not True
                    and self.zone.health.value("backup_heat_activity_entity",monotonic()) is False)
        return True

    def backup_other_inactive(self,role,now):
        others={k:v for k,v in self.backup_roles.items() if role not in v}
        return self._reported_off(others) and self.zone.health.all_inactive(others,"backup_",now)

    def states(self):
        result={}
        for entity in self.roles:
            state=self.hass.states.get(entity)
            if state is None:
                result[entity]=Equipment("unknown",None)
            else:
                result[entity]=Equipment(state.state,finite_number(state.attributes.get("temperature")),state.attributes.get("hvac_action"))
        return result

    def separate_heat_starts(self,states,desired):
        """Known registry platform requiring acknowledged mode before setpoint.

        Only apply to an OFF heating device in the existing authorised scope.
        Never infer platform identity from an entity name or its manufacturer.
        """
        if desired!="heat":
            return ()
        candidates=[entity for entity,roles in self.roles.items()
                    if "heat" in roles and states[entity].mode=="off"]
        if not candidates:
            return ()
        try:
            registry=er.async_get(self.hass)
            return tuple(entity for entity in candidates
                         if (entry:=registry.async_get(entity)) is not None and entry.platform=="remeha_home")
        except (AttributeError,KeyError,TypeError):
            # No established platform identity: retain the ordinary guarded
            # service contract rather than guess a vendor-specific sequence.
            return ()

    def proof(self,now):
        result={}
        for role in set().union(*self.roles.values()):
            prefix="backup_" if self.failover.selected else ""
            entity=self.o.get(prefix+role+"_activity_entity")
            state=self.hass.states.get(entity) if entity else None
            if state is None and not entity and self.failover.fixed_heater_parallel and self.o.get("fixed_backup_reported_activity"):
                # An explicit opt-in permits reported climate modes as control
                # inputs. These values do not verify physical equipment activity.
                members=[self.hass.states.get(device) for device,roles in self.roles.items() if role in roles]
                observations=[]
                for member in members:
                    if member is None or member.state not in ("off",role):
                        break
                    stamp=getattr(member,"last_reported",None) or getattr(member,"last_updated",None)
                    if stamp is None:
                        break
                    age=(dt_util.utcnow()-stamp).total_seconds()
                    reported=(role=="cool" and self.zone.restart.reported_cooler(getattr(member,"entity_id",None),member))
                    if role=="cool" and self.zone.restart.reported_cooling_allowed and member.attributes.get("assumed_state") is True and not reported:
                        break
                    if age<0 or not reported and age>self.o["activity_max_age_minutes"]*60:
                        break
                    action=member.attributes.get("hvac_action")
                    if action in ("drying","fan"):
                        break
                    if member.state=="off" and action in ("heating","cooling","drying"):
                        break
                    if action in ("heating","cooling") and action!={"heat":"heating","cool":"cooling"}[role]:
                        break
                    active=member.state==role and action not in ("idle","off")
                    observations.append((active,now-age))
                if members and len(observations)==len(members):
                    result[role]=(any(value for value,_ in observations),min(stamp for _,stamp in observations))
                continue
            if state is None or state.state not in ("on","off"):
                continue
            reported=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
            if reported is None:
                continue
            age=(dt_util.utcnow()-reported).total_seconds()
            if 0<=age<=self.o["activity_max_age_minutes"]*60:
                result[role]=(state.state=="on",now-age)
        return result

    def _season(self):
        setting=self.o["season_strategy"]
        if setting=="auto":
            return self.zone.weather_preference,True,True
        if setting=="heating":
            return "winter",True,False
        if setting=="cooling":
            return "summer",False,True
        if setting=="year_round":
            return "transition",True,True
        return "unknown",False,False

    def _cool_target(self,plan):
        o=self.o
        if plan.reason=="pet_protection_high":
            return o["protected_max_c"]
        if plan.reason in ("away","frost_after_absence","forced_eco","eco_schedule","window_open","suspected_ventilation"):
            return o["cool_eco_c"]
        if plan.reason in ("forced_comfort","party") or not o["rhythm_enabled"]:
            return o["cool_comfort_c"]
        try:
            wake=parse_anchor(self.zone._state(o["wake_entity"])) if o.get("wake_entity") else None
            bed=parse_anchor(self.zone._state(o["bed_entity"])) if o.get("bed_entity") else None
            return smooth_target(dt_util.now(),o["cool_comfort_c"],o["cool_sleep_c"],
                time.fromisoformat(o["wake_time"]),time.fromisoformat(o["bed_time"]),
                o["rise_minutes"],o["fall_minutes"],wake,bed,cooling=True,extra_points=o["curve_points"],continuous_curve=o["continuous_curve"])
        except (ValueError,TypeError,OverflowError):
            return None

    def _target(self,entity,requested,lower,upper):
        state=self.hass.states.get(entity)
        attrs=state.attributes if state else {}
        unit=self.zone.unit
        cv=lambda value: TemperatureConverter.convert(value,UnitOfTemperature.CELSIUS,unit)
        return protected_target(cv(requested) if requested is not None else None,
            attrs.get("min_temp"),attrs.get("max_temp"),resolve_primary_step(
                attrs.get("target_temp_step"), self.o.get("primary_step_c") if entity == self.zone.source else None, unit),
            lower=cv(lower),upper=cv(upper),available=state is not None and state.state not in ("unknown","unavailable"))

    def _read_shared_rooms(self):
        """Refresh every room even if automatic heating is suspended."""
        self.shared_rooms={}
        now=dt_util.utcnow()
        for entity in self.o["shared_heat_room_entities"]:
            state=self.hass.states.get(entity)
            details={"temperature_c":None,"target_c":None,"enabled":False,"status":"unavailable"}
            self.shared_rooms[entity]=details
            if state is None or state.state not in ("heat","off"):
                continue
            stamp=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
            if stamp is None or not 0<=(now-stamp).total_seconds()<=self.o["sensor_max_age_minutes"]*60:
                details["status"]="stale"
                continue
            actual=finite_number(state.attributes.get("current_temperature"))
            wanted=finite_number(state.attributes.get("temperature"))
            convert=lambda v:TemperatureConverter.convert(v,self.zone.unit,UnitOfTemperature.CELSIUS)
            actual=convert(actual) if actual is not None else None
            wanted=convert(wanted) if wanted is not None else None
            if actual is None or not -30<=actual<=60 or wanted is not None and not 5<=wanted<=40:
                details["status"]="invalid_temperature"
                continue
            details.update(temperature_c=actual,target_c=wanted,enabled=state.state=="heat")
            if state.state=="heat" and wanted is None or state.attributes.get("hvac_action") in ("cooling","drying"):
                details["status"]="invalid_demand"
                continue
            details["status"]="normal"
        return all(r["status"]=="normal" for r in self.shared_rooms.values())

    def _shared_demand(self,plan,monitor,target,season,lower,upper):
        """Read room thermostat state, never issue a command to a room thermostat."""
        from .environment import HVACAdvice
        readings_ok=self._read_shared_rooms()
        if not shared_heat_compatible(self.o):
            return HVACAdvice("idle","shared_room_configuration_invalid"),False
        if not readings_ok or monitor.temperature_c is None or target is None:
            return HVACAdvice("idle","shared_room_inputs_unknown"),False
        rooms=[Room(monitor.temperature_c,target,True)]
        rooms.extend(Room(r["temperature_c"],r["target_c"],r["enabled"]) for r in self.shared_rooms.values())
        return aggregate_heat(rooms,target,season,self.machine.desired_role,
            tolerance=self.o["demand_tolerance_c"],margin=self.o["opposite_season_margin_c"],
            lower=lower if self.o["pet_guard"] else None,upper=upper if self.o["pet_guard"] else None,
            ventilating=plan.reason in ("window_open","suspected_ventilation") and self.o["window_open_action"]!="setback")

    def calculate(self,plan,monitor,*,override=None,boiler_now=None):
        o=self.o
        season,allow_heat,allow_cool=self._season()
        roles=set().union(*self.roles.values())
        primary_roles=set().union(*self.primary_roles.values())
        lower=o["protected_min_c"] if o["pet_guard"] else 5
        upper=o["protected_max_c"] if o["pet_guard"] else 40
        # Apply the season to the original topology before selecting a backup;
        # selecting a single backup must not bypass the ordinary season policy.
        heat_enabled,cool_enabled=configured_season_roles(season,monitor.temperature_c,lower,upper,
            heat_enabled="heat" in primary_roles and allow_heat,
            cool_enabled="cool" in primary_roles and allow_cool,pet_guard=o["pet_guard"])
        heat_enabled=heat_enabled and "heat" in roles
        cool_enabled=cool_enabled and "cool" in roles
        if plan.reason=="frost_protection" and "heat" in roles:
            season="winter"
            heat_enabled,cool_enabled=True,False
        if plan.reason=="pet_protection_low":
            season="winter"
            heat_enabled,cool_enabled="heat" in roles,False
        elif plan.reason=="pet_protection_high":
            season="summer"
            heat_enabled,cool_enabled=False,"cool" in roles
        h=plan.target_c
        c=self._cool_target(plan) if plan.permits_write else None
        manual=self.zone.manual
        hold=override if override is not None else manual.hold
        if self.machine.armed and not self.failover.selected:
            allowed=manual.permitted(plan,monitor)
            stamp=dt_util.utcnow().timestamp()
            h=hold.apply("heat",h,stamp,allowed)
            c=hold.apply("cool",c,stamp,allowed)
        if self.failover.selected=="heat":
            h=essential_target("heat",h,o["backup_heat_target_c"],lower,upper)
        elif self.failover.selected=="cool":
            c=essential_target("cool",c,o["backup_cool_target_c"],lower,upper)
        heat_targets={}
        cool_targets={}
        # Round inside protection bounds first, then check actual equipment grid separation.
        for entity,rs in self.roles.items():
            if "heat" in rs and h is not None:
                heat_targets[entity]=self._target(entity,h,lower,upper).target
            if "cool" in rs and c is not None:
                cool_targets[entity]=self._target(entity,c,lower,upper).target
        def celsius(value):
            return TemperatureConverter.convert(value,self.zone.unit,UnitOfTemperature.CELSIUS)
        heat=max(map(celsius,heat_targets.values())) if heat_targets and None not in heat_targets.values() else None
        cool=min(map(celsius,cool_targets.values())) if cool_targets and None not in cool_targets.values() else None
        transition_overlap_idle=False
        if (o["season_strategy"]=="auto" and season=="transition" and heat_enabled and cool_enabled
                and heat is not None and cool is not None and cool-heat<o["hvac_deadband_c"]-1e-8):
            heat_enabled,cool_enabled=narrow_transition_roles(monitor.temperature_c,heat,cool,self.machine.desired_role,
                lower=lower,upper=upper,protection=o["pet_guard"])
            transition_overlap_idle=heat>=cool and not heat_enabled and not cool_enabled
        # A temporary manual target may move the opposite comfort boundary,
        # but never outside protection or across the rounded deadband.
        if (self.machine.armed and not self.failover.selected and heat_enabled and cool_enabled
                and hold.status in ("holding","returning") and manual.permitted(plan,monitor)):
            if hold.role=="heat" and heat is not None and cool is not None:
                cool_targets={e:self._target(e,c,max(lower,heat+o["hvac_deadband_c"]),upper)
                    .target for e,rs in self.roles.items() if "cool" in rs}
                cool=min(map(celsius,cool_targets.values())) if cool_targets and None not in cool_targets.values() else None
            elif hold.role=="cool" and cool is not None and heat is not None:
                heat_targets={e:self._target(e,h,lower,min(upper,cool-o["hvac_deadband_c"]))
                    .target for e,rs in self.roles.items() if "heat" in rs}
                heat=max(map(celsius,heat_targets.values())) if heat_targets and None not in heat_targets.values() else None
        valid=(plan.permits_write and monitor.temperature_c is not None and season!="unknown"
               and (not heat_enabled or heat is not None) and (not cool_enabled or cool is not None)
               and (not (heat_enabled and cool_enabled) or cool-heat>=o["hvac_deadband_c"]-1e-8))
        self.heat_start_threshold_c=None
        if (valid and heat_enabled and heat is not None and not self.failover.selected
                and not o["shared_heat_room_entities"]
                and plan.reason not in ("frost_protection","pet_protection_low","pet_protection_high",
                                        "window_open","suspected_ventilation")):
            threshold=heat-o["demand_tolerance_c"]-(o["opposite_season_margin_c"] if season=="summer" else 0)
            if o["activation_policy"] in ("room","both"):
                room_limit=finite_number(o["activation_room_threshold_c"])
                threshold=min(threshold,room_limit) if room_limit is not None else None
            self.heat_start_threshold_c=threshold
        from .environment import HVACAdvice
        advice=demand(monitor.temperature_c,heat,cool,season,self.machine.demand_role,
            deadband=o["hvac_deadband_c"],tolerance=o["demand_tolerance_c"],
            margin=o["opposite_season_margin_c"],lower=lower if o["pet_guard"] else None,
            upper=upper if o["pet_guard"] else None,
            ventilating=plan.reason in ("window_open","suspected_ventilation") and not (o["window_open_action"]=="setback" and o["equipment_mode"]=="heating"),
            heat_enabled=heat_enabled,cool_enabled=cool_enabled) if valid else HVACAdvice("idle","invalid_scope_inputs")
        if valid and transition_overlap_idle:
            advice=HVACAdvice("idle","overlapping_transition_targets")
        if self.o["shared_heat_room_entities"]:
            # Refresh all room evidence even when a season or policy blocks heating.
            shared_advice,shared_valid=self._shared_demand(plan,monitor,heat,season,lower,upper)
            if valid and heat_enabled:
                advice,valid=shared_advice,shared_valid
            elif not shared_valid:
                valid=False
                if any(r["status"]!="normal" for r in self.shared_rooms.values()):
                    advice=shared_advice
        if (plan.reason=="frost_protection" and advice.mode=="heat"
                or plan.reason=="pet_protection_low" and advice.mode=="heat"
                or plan.reason=="pet_protection_high" and advice.mode=="cool"):
            # Explicit protection requests do not need ordinary comfort
            # activation thresholds; equipment and ownership checks still apply.
            restricted,activation_valid=advice,True
        else:
            restricted,activation_valid=restrict_demand(advice,monitor.temperature_c,self.zone.outdoor_c,self.machine.demand_role,o,
                essential=plan.reason=="frost_after_absence" and advice.mode=="heat")
        if valid or not activation_valid:
            advice=restricted
        valid=valid and activation_valid
        if not valid:
            self.heat_start_threshold_c=None
        if (valid and o["off_when_away"] and self.zone.inputs.household_home is False
                and plan.reason in ("away","window_open","suspected_ventilation")
                and advice.reason not in ("protected_low","protected_high")):
            advice=HVACAdvice("idle","away_shutdown")
        # Preserve the rounded policy targets before native standby replaces them.
        self.comfort_targets={"heat":dict(heat_targets),"cool":dict(cool_targets)} if valid else {}
        self.comfort_roles=[role for role,enabled in (("heat",heat_enabled),("cool",cool_enabled)) if enabled] if valid else []
        # Standby is a requested thermostat mode, not physical activity or
        # a new source of demand. Only ordinary satisfied comfort can enter
        # it; explicit shutdown, protection, faults and backup recovery win.
        if (valid and not self.failover.selected and not self.failover.waiting_fault
                and o["control_mode"] in ("standalone","observe")
                and standby_configuration_valid(o,self.primary_roles)):
            observed=self.states()
            active={state.mode for state in observed.values() if state.mode!="off"}
            role=standby_role(advice,season,active,heat_enabled=heat_enabled,
                cool_enabled=cool_enabled,options=o)
            retain=False
            if boiler_now is not None and o["modulating_boiler"]:
                source=self.zone.source
                ordinary=(heat_enabled and season in ("winter","transition")
                          and advice.reason in ("comfort_band","indoor_heat_demand")
                          and (advice.mode=="heat" or role=="heat" or active=={"heat"}))
                requested=self.zone.boiler_target(plan,boiler_now,heat,allowed=ordinary)
                trim=self.zone.boiler
                # Keep an already running thermostat near its comfort setpoint.
                # Never start from OFF or raise a settled protected setback here.
                if (trim.base is not None and active=={"heat"} and advice.reason=="comfort_band"
                        and (self.machine.demand_role=="heat" or trim.retaining
                             or observed[source].target==heat_targets[source])
                        and abs(monitor.temperature_c-heat)<=0.3+1e-8):
                    role="heat"
                    retain=True
                trim.retaining=retain
                if (requested!=heat and (advice.mode=="heat" or retain
                        or role=="heat" and o["heat_standby_policy"]=="scheduled")):
                    corrected=self._target(source,requested,lower,upper).target
                    if corrected is not None and (not cool_enabled or cool-celsius(corrected)>=o["hvac_deadband_c"]-1e-8):
                        heat_targets[source]=self.zone.boiler_result(heat_targets[source],corrected)
            if role:
                policy="scheduled" if retain else o[role+"_standby_policy"]
                proposed=HVACAdvice(role,"native_standby_"+policy)
                # Reapply configured activation thresholds: an idle demand
                # must not accidentally bypass an explicit activation gate.
                allowed,activation_valid=restrict_demand(proposed,monitor.temperature_c,
                    self.zone.outdoor_c,self.machine.demand_role,o)
                valid=valid and activation_valid
                if allowed.mode==role and valid:
                    standby=heat_targets if role=="heat" else cool_targets
                    if policy=="protected":
                        boundary=lower if role=="heat" else upper
                        standby={entity:self._target(entity,boundary,lower,upper).target
                            for entity,rs in self.roles.items() if role in rs}
                    if standby and None not in standby.values():
                        advice=proposed
                        if role=="heat":
                            heat_targets=standby
                        else:
                            cool_targets=standby
                    else:
                        valid=False
                        advice=HVACAdvice("idle","invalid_scope_inputs")
                else:
                    advice=allowed
        if boiler_now is not None and o["modulating_boiler"]:
            if not valid or advice.mode!="heat" or advice.reason=="native_standby_protected":
                self.zone.boiler.reset()
                self.zone.boiler_info={"status":"standby" if advice.reason=="native_standby_protected" else "paused"}
        return advice,heat_targets,cool_targets,valid

    def eligible(self):
        if not standby_configuration_valid(self.o,self.primary_roles):
            return False
        if self.ownership_conflict() or self.o["shared_heat_room_entities"] and not shared_heat_compatible(self.o):
            return False
        if self.o["heating_demand_control"] and (self.o["equipment_mode"]!="heating" or self.o["control_mode"]=="compatibility"
                or self.o["calibration_mode"]!="off" or self.o["valve_control"] or self.o["maintenance_native"]):
            return False
        roles=set().union(*self.roles.values())
        heat_activity=self.o.get("heat_activity_entity")
        cool_activity=self.o.get("cool_activity_entity")
        if roles=={"heat","cool"} and heat_activity and heat_activity==cool_activity:
            return False
        if self.o.get("cooling_peer_entity") and "cool" not in self.primary_roles.get(self.o["cooling_peer_entity"],()):
            return False
        if self.o.get("profile_script") and (not self.o["profile_script_verified"] or not self.o.get("profile_device")):
            return False
        if any("heat" in rs for rs in self.roles.values()) and not self.o["space_heating_off_safe"]:
            return False
        return self.capable(self.roles)

    def capable(self,roles):
        for entity,rs in roles.items():
            state=self.hass.states.get(entity)
            attrs=state.attributes if state else {}
            if not {"off",*rs}.issubset(set(attrs.get("hvac_modes") or [])):
                return False
            try:
                if not int(attrs.get("supported_features",0)) & ClimateEntityFeature.TARGET_TEMPERATURE:
                    return False
            except (TypeError,ValueError):
                return False
        return True

    def arm(self,plan,monitor):
        now=monotonic()
        if self.machine.armed or self.o["control_mode"]!=MODE_STANDALONE:
            return self.zone.arm_refused("The zone is already armed or is not in standalone mode.")
        self.zone.health.update(plan,monitor,self._cool_target(plan) if plan.permits_write else None,now)
        self.failover.selected=None
        if not self.zone.health.power_ready:
            return self.zone.arm_refused("Power availability or restoration checks are not ready.")
        if self.failover.configured:
            if self.failover.transfer(now) is True:
                role=self.failover.choose(plan,monitor,now,True)
                return bool(role and self.failover.activate(role,now))
            if not self.failover.primary_ready(now):
                return self.zone.arm_refused("Primary equipment transfer or backup interlock is not ready.")
        if self.heat_only and self.cooling_conflict():
            return self.zone.arm_refused("Cooling activity conflicts with heating-only recovery.")
        if any(v.state=="failed" or v.reason in ("fault_evidence_unknown","activity_evidence_unknown") for k,v in self.zone.health.status.items() if k.startswith("primary_") and (not self.heat_only or k=="primary_heat")):
            return self.zone.arm_refused("Primary equipment fault or required activity evidence is unavailable.")
        advice,_,_,valid=self.calculate(plan,monitor)
        if not valid:
            if plan.reason=="presence_unknown" and self.zone.inputs.presence_waits:
                return self.zone.arm_refused("Presence is still qualifying; other presence inputs may also be unavailable.")
            return self.zone.arm_refused("Climate policy is not ready: "+(plan.reason if not plan.permits_write else monitor.status if monitor.temperature_c is None else advice.reason).replace("_"," ")+".")
        if not self.eligible():
            return self.zone.arm_refused("Equipment capability, configuration or ownership verification failed.")
        if set(self.proof(now))!=set().union(*self.roles.values()):
            return self.zone.arm_refused("Required current equipment activity reports are unavailable.")
        states=self.states()
        active={s.mode for s in states.values() if s.mode!="off"}
        if any(s.mode=="off" and s.action in ("heating","cooling") for s in states.values()):
            return self.zone.arm_refused("Reported OFF mode conflicts with reported equipment activity.")
        if any(value[0] for role,value in self.proof(now).items() if role not in active):
            return self.zone.arm_refused("Activity evidence conflicts with the reported equipment mode.")
        result=self.machine.arm(states,self.roles,now)
        if result:
            self.reset_profile()
            self.failover.waiting_fault=False
            self.failover.recovery_latched=False
            self.failover.phase="normal"
        else:
            self.zone.arm_refused("Equipment modes or native targets conflict or are invalid.")
        return result

    async def _call(self,domain,service,data):
        if not self._heat_only_dispatch_safe(domain,service,data):
            self.machine.stop("heat_only_cooling_conflict")
            return
        if self.failover.selected and not self.failover.backup_safe(monotonic()):
            self.machine.stop("backup_safety_evidence_lost")
            return
        if not self.zone.dispatch_permitted or not self.machine.armed or self.ownership_conflict():
            self.machine.stop("master_paused" if not self.zone.master_enabled else "configuration_changed" if not self.zone.configuration_current else "equipment_ownership_conflict" if self.ownership_conflict() else "disarmed")
            return
        before=self.states()
        if not await self.zone.restart.checkpoint(command_pending=True,command=(domain,service,data)):
            self.machine.stop("restart_storage_unavailable")
            return
        if not self.zone.dispatch_permitted or not self.machine.armed or self.ownership_conflict():
            self.machine.stop("disarmed")
            return
        if not self._heat_only_dispatch_safe(domain,service,data):
            self.machine.stop("heat_only_cooling_conflict")
            return
        current=self.states()
        if (not self.machine._valid(current,self.roles) or set(current)!=set(before)
                or any(not self.machine._same_state(state,before[entity]) for entity,state in current.items())):
            self.machine.stop("external_change")
            return
        if self.failover.selected and not self.failover.backup_safe(monotonic()):
            self.machine.stop("backup_safety_evidence_lost")
            return
        # Reserve evidence may have changed while awaiting durable storage.
        entity=data.get("entity_id")
        requested=data.get("hvac_mode")
        cooling_command=(domain=="climate" and "cool" in self.roles.get(entity,())
                and (requested=="cool" or requested is None and current[entity].mode=="cool")
                or domain=="script" and self.o.get("profile_device") in self.cooling_roles)
        reserve=self.zone.emergency.fixed_failover
        heat_proof=self.proof(monotonic()).get("heat") if cooling_command else None
        if (self.failover.fixed_heater_parallel and cooling_command
                and (not self.fixed_reserve_off_fresh() or reserve.owned
                    or reserve.start_pending or reserve.stop_pending
                    or self.heating_roles and (heat_proof is None or heat_proof[0]
                        or any(current[e].mode!="off" for e in self.heating_roles if e in current)))):
            self.machine.stop("reserve_state_unknown")
            return
        try:
            async with asyncio.timeout(30):
                await self.hass.services.async_call(domain,service,data,blocking=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            self.machine.stop("command_failed")
            _LOGGER.exception("Thermal Rhythm coordinated command failed")

    async def _profile(self,advice,targets,now):
        """Capability-checked native settings and explicitly verified discrete script."""
        o=self.o
        entity=o.get("profile_device")
        if self.failover.selected or not entity or advice.mode!="cool" or entity not in targets:
            self.profile_token=None
            self.profile_progress.clear()
            self.profile_pending=None
            return
        state=self.hass.states.get(entity)
        if state is None or state.state!="cool":
            return
        token=(entity,targets[entity])
        if self.profile_token!=token:
            first=self.profile_token is None
            self.profile_token=token
            self.profile_progress={ "script": not first and not o["profile_reapply_script"] }
        if self.profile_pending:
            attr,value=self.profile_pending
            if state.attributes.get(attr)==value:
                self.profile_progress[attr]=True
                self.profile_pending=None
            elif now-self.profile_sent>=90:
                self.machine.stop("profile_ack_timeout")
                self.profile_status="profile_ack_timeout"
                return
            else:
                return
        if not same(finite_number(state.attributes.get("temperature")),targets[entity]):
            return
        for attr,key,choices,feature,service in (
            ("fan_mode","profile_fan","fan_modes",ClimateEntityFeature.FAN_MODE,"set_fan_mode"),
            ("swing_mode","profile_swing","swing_modes",ClimateEntityFeature.SWING_MODE,"set_swing_mode"),
            ("preset_mode","profile_preset","preset_modes",ClimateEntityFeature.PRESET_MODE,"set_preset_mode")):
            value=o[key]
            if not value or self.profile_progress.get(attr):
                continue
            if not int(state.attributes.get("supported_features",0)) & feature or value not in (state.attributes.get(choices) or []):
                self.machine.stop("unsupported_device_profile")
                self.profile_status="unsupported_"+attr
                return
            if state.attributes.get(attr)==value:
                self.profile_progress[attr]=True
                continue
            self.profile_pending=(attr,value)
            self.profile_sent=now
            self.profile_status="applying_"+attr
            await self._call("climate",service,{"entity_id":entity,attr:value})
            return
        script=o.get("profile_script")
        if script and not self.profile_progress.get("script"):
            if not o["profile_script_verified"] or not script.startswith("script."):
                self.machine.stop("unverified_profile_script")
                return
            self.profile_progress["script"]=True  # never retry an uncertain IR action
            self.profile_status="script_sent_unverified"
            await self._call("script",script.split(".",1)[1],{})
            return
        self.profile_status="applied" if not script else "script_sent_unverified"

    def _accept_manual(self,plan,monitor,now):
        """Accept only a single primary setpoint change, never a mode change."""
        m=self.machine
        if (not m.armed or m.pending or m.stopping_role or self.profile_pending or self.failover.selected
                or not self.zone.manual.permitted(plan,monitor) or not self.eligible()):
            return
        states=self.states()
        if not m._valid(states,self.roles) or set(states)!=set(m.baseline):
            return
        changed=[e for e,s in states.items() if not m._same_state(s,m.baseline[e])]
        if len(changed)!=1:
            return
        entity=changed[0]
        state=states[entity]
        if state.mode not in ("heat","cool") or state.mode!=m.baseline[entity].mode or state.mode!=m.active_role:
            return
        if sum(state.mode in rs for rs in self.roles.values())!=1 or any(s.mode not in ("off",state.mode) for s in states.values()):
            return
        proof=self.proof(now)
        if set(proof)!=set().union(*self.roles.values()) or any(v[0] for r,v in proof.items() if r!=state.mode):
            return
        manual=self.zone.manual
        if not manual.accept(self.hass.states.get(entity),state.mode,state.target,plan,monitor,entity):
            return
        # Never accept an override that would collapse the physical, rounded band.
        _,_,_,valid=self.calculate(plan,monitor)
        if not valid:
            manual.hold.clear("manual_band_conflict")
            m.stop("manual_band_conflict")
            return
        m.baseline=dict(states)
        m.status="manual_override"

    async def evaluate(self,plan,monitor):
        now=monotonic()
        health=self.zone.health
        self.zone.boiler_info={"status":"paused"} if self.o["modulating_boiler"] else {}
        shared_result=self.calculate(plan,monitor) if self.o["shared_heat_room_entities"] else None
        health.update(plan,monitor,self._cool_target(plan) if plan.permits_write else None,now,
            shared_demand=(shared_result[3] and shared_result[0].mode=="heat") if shared_result is not None else None)
        fail=self.failover
        cold_confirmed=False
        if fail.parallel and not fail.selected:
            cold_confirmed=(fail.cold_watch.update(now,monitor.temperature_c,self.zone.monitor_report,
                self.o["backup_heat_target_c"],self.o["failed_start_minutes"]*60,
                source=self.zone.monitor_source)=="temperature_unserved")
        await self.narrow_unavailable_cooling()
        await self.restore_full_scope(plan,monitor,now)
        suspended=False
        primary_roles={"heat"} if self.heat_only else set().union(*self.primary_roles.values())
        if self.heat_only and self.machine.armed and self.cooling_conflict():
            recover=self.zone.restart.can_wait_for_ac()
            self.machine.stop("heat_only_cooling_conflict")
            if recover:
                self.zone.emergency.stop("primary_control_disarmed")
                await self.zone.restart.wait_for_ac()
            fail.phase="manual_intervention"
            suspended=True
        elif self.o["control_mode"]=="emergency_only":
            # The separately armed emergency adapter owns the backup. The
            # transfer-interlock failover is inactive in this operating mode.
            fail.phase="notify_only" if any(health.failed(role) for role in ("heat","cool")) else "normal"
            suspended=True
        elif fail.selected:
            if not fail.backup_safe(now):
                self.machine.stop("backup_safety_evidence_lost")
                fail.phase="backup_failed" if fail.parallel else ("transfer_lost" if fail.transfer(now) is not True or not health.primary_off(now) else "backup_failed")
                suspended=True
            elif fail.phase=="recovery_ready":
                suspended=True
            elif self.machine.armed:
                fail.phase="recovery_verification" if fail.recovery(now) else "backup_active"
            else:
                fail.phase="manual_intervention"
                suspended=True
        elif not health.power_ready:
            fail.phase=health.power_status
            suspended=True
            if self.machine.pending or self.profile_pending:
                self.machine.stop("power_interrupted_command")
            self.machine.quiet_since=None
        elif fail.fixed_heater_parallel and any(
                v.reason=="unavailable" for k,v in health.status.items() if k=="primary_heat"):
            # Keep the ordinary controller quiet while the independent fixed
            # heater adapter times an outage. A command in flight is ambiguous.
            suspended=True
            fail.phase="suspect"
            self.machine.quiet_since=None
            if self.machine.pending or self.profile_pending:
                self.machine.stop("fault_during_pending_command")
        elif (self.machine.armed and not self.heat_only
                and self.zone.restart.reported_cooling_allowed and self.zone.restart.unavailable_reported_cooling()):
            # A lost cooler that could not safely narrow to heat-only is a
            # recoverable communication fault, not a new ownership decision.
            self.machine.stop("reported_cooler_unavailable")
            fail.phase="suspect"
            suspended=True
        elif fail.configured and any(v.state=="suspect" and v.reason=="unavailable" for k,v in health.status.items() if k.startswith("primary_")):
            # Preserve a previously granted session during the failure-detection
            # grace period, but never dispatch or retry while state is unknown.
            suspended=True
            fail.phase="suspect"
            self.machine.quiet_since=None
            if self.machine.pending or self.profile_pending:
                self.machine.stop("fault_during_pending_command")
                fail.phase="manual_intervention"
        elif cold_confirmed or any(health.failed(role) for role in primary_roles):
            fail.waiting_fault=True
            role=fail.choose(plan,monitor,now,self.machine.armed)
            if self.machine.pending or self.profile_pending:
                self.machine.stop("fault_during_pending_command")
                fail.phase="manual_intervention"
                suspended=True
            elif self.machine.armed and not fail.waiting_changes_safe(now):
                self.machine.stop("external_change_during_fault")
                fail.phase="manual_intervention"
                suspended=True
            elif role and self.machine.armed and fail.activate(role,now):
                suspended=False
            else:
                suspended=True
                self.machine.quiet_since=None
                if self.o["failover_policy"]=="notify" or not fail.configured:
                    self.machine.stop("primary_fault")
        elif any(v.reason in ("fault_evidence_unknown","activity_evidence_unknown") for k,v in health.status.items() if k.startswith("primary_") and (not self.heat_only or k=="primary_heat")):
            self.machine.stop("health_evidence_unknown")
            fail.phase="manual_intervention"
            suspended=True
        elif fail.waiting_fault:
            self.machine.stop("primary_recovered_rearm_required")
            fail.phase="manual_intervention"
            suspended=True
        elif fail.configured and not fail.primary_ready(now):
            self.machine.stop("transfer_not_primary_safe")
            fail.phase="waiting_for_confirmation"
            suspended=True
        else:
            fail.phase="normal"
        if (self.machine.armed and monitor.temperature_c is None and plan.permits_write
                and self.zone.restart.durable and self.zone.restart.enabled
                and not self.machine.pending and not self.profile_pending
                and self.zone.dispatch_permitted and not self.ownership_conflict()):
            # A settled authorized session can wait for a usable room sensor
            # while the native thermostat retains its last protected setpoint.
            self.machine.status="waiting_for_room_evidence"
            self.machine.quiet_since=None
            suspended=True
        elif self.machine.armed and (not plan.permits_write or monitor.temperature_c is None or self.ownership_conflict() or self.o["control_mode"]!=MODE_STANDALONE):
            self.machine.stop("scope_suspended")
            suspended=True
        if fail.selected and self.zone.manual.hold.role:
            self.zone.manual.hold.clear("cancelled_failover")
        if not suspended and fail.phase=="normal":
            self._accept_manual(plan,monitor,now)
        advice,heat,cool,valid=shared_result if shared_result is not None else self.calculate(plan,monitor,boiler_now=now if not suspended else None)
        if fail.fixed_heater_parallel and advice.mode=="cool" and not self.fixed_reserve_off_fresh():
            # A settled durable session may safely request idle while waiting
            # for the reserve; never start cooling on unknown reserve state.
            if not (self.zone.restart.durable and self.zone.restart.enabled
                    and self.machine.armed and not self.machine.pending and not self.profile_pending):
                suspended=True
                if self.machine.armed:
                    self.machine.stop("reserve_state_unknown")
            from .environment import HVACAdvice
            advice=HVACAdvice("idle","reserve_state_unknown")
        if (fail.fixed_heater_parallel and self.zone.emergency.armed
                and (self.zone.emergency.fixed_failover.owned or self.zone.emergency.fixed_failover.start_pending
                     or self.zone.emergency.fixed_failover.stop_pending)
                and advice.mode=="cool"):
            suspended=True
        if fail.selected and fail.recovery_latched:
            from .environment import HVACAdvice
            advice=HVACAdvice("idle","verified_primary_recovery")
        
        selected=self.hass.states.get(self.o["profile_device"]) if self.o.get("profile_device") else None
        if selected is None or selected.state!="cool":
            self.profile_token=None
            self.profile_pending=None
            self.profile_progress.clear()
        standby=advice.reason in ("native_standby_scheduled","native_standby_protected")
        if self.o["modulating_boiler"] and (suspended or self.zone.boiler_info["status"]=="paused"):
            self.zone.boiler.reset()
        targets=heat if advice.mode=="heat" else cool if advice.mode=="cool" else {}
        if self.zone.master_enabled and self.machine.armed and not suspended:
            if self.o["control_mode"]!=MODE_STANDALONE or not valid or not self.eligible():
                self.machine.stop("scope_suspended")
            else:
                # A profile command may still be awaiting acknowledgement. Do not start
                # another profile or actuator operation until it resolves or disarms.
                if self.profile_pending and advice.mode=="cool":
                    states=self.states()
                    if self.machine._inspect(states,self.roles,now):
                        proof=self.proof(now)
                        active={s.mode for s in states.values() if s.mode!="off"}
                        if set(proof)!=set().union(*self.roles.values()) or any(v[0] for r,v in proof.items() if r not in active):
                            self.machine.stop("activity_confirmation_unavailable_or_conflicting")
                        else:
                            await self._profile(advice,targets,now)
                else:
                    if advice.mode!="cool":
                        self.profile_pending=None
                        if not any(s.mode=="cool" for s in self.states().values()):
                            self.profile_token=None
                            self.profile_progress.clear()
                    states=self.states()
                    command=self.machine.step(states,self.roles,self.proof(now),advice.mode,targets,now,
                        dwell=self.o["changeover_minutes"]*60,compressor=self.o["compressor_off_minutes"]*60,
                        min_run=self.o["compressor_run_minutes"]*60,
                        urgent=advice.reason in ("protected_low","protected_high"),
                        shutdown_timeout=self.o["shutdown_timeout_minutes"]*60,
                        separate_start=self.separate_heat_starts(states,advice.mode),
                        demanded_role="idle" if standby else advice.mode)
                    if command:
                        if command.mode=="off" or command.mode_only:
                            await self._call("climate","set_hvac_mode",{"entity_id":command.entity,"hvac_mode":command.mode})
                        else:
                            data={"entity_id":command.entity,"temperature":command.target}
                            if self.states()[command.entity].mode!=command.mode:
                                data["hvac_mode"]=command.mode
                            await self._call("climate","set_temperature",data)
                    elif self.machine.armed and self.machine.status=="maintaining_cool":
                        await self._profile(advice,targets,now)
        if fail.selected and fail.recovery_latched and self.machine.armed and self.machine.status=="idle" and self.machine.quiet_since is not None and now-self.machine.quiet_since>=self.o["changeover_minutes"]*60:
            self.machine.stop("primary_recovery_ready_rearm_required")
            fail.phase="recovery_ready"
        if self.zone.restart.journal_pending and self.machine.armed and self.machine.pending is None and self.profile_pending is None:
            if not await self.zone.restart.checkpoint():
                self.machine.stop("restart_storage_unavailable")
        return {"requested_hvac_mode":advice.mode,"hvac_decision_reason":advice.reason,
            "temperature_demand_mode":"idle" if standby else advice.mode,
            "native_standby_policy":advice.reason.removeprefix("native_standby_") if standby else None,
            "heat_only_recovery":self.heat_only and self.machine.armed,
            "reported_cooling_recovery":self.reported_cooling_recovery and self.machine.armed,
            "reported_cooling_policy":self.zone.restart.reported_cooling_allowed,
            "heat_start_threshold_c":self.heat_start_threshold_c,
            "heating_targets":heat,"cooling_targets":cool,"scope_valid":valid,
            "comfort_targets":self.comfort_targets,"comfort_roles":self.comfort_roles,
            "profile_status":self.profile_status,"equipment_mode":self.o["equipment_mode"],
            "scope_equipment":list(self.roles),"shared_heat_rooms":dict(self.shared_rooms),"control_status":self.machine.status,
            "failover_phase":fail.phase,"selected_backup":fail.selected,
            "armed":self.machine.armed}
