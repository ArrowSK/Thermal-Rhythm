"""HA read-only equipment health adapter; no service dispatch."""
from time import monotonic
from homeassistant.util import dt as dt_util

from .coordination import scope_devices
from .resilience import HealthTracker, PowerGuard, backup_devices

class EquipmentHealth:
    def __init__(self,zone):
        self.zone=zone
        self.hass=zone.hass
        self.o=zone.options
        self.primary=scope_devices(self.o)
        self.backups=backup_devices(self.o)
        self.tracker=HealthTracker()
        self.power=PowerGuard()
        self.status={}
        self.evidence={}
        self.power_status="not_configured"
        self.last_notification=None
        self.started_at=None
        self.recovery_since=None

    def signal(self,key,now):
        entity=self.o.get(key)
        state=self.hass.states.get(entity) if entity else None
        if state is None or state.state not in ("on","off"):
            return None
        reported=getattr(state,"last_reported",None) or getattr(state,"last_updated",None)
        if reported is None:
            return None
        age=(dt_util.utcnow()-reported).total_seconds()
        if not 0<=age<=self.o["activity_max_age_minutes"]*60:
            return None
        return (state.state=="on",now-age)

    def value(self,key,now):
        signal=self.signal(key,now)
        return signal[0] if signal is not None else None

    def all_inactive(self,roles,prefix,now):
        return all(self.value(prefix+role+"_activity_entity",now) is False for role in set().union(*roles.values())) if roles else True

    def update(self,plan,monitor,cooling_target=None,now=None,*,shared_demand=None):
        now=monotonic() if now is None else now
        # Do not mutate the evidence dict already published in HA attributes.
        self.evidence={}
        if self.started_at is None:
            self.started_at=now
        self.power_status=self.power.update(now,self.value("mains_power_entity",now),
            self.o["restoration_grace_minutes"]*60,configured=bool(self.o.get("mains_power_entity")))
        suppressed=self.power_status in ("power_off","power_unknown","startup_grace")
        indoor=monitor.temperature_c
        report=self.zone.monitor_report
        for group,roles,prefix in (("primary",self.primary,""),("backup",self.backups,"backup_")):
            for role in set().union(*roles.values()) if roles else ():
                ids=[k for k,rs in roles.items() if role in rs]
                states=[self.hass.states.get(k) for k in ids]
                available=all(s is not None and s.state not in ("unavailable","unknown") for s in states)
                commanded=any(s is not None and s.state==role for s in states)
                target=plan.target_c if role=="heat" else cooling_target
                if group=="backup":
                    target=self.o["backup_"+role+"_target_c"]
                # Only assess delivery with real demand and a valid control policy.
                demand=bool(plan.permits_write and indoor is not None and target is not None and
                    (indoor<target-0.3 if role=="heat" else indoor>target+0.3))
                # A warm boiler-reference room does not negate colder-room demand.
                # Do not use the single reference room to infer a shared-zone recovery trend.
                shared=shared_demand is not None and group=="primary" and role=="heat"
                if shared:
                    demand=shared_demand
                key=prefix+role+"_activity_entity"
                activity=self.value(key,now)
                faultkey=prefix+role+"_fault_entity"
                fault=self.value(faultkey,now)
                result=self.tracker.update(group+"_"+role,now,available=available,fault=fault,
                    fault_required=bool(self.o.get(faultkey)),activity=activity,
                    activity_required=bool(self.o.get(key)),demand=demand,commanded=commanded,
                    indoor=None if shared else indoor,report=None if shared else report,grace=self.o["fault_grace_minutes"]*60,
                    start_timeout=self.o["failed_start_minutes"]*60,
                    trend_timeout=self.o["recovery_observation_minutes"]*60,suppress=suppressed,
                    source=self.zone.monitor_source,target=target,
                    protection_near=bool(self.o["pet_guard"] and indoor is not None and
                        (indoor<=self.o["protected_min_c"]+0.5 or indoor>=self.o["protected_max_c"]-0.5)))
                self.status[group+"_"+role]=result
                self.evidence[group+"_"+role]={
                    "reported_equipment":{entity:{"mode":state.state if state else "unknown",
                        "action":state.attributes.get("hvac_action") if state else None,
                        "assumed":bool(state and state.attributes.get("assumed_state"))}
                        for entity,state in zip(ids,states)},
                    "independent_activity":("not_configured" if not self.o.get(key) else
                        "unknown" if activity is None else "active" if activity else "inactive"),
                    "thermal_effect":"insufficient_recovery" if result.reason=="insufficient_recovery" else "slow_recovery" if result.reason=="slow_recovery" else "not_established"}
        return self.status

    def failed(self,role):
        result=self.status.get("primary_"+role)
        return result is not None and result.state=="failed"

    @property
    def power_ready(self):
        return self.power_status in ("power_ready","not_configured")

    def primary_off(self,now):
        return self.all_inactive(self.primary,"",now)

    def backups_off(self,now):
        return self.all_inactive(self.backups,"backup_",now)

    def details(self):
        return {key:{"state":value.state,"reason":value.reason} for key,value in self.status.items()}

    def severity(self,monitor,phase,armed,guard_status="",*,season="unknown",backup_selected=False):
        bad=[k for k,v in self.status.items() if v.state=="failed"]
        suspect=[k for k,v in self.status.items() if v.state=="suspect" and v.reason!="startup_grace"]
        # A distinct physical conflict must not be hidden by a temperature alert.
        if guard_status in ("external_hvac_conflict","physical_activity_conflict","physical_shutdown_timeout"):
            return "critical",guard_status
        if phase=="transfer_lost":
            return "critical","transfer_lost"
        if self.o["pet_guard"] and monitor.status in ("too_cold","too_hot"):
            if not armed or phase in ("backup_failed","transfer_lost","backup_ineligible","manual_intervention","notify_only"):
                return "emergency","protected_temperature_unserved"
            return "critical","protected_temperature_breached"
        if self.o["pet_guard"] and monitor.temperature_c is not None and (monitor.temperature_c<=self.o["protected_min_c"]+0.5 or monitor.temperature_c>=self.o["protected_max_c"]-0.5) and (bad or suspect or not self.power_ready):
            return "critical","protected_temperature_approaching"
        # Keep all health details visible, but do not page about an unused
        # opposite-season backup. Unknown and transition seasons stay conservative.
        inactive_backup = "backup_heat" if season=="summer" else None
        if inactive_backup and not backup_selected:
            bad=[key for key in bad if key!=inactive_backup]
            suspect=[key for key in suspect if key!=inactive_backup]
            backup_roles=set().union(*self.backups.values()) if self.backups else set()
            inactive_role=inactive_backup.removeprefix("backup_")
            if (not armed and phase=="waiting_for_confirmation" and guard_status=="transfer_not_primary_safe"
                    and backup_roles=={inactive_role} and not bad and not suspect and self.power_ready):
                phase="normal"
        if phase in ("waiting_for_confirmation","waiting_for_cooling_confirmation","backup_ineligible","backup_failed","transfer_lost","manual_intervention","recovery_ready","approval_required","notify_only","failed_no_demand"):
            return "warning",phase
        if not self.power_ready:
            return "warning",self.power_status
        if bad:
            return "warning","equipment_failed"
        if guard_status in ("command_failed","ack_timeout","physical_shutdown_timeout","equipment_state_unknown_or_conflicting","external_hvac_conflict","physical_activity_conflict","fault_during_pending_command","external_change_during_fault","backup_safety_evidence_lost","health_evidence_unknown","power_interrupted_command","manual_band_conflict","manual_protection_conflict","external_change","new_external_dependency","external_controller_active","evaluation_failed","equipment_ownership_conflict","configuration_changed","reserve_state_unknown","restart_storage_unavailable"):
            return "warning",guard_status
        if any(self.status[key].reason=="insufficient_recovery" for key in suspect):
            return "warning","insufficient_recovery"
        if any(self.status[key].reason!="slow_recovery" for key in suspect):
            return "information","equipment_suspect"
        if phase=="backup_active":
            return "warning","backup_active"
        return "normal","normal"
