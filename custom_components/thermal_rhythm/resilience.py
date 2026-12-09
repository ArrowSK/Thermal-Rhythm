"""Pure equipment health, fault timing and conservative backup authorization."""
from dataclasses import dataclass, field
from .engine import finite_number

FAILURES=("unavailable","lockout","failed_start")

def outlet_heat_evidence(outlet_c,room_c,*,outlet_report,room_report,now,max_age,minimum_delta):
    """Classify fresh temperature readings as suggestive, never as proof of off/on.

    A warm outlet can have other causes, and an operating heat pump can have a
    cool outlet during defrost or when its compressor is idle. Callers must not
    use this indication as physical isolation or shutdown confirmation.
    All timestamps must use the same time base and temperatures are Celsius.
    """
    values=list(map(finite_number,(outlet_c,room_c,outlet_report,room_report,now,max_age,minimum_delta)))
    if None in values:
        return "unavailable"
    outlet,room,outlet_time,room_time,instant,age,delta=values
    if age<=0 or delta<=0 or not -50<=outlet<=100 or not -50<=room<=100:
        return "unavailable"
    if not 0<=instant-outlet_time<=age or not 0<=instant-room_time<=age:
        return "unavailable"
    return "warm_air_suggested" if outlet-room>=delta else "inconclusive"

def backup_heat_observation(*, activity_configured, activity, outlet_evidence):
    """Describe confidence without upgrading an IR state or warm air to proof."""
    if activity_configured is True:
        if activity is True:
            return "independent_activity"
        if activity is False:
            return "conflicting_evidence" if outlet_evidence=="warm_air_suggested" else "independent_inactive"
        return "activity_unknown"
    if activity_configured is not False:
        return "unknown"
    if outlet_evidence=="warm_air_suggested":
        return "warm_air_suggested"
    return "unconfirmed"

def backup_devices(options):
    result={}
    for role in ("heat","cool"):
        entity=options.get("backup_"+role+"_entity")
        if entity:
            if entity in result:
                raise ValueError("backup roles must use distinct entities")
            result[entity]=frozenset((role,))
    return result

def backup_scope_issue(primary, backup, cooling_peer, *, parallel_heat_pump=False):
    """Explain a rejected role assignment; parallel role use requires opt-in."""
    roles=set().union(*primary.values())
    backup_roles=set().union(*backup.values()) if backup else set()
    shared=set(primary)&set(backup)
    if shared:
        allowed=(parallel_heat_pump is True and len(shared)==1 and
                 all(primary[entity]==frozenset(("cool",)) and backup[entity]==frozenset(("heat",)) for entity in shared)
                 and any("heat" in r for entity,r in primary.items() if entity not in shared))
        if not allowed:
            return "backup_primary_duplicate"
    if not backup_roles<=roles:
        return "backup_role_missing"
    if cooling_peer in backup and not (parallel_heat_pump is True and cooling_peer in shared):
        return "backup_peer_duplicate"
    return None

@dataclass(frozen=True)
class Health:
    state: str
    reason: str
    since: float | None = None

@dataclass
class FixedHeaterFailover:
    """Plan one heater transfer from current observations without device I/O.

    A fresh instance starts with no ownership of the heater. The caller must
    reconcile persisted command records before allowing a new attempt.
    """
    unavailable_since: float | None = None
    recovery_since: float | None = None
    recovery_report: float | None = None
    recovery_source: str | None = None
    owned: bool = False
    start_pending: bool = False
    stop_pending: bool = False

    def reset_recovery(self):
        self.recovery_since=self.recovery_report=self.recovery_source=None

    @staticmethod
    def recovery_evidence(room_c,target_c,start_below_c,boiler_action):
        room,target,boundary=map(finite_number,(room_c,target_c,start_below_c))
        return (room is not None and boundary is not None and room>=boundary
                and (boiler_action=="heating" or target is not None and room>=target))

    def recovery_confirmed(self,now,*,room_c,target_c,start_below_c,boiler_action,
                           recovery_delay,room_report,room_source):
        """Stable recovery evidence is not attribution of room heat to the boiler."""
        report=finite_number(room_report)
        return (self.recovery_evidence(room_c,target_c,start_below_c,boiler_action)
                and self.recovery_since is not None and now-self.recovery_since>=recovery_delay
                and self.recovery_report is not None and report is not None
                and report>self.recovery_report and room_source==self.recovery_source)

    def update(self, now, *, available, delay, heater_state, room_c, target_c, start_below_c,
               boiler_action, recovery_delay, permitted, room_report, room_source):
        now, delay, recovery_delay = map(finite_number, (now, delay, recovery_delay))
        room_c, target_c, start_below_c = map(finite_number, (room_c, target_c, start_below_c))
        if (now is None or delay is None or delay < 0 or recovery_delay is None
                or recovery_delay < 0 or type(available) is not bool
                or room_c is None or start_below_c is None):
            self.unavailable_since = None
            self.reset_recovery()
            return "inputs_unknown"
        if permitted is not True:
            self.unavailable_since = None
            self.reset_recovery()
            return "not_permitted"
        if self.start_pending:
            if heater_state == "heat":
                self.start_pending = False
                self.owned = True
                return "backup_active_unconfirmed"
            if heater_state == "off":
                return "awaiting_start"
            return "heater_unknown"
        if self.stop_pending:
            if heater_state == "off":
                self.stop_pending = self.owned = False
                self.unavailable_since = None
                self.reset_recovery()
                return "backup_stopped"
            if heater_state == "heat":
                return "awaiting_stop"
            return "heater_unknown"
        if self.owned and heater_state != "heat":
            self.owned = False
            return "manual_or_external_change"
        if available:
            self.unavailable_since = None
            if not self.owned:
                self.reset_recovery()
                return "normal"
            report=finite_number(room_report)
            if (not self.recovery_evidence(room_c,target_c,start_below_c,boiler_action)
                    or report is None or not isinstance(room_source,str) or not room_source):
                self.reset_recovery()
                return "waiting_for_recovery"
            if (self.recovery_since is None or now<self.recovery_since
                    or room_source!=self.recovery_source or report<self.recovery_report):
                self.recovery_since=now
                self.recovery_report=report
                self.recovery_source=room_source
            if self.recovery_confirmed(now,room_c=room_c,target_c=target_c,start_below_c=start_below_c,
                    boiler_action=boiler_action,recovery_delay=recovery_delay,
                    room_report=report,room_source=room_source):
                return "stop_backup"
            return "waiting_for_recovery"
        self.reset_recovery()
        if self.owned:
            return "backup_active_unconfirmed"
        if heater_state != "off":
            return "heater_not_available_for_control"
        if self.unavailable_since is None or now < self.unavailable_since:
            self.unavailable_since = now
        if now - self.unavailable_since < delay:
            return "waiting_for_boiler"
        return "start_backup" if room_c < start_below_c else "waiting_for_cold"

@dataclass
class UnservedHeatWatch:
    """Detect sustained cold demand, without claiming the boiler has failed.

    The caller must pass a validated fresh room measurement and its report
    timestamp. Two distinct reports are required; a single cached observation
    must not become confirmed merely because time has passed.
    """
    since: float | None = None
    first_report: float | None = None
    source: str | None = None

    def update(self,now,temperature,report,threshold,confirmation_seconds,*,source,require_new_report=True):
        now,temperature,report,threshold,delay=map(finite_number,
            (now,temperature,report,threshold,confirmation_seconds))
        if None in (now,temperature,report,threshold,delay) or delay<0 or not isinstance(source,str) or not source:
            self.since=self.first_report=self.source=None
            return "unknown"
        if source!=self.source:
            self.since=self.first_report=None
            self.source=source
        if temperature>=threshold:
            self.since=self.first_report=None
            return "normal"
        if self.since is None or now<self.since or report<self.first_report:
            self.since,self.first_report=now,report
        if now-self.since>=delay and (report>self.first_report or require_new_report is False):
            return "temperature_unserved"
        return "waiting"

@dataclass
class UnverifiedHeatAttempt:
    """Plan one opt-in IR heating attempt; reported mode is not physical proof.

    The adapter must persist ``attempt_recorded`` before sending either command.
    This object never sends commands and cannot establish actual equipment state.
    After restart a persisted record suppresses a blind repeat.
    """
    attempt_recorded: bool = False
    stop_requested_at: float | None = None

    def next_action(self, now, *, opted_in, armed, master_enabled, valid_temperature,
                    sustained_cold, supported, exclusive_owner, load_verified,
                    reported_mode, dwell_seconds):
        now,dwell=map(finite_number,(now,dwell_seconds))
        if now is None or dwell is None or dwell<0:
            return "inputs_unknown"
        if not all(x is True for x in (opted_in,armed,master_enabled,valid_temperature,
                                        sustained_cold,supported,exclusive_owner,load_verified)):
            return "not_permitted"
        if reported_mode not in ("off","heat","cool","dry","fan_only"):
            return "equipment_unavailable"
        if self.attempt_recorded:
            if self.stop_requested_at is None:
                return "already_attempted"
            if now<self.stop_requested_at or now-self.stop_requested_at<dwell:
                return "waiting_after_off_attempt"
            return "send_heat_once"
        # An IR entity's reported "off" or "heat" can be wrong after a remote
        # command. Attempt a discrete off and wait in every mode; this still
        # does not prove that the appliance received it.
        return "persist_attempt_before_off"

    def record_stop(self,now):
        now=finite_number(now)
        if self.attempt_recorded or now is None:
            return False
        self.attempt_recorded=True
        self.stop_requested_at=now
        return True

    def record_heat(self,now,dwell_seconds):
        now,dwell=map(finite_number,(now,dwell_seconds))
        if (now is not None and dwell is not None and dwell>=0 and self.attempt_recorded
                and self.stop_requested_at is not None and now-self.stop_requested_at>=dwell):
            self.stop_requested_at=None
            return True
        return False

    def reset_after_recovery(self, *, fresh_temperature, sustained_recovery):
        """Rearm the episode only after independently observed room recovery."""
        if fresh_temperature is not True or sustained_recovery is not True:
            return False
        self.attempt_recorded=False
        self.stop_requested_at=None
        return True

@dataclass
class HealthTracker:
    """Thermal deficit without activity is evidence, not proof of isolation."""
    started: dict = field(default_factory=dict)
    demand_since: dict = field(default_factory=dict)
    trend: dict = field(default_factory=dict)
    last: dict = field(default_factory=dict)

    def update(self,role,now,*,available, fault=None, fault_required=False,
               activity=None, activity_required=False, demand=False,
               commanded=False, indoor=None, report=None, grace=300,
               start_timeout=900, trend_timeout=1800, suppress=False, source=None, target=None, protection_near=False):
        if suppress:
            self.started.pop(role,None); self.demand_since.pop(role,None); self.trend.pop(role,None)
            result=Health("suspect","startup_grace")
        elif fault is True:
            result=Health("failed","lockout",self.started.setdefault((role,"lockout"),now))
        elif not available:
            start=self.started.setdefault((role,"unavailable"),now)
            result=Health("failed" if now-start>=grace else "suspect","unavailable",start)
        elif fault_required and fault is None:
            result=Health("suspect","fault_evidence_unknown")
        elif activity_required and activity is None:
            result=Health("suspect","activity_evidence_unknown")
        elif demand and commanded and activity is False:
            start=self.demand_since.setdefault(role,now)
            result=Health("failed" if now-start>=start_timeout else "suspect","failed_start",start)
        elif (demand and commanded and (activity is True or activity is None and not activity_required)
                and finite_number(indoor) is not None and finite_number(report) is not None):
            self.demand_since.pop(role,None)
            normal=Health("normal","active" if activity is True else "reported_demand_unverified")
            old=self.trend.get(role)
            sign=1 if role in ("heat","primary_heat","backup_heat") else -1
            target=finite_number(target)
            if (old is None or old["source"]!=source or now<old["started"]
                    or report<old["report"]):
                old={"source":source,"started":now,"report":report,"samples":[],
                     "bad_since":None,"anchor":(now,indoor,report),"target":target}
                self.trend[role]=old
            # Keep the existing faster assessment near a protected limit.
            # Ordinary comfort diagnostics below cannot change failback timing.
            anchor=old["anchor"]
            protective_suspect=False
            if now-anchor[0]>=trend_timeout and report-anchor[2]>=trend_timeout and report>anchor[2]:
                protective_suspect=(indoor-anchor[1])*sign<0.2
                if not protective_suspect:
                    old["anchor"]=(now,indoor,report)
            if old["samples"] and report-old["report"]>900:
                # A long reporting gap cannot establish continuous underperformance.
                old["samples"].clear()
                old["bad_since"]=None
            if target!=old["target"]:
                old["bad_since"]=None
                old["target"]=target
            fresh=not old["samples"] or report>old["report"]
            if fresh:
                # At most one sample per minute; repeated evaluations of a
                # cached sensor value are not independent measurements.
                if not old["samples"] or report-old["samples"][-1][0]>=60:
                    old["samples"].append((report,indoor))
                old["report"]=report
            observation=max(3600,trend_timeout)
            old["samples"]=[sample for sample in old["samples"] if sample[0]>=report-observation]
            early=[sample for sample in old["samples"] if sample[0]<=report-observation+900]
            recent=[sample for sample in old["samples"] if sample[0]>=report-900]
            result=normal
            qualified=(len(early)>=3 and len(recent)>=3
                       and early[-1][0]-early[0][0]>=300
                       and recent[-1][0]-recent[0][0]>=300
                       and now-old["started"]>=observation
                       and report-early[0][0]>=observation-300
                       and target is not None)
            if qualified:
                before=sum(v for _,v in early)/len(early)
                after=sum(v for _,v in recent)/len(recent)
                deficit=(target-after)*sign
                progress=(after-before)*sign
                if deficit>=1.0 and progress< -0.2:
                    if fresh and old["bad_since"] is None:
                        old["bad_since"]=(now,report)
                    if old["bad_since"] is not None:
                        since,first_report=old["bad_since"]
                        if now-since>=1800 and report-first_report>=1800:
                            result=Health("suspect","insufficient_recovery",since)
                        else:
                            result=Health("suspect","slow_recovery",now)
                else:
                    old["bad_since"]=None
                    if deficit>=1.0 and progress<0.2:
                        result=Health("suspect","slow_recovery",now)
            else:
                old["bad_since"]=None
            if protection_near and protective_suspect:
                result=Health("suspect","insufficient_recovery",anchor[0])
        else:
            result=Health("normal","available")
        for reason in ("lockout","unavailable"):
            if result.reason!=reason:
                self.started.pop((role,reason),None)
        if result.reason!="failed_start":
            self.demand_since.pop(role,None)
        if result.reason not in ("active","reported_demand_unverified","insufficient_recovery","slow_recovery"):
            self.trend.pop(role,None)
        self.last[role]=result
        return result

@dataclass
class PowerGuard:
    """On = mains available. Unknown is never restored power."""
    last: bool | None = None
    restored: float | None = None

    def update(self,now,value,grace,*,configured=True):
        if not configured:
            return "not_configured"
        if value is not True:
            self.last=value
            self.restored=None
            return "power_off" if value is False else "power_unknown"
        if self.last is not True:
            self.restored=now
        self.last=True
        return "startup_grace" if now-self.restored<grace else "power_ready"

@dataclass
class BackupAuthorization:
    approval_until: float | None = None
    approval_role: str | None = None

    def clear(self):
        self.approval_until=self.approval_role=None

    def approve(self,now,role):
        if role not in ("heat","cool"):
            return False
        self.approval_role=role
        self.approval_until=now+600
        return True

    def allowed(self,now,role,policy):
        return policy=="automatic" or (policy=="manual" and self.approval_role==role
            and self.approval_until is not None and now<=self.approval_until)

def select_backup(role,health,*,policy,authorized,eligible,transfer,primary_off,backup_off,
                  power_ready,plan_valid,demand_present,session_armed):
    """No actuator output. Transfer evidence must physically prevent primary restart."""
    if role not in ("heat","cool") or health.state!="failed":
        return "normal"
    if not demand_present:
        return "failed_no_demand"
    if policy=="notify":
        return "notify_only"
    if not session_armed:
        return "manual_intervention"
    if not authorized:
        return "approval_required"
    if not eligible or not plan_valid or not power_ready:
        return "backup_ineligible"
    if transfer is not True or not primary_off or not backup_off:
        return "waiting_for_confirmation"
    return "backup_ready"

def select_parallel_heat_pump(health,*,enabled,authorized,session_armed,eligible,
                              electrical_capacity_verified,cooling_inactive,
                              competing_writer,power_ready,plan_valid,demand_present,
                              temperature_unserved=False):
    """Plan an opt-in parallel heat-pump fallback without claiming isolation.

    This decision has no actuator output and does not apply to ordinary
    heaters. A failed boiler can restart; the owner must verify the combined
    load. Cooling inactivity must be independently established; an assumed IR
    state or warm-air inference alone is not proof of shutdown.
    """
    if health.state!="failed" and temperature_unserved is not True:
        return "normal"
    if demand_present is not True:
        return "failed_no_demand"
    if enabled is not True:
        return "notify_only"
    if session_armed is not True:
        return "manual_intervention"
    if authorized is not True:
        return "approval_required"
    if (eligible is not True or electrical_capacity_verified is not True
            or competing_writer is not False or power_ready is not True or plan_valid is not True):
        return "backup_ineligible"
    if cooling_inactive is not True:
        return "waiting_for_cooling_confirmation"
    return "backup_ready"

def essential_target(role,requested,essential,lower,upper):
    """Backup uses essential demand only and respects Pet Guard."""
    values=list(map(finite_number,(requested,essential,lower,upper)))
    if None in values or values[2]>=values[3] or role not in ("heat","cool"):
        return None
    requested,essential,lower,upper=values
    value=min(requested,essential) if role=="heat" else max(requested,essential)
    return min(upper,max(lower,value))
