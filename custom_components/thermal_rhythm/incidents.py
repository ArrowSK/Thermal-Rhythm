"""Persistent incident lifecycle and notification scheduling; no HA imports."""
from dataclasses import dataclass,field,asdict
from math import isfinite

RANK={"normal":0,"advisory":1,"warning":2,"critical":3}
INTERVALS={"advisory":0,"warning":3600,"critical":900}

@dataclass
class Incident:
    id:str=""
    severity:str="normal"
    reason:str="normal"
    opened:float=0
    candidate_since:float|None=None
    candidate:str=""
    candidate_reason:str=""
    clear_since:float|None=None
    acknowledged:int=0
    snooze_until:float=0
    deliveries:dict=field(default_factory=dict)
    recovery:bool=False
    revision:int=0
    peak_severity:str="normal"
    last_reason:str="normal"
    critical_reasons:list=field(default_factory=list)

    def update(self,now,severity,reason,delay=0,recovery_delay=300):
        if severity not in RANK:
            raise ValueError("invalid severity")
        if severity=="normal":
            self.candidate=""
            self.candidate_reason=""
            self.candidate_since=None
            if self.severity=="normal":
                return
            if self.clear_since is None:
                self.clear_since=now
            if now-self.clear_since>=recovery_delay:
                self.severity="normal"
                self.reason="resolved"
                self.recovery=True
            return
        self.clear_since=None
        if self.recovery:
            # Close the previous episode before opening a fresh one.
            self.reset()
        if self.candidate!=severity or self.candidate_reason!=reason:
            self.candidate=severity
            self.candidate_reason=reason
            self.candidate_since=now
        old_rank=RANK[self.severity]
        new_rank=RANK[severity]
        new_critical=severity=="critical" and reason not in self.critical_reasons
        if (new_rank>old_rank or new_critical) and now-self.candidate_since<delay:
            return
        if 0<new_rank<old_rank and now-self.candidate_since<recovery_delay:
            return
        if self.severity=="normal":
            if now-self.candidate_since<delay:
                return
            self.id=str(int(now*1000))
            self.opened=now
            self.deliveries={}
            self.acknowledged=0
            self.snooze_until=0
        if new_rank>old_rank or new_critical:
            self.revision+=1
            self.acknowledged=0
            self.snooze_until=0
        if severity=="critical" and new_critical:
            self.critical_reasons=(self.critical_reasons+[reason])[-16:]
        self.severity=severity
        self.reason=reason
        self.last_reason=reason
        if new_rank>RANK[self.peak_severity]:
            self.peak_severity=severity

    def reset(self):
        self.id=""
        self.severity=self.reason="normal"
        self.opened=0
        self.candidate_since=self.clear_since=None
        self.candidate=self.candidate_reason=""
        self.acknowledged=0
        self.snooze_until=0
        self.deliveries={}
        self.recovery=False
        self.revision=0
        self.peak_severity=self.last_reason="normal"
        self.critical_reasons=[]

    def acknowledge(self):
        if self.severity!="normal":
            self.acknowledged=max(self.acknowledged,RANK[self.severity])

    def snooze(self,now):
        if self.severity!="normal":
            self.snooze_until=now+3600

    def due(self,key,now,minimum,quiet,notify_recovery):
        previous=self.deliveries.get(key,{})
        if self.recovery:
            return "recovery" if notify_recovery and minimum!="off" and not quiet and previous.get("rank",0)>0 and not previous.get("recovery") else None
        rank=RANK[self.severity]
        # An incident awaiting confirmation of clearance must not send another
        # stale alert/reminder while current evidence says the issue is gone.
        if self.clear_since is not None:
            return None
        if rank<RANK.get(minimum,4) or rank==0:
            return None
        if quiet and rank<3:
            return None
        if self.revision>previous.get("revision",0) or not previous:
            return "alert"
        if self.acknowledged>=rank or (self.snooze_until>now and rank<3) or self.candidate and RANK[self.candidate]<rank:
            return None
        if rank==1:
            return None
        count=previous.get("count",1)
        delay=3600 if rank==2 else 900 if count==1 else 2700 if count==2 else 7200
        if now-previous.get("last",0)>=delay:
            return "reminder"
        return None

    def record(self,key,now,kind):
        old=self.deliveries.get(key,{})
        if kind=="recovery":
            self.deliveries[key]={**old,"recovery":True}
            return
        rank=RANK[self.severity]
        self.deliveries[key]={"rank":max(rank,old.get("rank",0)),"last":now,
            "count":old.get("count",0)+1 if old.get("revision")==self.revision and old.get("rank")==rank else 1,
            "revision":self.revision,
            "recovery":False}

    def dump(self):
        return asdict(self)

    @classmethod
    def load(cls,value):
        if not isinstance(value,dict):
            return cls()
        try:
            obj=cls(**value)
            if obj.severity not in RANK or not isinstance(obj.reason,str) or not isinstance(obj.id,str):
                raise ValueError()
            for n in (obj.opened,obj.snooze_until,obj.clear_since,obj.candidate_since):
                if n is not None and (not isinstance(n,(int,float)) or not isfinite(n) or n<0):
                    raise ValueError()
            if obj.candidate not in ("",*RANK) or type(obj.acknowledged) is not int or not 0<=obj.acknowledged<=3 or type(obj.recovery) is not bool or type(obj.revision) is not int or obj.revision<0 or obj.peak_severity not in RANK or not isinstance(obj.last_reason,str) or not isinstance(obj.candidate_reason,str) or not isinstance(obj.critical_reasons,list) or len(obj.critical_reasons)>16 or any(not isinstance(r,str) for r in obj.critical_reasons):
                raise ValueError()
            if not isinstance(obj.deliveries,dict) or len(obj.deliveries)>100:
                raise ValueError()
            for key,record in obj.deliveries.items():
                if not isinstance(key,str) or not isinstance(record,dict) or type(record.get("rank")) is not int or not 0<=record["rank"]<=3 or type(record.get("count")) is not int or record["count"]<1 or not isinstance(record.get("last"),(int,float)) or not isfinite(record["last"]) or type(record.get("recovery")) is not bool or type(record.get("revision",0)) is not int or not 0<=record.get("revision",0)<=obj.revision:
                    raise ValueError()
            return obj
        except (ValueError,TypeError):
            return cls()

def describe_incident(reason):
    """Explain common operational states without claiming equipment failed."""
    messages={
        "waiting_for_confirmation":"Backup equipment cannot start until its required checks are complete",
        "waiting_for_cooling_confirmation":"Backup heating is waiting for cooling shutdown confirmation",
        "configuration_changed":"Integration settings changed; automatic control requires rearming if it is in use",
        "startup_recovery_overdue":"Automatic climate control has not resumed after 20 minutes. Check Health for missing inputs.",
        "external_controller_active":"The configured legacy controller is active or unavailable; standalone control is paused",
        "failed_no_demand":"Primary equipment is reported unavailable or faulty; there is currently no demand for backup",
        "temperature_monitor_unavailable":"The configured room temperature is unavailable or stale",
        "frost_room_temperature_low":"The monitored room is below the frost-protection threshold; the sensor does not measure pipe temperature",
        "primary_temperature_sensor_unavailable_using_fallback":"The primary room sensor is unavailable; the fallback sensor is in use",
        "too_cold":"The measured room temperature is below its configured protection limit",
        "too_hot":"The measured room temperature is above its configured protection limit",
        "protected_temperature_unserved":"The room is outside its protected range and automatic protection is unavailable",
        "protected_temperature_breached":"The measured room temperature is outside its protected range",
        "idle_backup_unavailable":"Backup equipment remains unavailable. The primary equipment reports normal health.",
        "primary_equipment_unavailable":"Primary equipment remains unavailable. Check its connection and operating state.",
        "protected_temperature_approaching":"The room is approaching its protection limit while equipment or power needs attention",
        "equipment_failed":"Equipment reports a fault or has remained unavailable; verify the appliance",
        "primary_restart_unresolved_command":"Primary heating remains disarmed because a prior command was not reconciled",
        "primary_restart_unresolved_recovery":"Primary heating remains disarmed because an earlier restart reconciliation was interrupted",
        "primary_restart_checkpoint_changed":"Automatic recovery is blocked because current equipment or ownership reports do not match the saved state; review the reported difference",
        "primary_restart_waiting_for_checkpoint_match":"Automatic recovery is waiting for equipment or ownership reports to settle",
        "primary_restart_waiting_for_initial_arm":"Auto is enabled and recovery checks have not yet passed; retries continue",
        "primary_restart_waiting_for_ownership":"An equipment dependency differs from the authorised ownership record; automatic retries continue but writes remain blocked",
        "primary_restart_heater_unavailable":"Primary heating has not reported availability for ten minutes; automatic retries continue",
        "primary_restart_storage_unavailable":"Primary restart authorization storage is unavailable",
        "primary_restart_waiting_for_fresh_evidence":"Primary heating is still waiting for fresh restart evidence",
        "primary_restart_waiting_for_cooling_reconciliation":"Primary recovery is waiting for cooling reconciliation; check the cooling appliance",
        "primary_restart_waiting_for_command_reconciliation":"Primary recovery is waiting for a fresh settled report of an interrupted native heating command",
        "primary_heat_only_recovery":"Heating-only recovery is active; cooling is blocked until reliable evidence or explicitly authorized protective rearming restores the scope",
        "reported_cooling_recovery":"Emergency recovery restored combined control using explicitly accepted reported AC state; physical cooling inactivity and delivery are not verified",
        "heat_only_cooling_conflict":"Heating-only recovery stopped automatic commands because cooling activity conflicts with the recovered scope; check both appliances",
        "reserve_not_ready":"Primary control is available but the stationary reserve is not ready",
        "reserve_state_unknown":"Cooling is blocked because the stationary reserve state is unknown",
        "equipment_lockout":"Equipment reports a lockout; check its native fault information",
        "equipment_suspect":"An equipment issue is suspected but not confirmed",
        "insufficient_recovery":"The measured room is not warming or cooling as expected while demand is reported; check the equipment, windows and sensor. The cause is not confirmed.",
        "notify_only":"Primary equipment is reported unavailable or faulty; check its current status",
        "normal":"No active climate alert",
        "resolved":"The previous climate alert has cleared",
        "off_attempt_unconfirmed":"Emergency backup: an off command was attempted before heating; actual equipment state is unconfirmed",
        "heat_attempt_unconfirmed":"Emergency backup heating command was attempted; actual heating is not confirmed. Check the room temperature and equipment",
        "stop_attempt_unconfirmed":"The backup heater was asked to stop; its reported off state has not yet been confirmed",
        "inputs_unknown":"Backup cannot establish current boiler or room data; check the equipment and sensors",
        "heat_attempt_warm_air_suggested":"After the backup heating attempt the outlet sensor suggests warm air; actual equipment mode and heating remain unconfirmed",
        "previous_attempt_unconfirmed":"A previous emergency backup attempt remains unconfirmed and will not be automatically repeated",
        "emergency_external_change":"Emergency backup stopped because the reported appliance mode changed or did not settle to off; physical shutdown is unconfirmed",
        "emergency_attempt_expired":"Emergency backup stopped because the waiting period expired; check the equipment before rearming",
        "emergency_command_failed":"Emergency backup command failed; it will not be retried automatically",
        "emergency_conditions_unavailable":"Emergency backup control stopped because required inputs or exclusive control are unavailable",
        "storage_unavailable":"Emergency backup control stopped because its attempt state could not be saved",
        "unsupported_backup_target":"Emergency backup cannot use the configured target within the device and protection limits",
    }
    return messages.get(reason,str(reason).replace("_"," "))

def startup_reporting(age,legacy,status,guard,presence):
    """Return a reporting-only guard reason and bounded first-start phase."""
    if (age is None or age<0 or status not in ("waiting_for_fresh_evidence","waiting_for_initial_arm")
            or guard not in ("disarmed","idle","external_controller_active","scope_suspended","")):
        return guard,None
    if legacy=="on":
        return "external_controller_active",None
    # The guard records why it stopped. OFF clears that historical reason
    # for reporting only. Missing evidence still prevents any dispatch.
    if legacy!="off":
        return ("external_controller_active","overdue") if age>=1200 else ("","controller")
    if age>=1200:
        return "","overdue"
    return "","presence" if presence else "evidence"


def assess(attrs,monitor,options):
    """Collapse related faults into one zone incident; protection beats routine faults."""
    reason=attrs.get("resilience_reason","normal")
    health=attrs.get("resilience_severity","normal")
    status=monitor.status
    if reason in ("inputs_unknown","off_attempt_unconfirmed","heat_attempt_unconfirmed","stop_attempt_unconfirmed","heat_attempt_warm_air_suggested","previous_attempt_unconfirmed","emergency_external_change","emergency_attempt_expired","emergency_command_failed","emergency_conditions_unavailable","storage_unavailable","unsupported_backup_target"):
        return "critical",reason,0
    if reason in ("external_hvac_conflict","physical_activity_conflict","physical_shutdown_timeout","transfer_lost","heat_only_cooling_conflict"):
        return "critical",reason,0
    if options.get("frost_always_enabled") and monitor.temperature_c is not None and monitor.temperature_c<options["frost_temperature_c"]:
        return "critical","frost_room_temperature_low",0
    if (options["pet_guard"] or options["temperature_notifications"]) and status in ("too_cold","too_hot"):
        value=monitor.temperature_c
        boundary=options["protected_min_c"] if status=="too_cold" else options["protected_max_c"]
        return ("critical" if options["pet_guard"] else "warning"),status,0 if value is not None and abs(value-boundary)>=2 else options["incident_breach_seconds"]
    rooms=attrs.get("shared_heat_rooms",{})
    if options["pet_guard"] and rooms:
        values=[r.get("temperature_c") for r in rooms.values() if isinstance(r,dict)]
        if any(isinstance(v,(int,float)) and v>options["protected_max_c"] for v in values):
            return "critical","shared_room_too_hot",0
        if any(isinstance(v,(int,float)) and v<options["protected_min_c"] for v in values):
            return "critical","shared_room_too_cold",options["incident_breach_seconds"]
    if any(r.get("status")!="normal" for r in rooms.values()) or attrs.get("hvac_decision_reason") in ("shared_room_inputs_unknown","shared_room_configuration_invalid"):
        return "warning","shared_room_monitor_unavailable",options["incident_sensor_seconds"]
    if attrs.get("hvac_decision_reason") in ("activation_outdoor_unknown","activation_room_unknown","activation_configuration_invalid"):
        return "warning",attrs["hvac_decision_reason"],options["incident_sensor_seconds"]
    details=attrs.get("equipment_health",{})
    inactive_backup=attrs.get("incident_inactive_backup") if health not in ("critical","emergency") else None
    if any(role!=inactive_backup and v.get("reason")=="lockout" for role,v in details.items()):
        return "critical" if health in ("critical","emergency") else "warning","equipment_lockout",0
    # Qualify notifications only. Health, interlocks and transfer decisions
    # continue to see the original evidence immediately.
    if (reason in ("protected_temperature_approaching","equipment_suspect","equipment_failed","insufficient_recovery")
            and status=="normal" and not attrs.get("using_fallback_temperature")
            and attrs.get("power_status") in ("power_ready","not_configured")
            and attrs.get("failover_phase","normal") in ("normal","suspect")
            and not attrs.get("selected_backup") and not attrs.get("incident_reserve_in_use")):
        faults={role:v.get("reason") for role,v in details.items()
                if role!=inactive_backup and v.get("state") in ("suspect","failed")}
        near=reason=="protected_temperature_approaching"
        if faults and set(faults.values())=={"unavailable"}:
            primary=any(role.startswith("primary_") for role in faults)
            backup=any(role.startswith("backup_") for role in faults)
            if backup and not primary and all(
                    details.get("primary_"+role.removeprefix("backup_"),{}).get("state")=="normal"
                    for role in faults):
                return "warning","idle_backup_unavailable",900
            if primary:
                delay=60 if backup else 180
                return ("critical",reason,delay) if near else ("warning","primary_equipment_unavailable",delay)
        if faults and set(faults.values())=={"insufficient_recovery"}:
            return ("critical" if near else "warning"),"insufficient_recovery",1800
    if health in ("critical","emergency"):
        return "critical",reason,0
    if status in ("sensor_stale","sensor_unavailable","invalid_monitor_limits") and (options["pet_guard"] or options["temperature_notifications"] or options.get("frost_always_enabled")):
        return "warning","temperature_monitor_unavailable",options["incident_sensor_seconds"]
    if attrs.get("using_fallback_temperature") and (options["pet_guard"] or options["temperature_notifications"]):
        return "warning","primary_temperature_sensor_unavailable_using_fallback",options["incident_sensor_seconds"]
    if reason=="startup_grace":
        return "normal","normal",0
    if health=="warning":
        delay=600 if reason=="reserve_not_ready" else options["incident_sensor_seconds"] if reason in ("power_unknown","primary_restart_checkpoint_changed") else 0
        return "warning",reason,delay
    if health=="information" or attrs.get("ventilation_suspected"):
        return "advisory",reason if health=="information" else "suspected_ventilation",0
    return "normal","normal",0
