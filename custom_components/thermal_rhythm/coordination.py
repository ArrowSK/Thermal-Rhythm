"""Pure shared HVAC demand and break-before-make command planner."""
from dataclasses import dataclass, field
from .engine import finite_number
from .environment import HVACAdvice
from .heating import same

ROLES = ("heat","cool")
STANDBY_POLICIES=("off","scheduled","protected")

def standby_configuration_valid(options,roles):
    """Only explicit opt-in for one autonomous primary appliance per role.

    Shared-room demand and dedicated heating demand control deliberately
    retain their existing switching semantics. Ordinary native heating
    without a coordinator already preserves its thermostat setpoint.
    """
    for role in ROLES:
        policy=options.get(role+"_standby_policy","off")
        if policy not in STANDBY_POLICIES:
            return False
        if policy=="off":
            continue
        if (options.get("control_mode")=="compatibility"
                or options.get("equipment_mode") not in ("combined","reversible","cooling")
                or options.get("shared_heat_room_entities") or options.get("heating_demand_control")
                or sum(role in supported for supported in roles.values())!=1
                or policy=="protected" and not options.get("pet_guard")):
            return False
    return True

def standby_role(advice,season,active,*,heat_enabled,cool_enabled,options):
    """Select a thermostat standby mode only for ordinary satisfied demand.

    Preserve explicit shutdown/protection decisions. In transition season
    retain an allowed reported role; never start an arbitrary role from OFF.
    This is selection, not authority to dispatch.
    """
    if advice.mode!="idle" or advice.reason!="comfort_band":
        return None
    if season=="winter":
        role="heat"
    elif season=="summer":
        role="cool"
    elif season=="transition" and len(active)==1:
        role=next(iter(active))
    else:
        return None
    if (role=="heat" and not heat_enabled or role=="cool" and not cool_enabled
            or role not in ROLES or options.get(role+"_standby_policy","off") not in ("scheduled","protected")):
        return None
    return role

def seasonal_roles(season,indoor,lower,upper,*,heat_enabled,cool_enabled,protection):
    """Prefer the season's role; allow the other only for a protection breach."""
    if not (heat_enabled and cool_enabled):
        return heat_enabled,cool_enabled
    temp,minimum,maximum=map(finite_number,(indoor,lower,upper))
    if season=="winter" and cool_enabled:
        if protection and temp is not None and maximum is not None and temp>maximum:
            return False,True
        return heat_enabled,False
    if season=="summer" and heat_enabled:
        if protection and temp is not None and minimum is not None and temp<minimum:
            return True,False
        return False,cool_enabled
    return heat_enabled,cool_enabled

def configured_season_roles(season,indoor,lower,upper,*,heat_enabled,cool_enabled,pet_guard):
    """Ordinary policy respects season; protection exceptions are explicit plans.

    Keep the historical single-role comfort policy, but do not use a
    protected-temperature breach to activate that role in the opposite season.
    """
    heat,cool=seasonal_roles(season,indoor,lower,upper,
        heat_enabled=heat_enabled,cool_enabled=cool_enabled,protection=False)
    indoor,lower,upper=map(finite_number,(indoor,lower,upper))
    if pet_guard and indoor is not None:
        if season=="summer" and lower is not None and indoor<lower:
            heat=False
        if season=="winter" and upper is not None and indoor>upper:
            cool=False
    return heat,cool

def narrow_transition_roles(indoor,heat,cool,previous,*,lower,upper,protection):
    """Select at most one role when the transition comfort band is too narrow."""
    indoor,heat,cool=map(finite_number,(indoor,heat,cool))
    if indoor is None or heat is None or cool is None:
        return False,False
    if protection and lower is not None and indoor<lower:
        return True,False
    if protection and upper is not None and indoor>upper:
        return False,True
    if heat>=cool:
        # An overlap has contradictory ordinary demands. Keep an existing
        # demand in the overlap, or remain idle until one direction is clear.
        if indoor<cool:
            return True,False
        if indoor>heat:
            return False,True
        return (previous=="heat",previous=="cool")
    if indoor<heat:
        return True,False
    if indoor>cool:
        return False,True
    return (False,True) if previous=="cool" else (True,False)

def scope_devices(options):
    """One declared thermal scope, not an independent controller per device."""
    source = options.get("climate_entity")
    mode = options.get("equipment_mode","heating")
    if mode == "reversible":
        return {source: frozenset(ROLES)}
    if mode == "cooling":
        return {x:frozenset(("cool",)) for x in [source,*options.get("additional_cooling_entities",[])] if x}
    heat = {x:frozenset(("heat",)) for x in [source,*options.get("additional_heating_entities",[])] if x}
    if mode == "combined":
        for x in options.get("additional_cooling_entities",[]):
            if x in heat:
                raise ValueError("duplicate equipment roles")
            heat[x] = frozenset(("cool",))
    return heat

def demand(indoor, heat, cool, season, previous="idle", *, deadband=2.0,
           tolerance=0.3, margin=0.5, lower=None, upper=None,
           ventilating=False, heat_enabled=True, cool_enabled=True):
    """Stateful demand; season is a preference, explicit restriction is a gate."""
    indoor, heat, cool, deadband, tolerance, margin = map(finite_number,
        (indoor,heat,cool,deadband,tolerance,margin))
    if indoor is None or None in (deadband,tolerance,margin) or deadband < 0 or tolerance < 0 or margin < 0:
        return HVACAdvice("idle","invalid_demand")
    if season not in ("winter","summer","transition"):
        return HVACAdvice("idle","season_unknown")
    if (heat_enabled and heat is None) or (cool_enabled and cool is None):
        return HVACAdvice("idle","invalid_target")
    if heat_enabled and cool_enabled and cool-heat < deadband-1e-8:
        return HVACAdvice("idle","invalid_comfort_band")
    if lower is not None or upper is not None:
        lower,upper=map(finite_number,(lower,upper))
        if lower is None or upper is None or lower >= upper:
            return HVACAdvice("idle","invalid_protection")
        if indoor < lower:
            return HVACAdvice("heat" if heat_enabled else "idle","protected_low" if heat_enabled else "protection_unserved_low")
        if indoor > upper:
            return HVACAdvice("cool" if cool_enabled else "idle","protected_high" if cool_enabled else "protection_unserved_high")
    if ventilating:
        return HVACAdvice("idle","ventilation")
    heat_margin=tolerance+(margin if season=="summer" else 0)
    cool_margin=tolerance+(margin if season=="winter" else 0)
    if heat_enabled and indoor < heat-(0 if previous=="heat" else heat_margin):
        return HVACAdvice("heat","indoor_heat_demand")
    if cool_enabled and indoor > cool+(0 if previous=="cool" else cool_margin):
        return HVACAdvice("cool","indoor_cool_demand")
    return HVACAdvice("idle","comfort_band")

@dataclass(frozen=True)
class Equipment:
    mode: str
    target: float | None
    action: str | None = None

@dataclass(frozen=True)
class Command:
    entity: str
    mode: str
    target: float | None = None
    mode_only: bool = False

@dataclass
class Changeover:
    """One command in flight; never start opposite equipment on assumed shutdown."""
    armed: bool = False
    status: str = "disarmed"
    baseline: dict = field(default_factory=dict)
    pending: Command | None = None
    sent: float | None = None
    quiet_since: float | None = None
    active_role: str | None = None
    last_start: float | None = None
    last_stop: dict = field(default_factory=dict)
    desired_role: str = "idle"
    demand_role: str = "idle"
    stopping_role: str | None = None

    def stop(self, reason="disarmed"):
        self.armed=False
        self.status=reason
        self.pending=None
        self.quiet_since=None
        self.active_role=None
        self.desired_role="idle"
        self.demand_role="idle"
        self.stopping_role=None

    @staticmethod
    def _valid(states, roles):
        if set(states)!=set(roles) or not states:
            return False
        for key,state in states.items():
            if state.mode not in ("off",*roles[key]):
                return False
            if state.mode != "off" and finite_number(state.target) is None:
                return False
            if state.action in ("heating","cooling") and state.mode not in ("off",{"heating":"heat","cooling":"cool"}[state.action]):
                return False
            if state.action == "drying" or (state.action == "fan" and state.mode not in ("off","cool","heat")):
                return False
        return True

    def arm(self,states,roles,now):
        if self.armed or not self._valid(states,roles):
            return False
        active={s.mode for s in states.values() if s.mode!="off"}
        if len(active)>1:
            self.stop("existing_hvac_conflict")
            return False
        self.baseline=dict(states)
        self.pending=None
        self.sent=None
        self.last_stop={}
        self.stopping_role=None
        self.quiet_since=None
        self.active_role=next(iter(active),None)
        self.last_start=now if active else None
        self.desired_role=self.active_role or "idle"
        self.demand_role=self.desired_role
        self.armed=True
        self.status="armed"
        return True

    @staticmethod
    def _same_state(a,b):
        return a.mode==b.mode and (a.mode=="off" or same(a.target,b.target))

    def _inspect(self,states,roles,now):
        if not self.armed:
            return False
        if not self._valid(states,roles):
            self.stop("equipment_state_unknown_or_conflicting")
            return False
        if len({s.mode for s in states.values() if s.mode!="off"})>1:
            self.stop("external_hvac_conflict")
            return False
        for key,state in states.items():
            if self.pending and key==self.pending.entity:
                continue
            if not self._same_state(state,self.baseline[key]):
                self.stop("external_change")
                return False
        if self.pending:
            cmd=self.pending
            observed=states[cmd.entity]
            old=self.baseline[cmd.entity]
            # Keep the transaction pending between acknowledged mode activation
            # and the subsequent target request. In particular, manual changes,
            # failover and restart must not treat an interim target as settled.
            if cmd.mode_only and old.mode==cmd.mode:
                if not self._same_state(observed,old):
                    self.stop("external_change")
                    return False
                return True
            if now-self.sent>=90:
                self.stop("ack_timeout")
                return False
            if observed.mode==cmd.mode and (cmd.mode_only or cmd.mode=="off" or same(observed.target,cmd.target)):
                self.baseline=dict(states)
                if not cmd.mode_only:
                    self.pending=None
                self.status="acknowledged"
                return True
            if observed.mode not in (old.mode,cmd.mode) or (observed.mode!="off" and not same(observed.target,old.target) and not same(observed.target,cmd.target)):
                self.stop("external_change")
                return False
            self.status="awaiting_ack"
            return False
        return True

    def step(self,states,roles,proof,desired,targets,now,*,dwell=300,compressor=300,min_run=180,urgent=False,shutdown_timeout=900,separate_start=(),demanded_role=None):
        """proof maps role -> (active flag, report monotonic time) or missing.
        A fresh independent off report plus off HVAC mode is needed before starting.
        """
        if not self._inspect(states,roles,now):
            return None
        available_roles=set().union(*roles.values())
        if desired not in ("idle",*available_roles):
            self.stop("invalid_desired_mode")
            return None
        if any(role not in proof or not isinstance(proof[role][0],bool) or finite_number(proof[role][1]) is None or proof[role][1]>now for role in available_roles):
            self.stop("activity_confirmation_unavailable")
            return None
        active={s.mode for s in states.values() if s.mode!="off"}
        lingering={r for r in available_roles if proof[r][0] and r not in active}
        lingering.update({"heating":"heat","cooling":"cool"}[s.action] for s in states.values() if s.mode=="off" and s.action in ("heating","cooling") and {"heating":"heat","cooling":"cool"}[s.action] not in active)
        if lingering:
            # During legitimate shutdown wait for independent off; never start.
            if not active and self.last_stop and lingering <= set(self.last_stop):
                self.quiet_since=None
                if any(now-self.last_stop[r]>=shutdown_timeout for r in lingering):
                    self.stop("physical_shutdown_timeout")
                else:
                    self.status="waiting_physical_shutdown"
                return None
            self.stop("physical_activity_conflict")
            return None
        # A thermostat may be enabled in standby without a room demand.
        # Keep the demand hysteresis independent of the requested mode.
        self.desired_role=desired
        self.demand_role=desired if demanded_role is None else demanded_role
        if desired!="idle" and any(finite_number(targets.get(k)) is None for k,rs in roles.items() if desired in rs):
            self.stop("unsupported_target")
            return None
        current=next(iter(active),None)
        if current and (current!=desired or self.stopping_role==current):
            self.quiet_since=None
            if self.stopping_role!=current and not urgent and current=="cool" and self.last_start is not None and now-self.last_start<min_run:
                self.status="minimum_run"
                return None
            if self.sent is not None and now-self.sent<30:
                self.status="rate_limited"
                return None
            key=next(k for k,s in states.items() if s.mode==current)
            self.stopping_role=current
            self.last_stop[current]=now
            self.pending=Command(key,"off")
            self.sent=now
            self.status="stopping_"+current
            return self.pending
        if not current:
            self.active_role=None
            waiting=[r for r in available_roles if proof[r][0] or proof[r][1]<self.last_stop.get(r,float("-inf"))]
            if waiting:
                self.quiet_since=None
                if any(now-self.last_stop.get(r,now)>=shutdown_timeout for r in waiting):
                    self.stop("physical_shutdown_timeout")
                else:
                    self.status="waiting_physical_shutdown"
                return None
            self.stopping_role=None
            if self.quiet_since is None:
                self.quiet_since=now
            if desired=="idle":
                self.status="idle"
                return None
            if now-self.quiet_since<max(dwell,compressor if desired=="cool" else 0):
                self.status="changeover_wait"
                return None
        else:
            if any(proof[r][0] for r in available_roles if r!=current):
                self.stop("physical_activity_conflict")
                return None
            if self.active_role!=current:
                self.active_role=current
                self.last_start=now
        if self.sent is not None and now-self.sent<60:
            self.status="rate_limited"
            return None
        if desired=="idle":
            self.status="idle"
            return None
        if self.pending and self.pending.mode_only:
            # The mode has been acknowledged; all ordinary scope, proof, demand
            # and rate checks above have passed again. Recalculate rather than
            # replaying the target that was requested before the mode changed.
            key=self.pending.entity
            self.pending=None
            if states[key].mode==desired and not same(states[key].target,targets[key]):
                self.pending=Command(key,desired,targets[key])
                self.sent=now
                self.status="updating_"+desired
                return self.pending
        for key,rs in roles.items():
            if desired not in rs:
                continue
            observed=states[key]
            if observed.mode!=desired or not same(observed.target,targets[key]):
                if observed.mode=="off" and current and self.quiet_since is None:
                    # Do not start another device unless this session passed all-off dwell.
                    self.stop("group_start_requires_quiet_period")
                    return None
                mode_only=observed.mode=="off" and key in separate_start
                self.pending=Command(key,desired,None if mode_only else targets[key],mode_only=mode_only)
                self.sent=now
                if observed.mode=="off":
                    self.last_start=now
                self.status="starting_"+desired if observed.mode=="off" else "updating_"+desired
                return self.pending
        self.status="maintaining_"+desired
        return None
