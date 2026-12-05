"""Guarded equipment selection inside the existing climate coordinator."""
from .coordination import Changeover, configured_season_roles
from .resilience import (BackupAuthorization, UnservedHeatWatch, essential_target,
                         select_backup, select_parallel_heat_pump)
from .dependency_audit import live_dependencies
from .heating import same

class Failover:
    def __init__(self,scope):
        self.scope=scope
        self.health=scope.zone.health
        self.o=scope.o
        self.authorization=BackupAuthorization()
        self.selected=None
        self.phase="normal"
        self.waiting_fault=False
        self.recovery_latched=False
        self.backup_started=None
        self.recovery_since=None
        self.cold_watch=UnservedHeatWatch()

    @property
    def parallel(self):
        entity=self.o.get("backup_heat_entity")
        return (self.o.get("parallel_heat_pump") is True
                and self.o.get("parallel_load_verified") is True
                and self.o.get("backup_cool_entity") is None
                and self.health.primary.get(entity)==frozenset(("cool",))
                and self.health.backups.get(entity)==frozenset(("heat",))
                and any("heat" in roles for device,roles in self.health.primary.items() if device!=entity))

    def competing_writer(self):
        """Block indexed active automations and scripts; index is not exhaustive."""
        entity=self.o.get("backup_heat_entity")
        report=live_dependencies(self.scope.hass,{entity})
        if report.get("unavailable_indexes"):
            return True
        for ref in report["references"]:
            consumer=ref["consumer"]
            state=self.scope.hass.states.get(consumer)
            if not consumer.startswith("automation.") or state is None or state.state!="off":
                return True
        return False

    @property
    def configured(self):
        return bool(self.health.backups) and not self.fixed_heater_parallel

    @property
    def fixed_heater_parallel(self):
        """The fixed heater is handled by the dedicated emergency adapter."""
        entity=self.o.get("backup_heat_entity")
        return (self.o.get("control_mode")=="standalone"
                and self.o.get("emergency_fixed_heater") is True
                and self.o.get("parallel_load_verified") is True
                and self.o.get("backup_heat_approved") is True
                and self.o.get("failover_policy")=="automatic"
                and self.o.get("backup_cool_entity") is None
                and entity in self.health.backups
                and entity not in self.health.primary)

    def transfer(self,now):
        return self.health.value("backup_transfer_entity",now)

    def configuration_safe(self):
        roles=set().union(*self.health.primary.values())
        backup_roles=set().union(*self.health.backups.values()) if self.health.backups else set()
        keys=["mains_power_entity"] + ([] if self.parallel else ["backup_transfer_entity"])
        keys += [r+"_activity_entity" for r in roles]
        keys += ["backup_"+r+"_activity_entity" for r in backup_roles]
        values=[self.o.get(k) for k in keys]
        optional=[self.o.get(k) for k in ("heat_fault_entity","cool_fault_entity","backup_heat_fault_entity","backup_cool_fault_entity","primary_recovery_entity") if self.o.get(k)]
        topology_ok=(self.parallel or not set(self.health.primary)&set(self.health.backups))
        return (topology_ok and backup_roles<=roles
                and all(values) and len(values+optional)==len(set(values+optional))
                and ("heat" not in roles or self.o["space_heating_off_safe"])
                and (self.parallel or self.o["transfer_interlock_verified"]))

    def waiting_changes_safe(self,now):
        """Don't silently adopt a changed live setpoint during a fault.
        Loss of communication is allowed only as a frozen state. A physically
        isolated device may report off or its previous desired mode.
        """
        for entity,state in self.scope.states().items():
            old=self.scope.machine.baseline.get(entity)
            if old is None:
                return False
            if state.mode in ("unknown","unavailable"):
                continue
            if state.mode=="off" and self.transfer(now) is True:
                continue
            if state.mode!=old.mode or (state.mode!="off" and not same(state.target,old.target)):
                return False
        return True

    def primary_ready(self,now):
        if self.parallel:
            return self.configuration_safe() and not self.competing_writer()
        return (not self.configured or
                self.configuration_safe() and self.transfer(now) is False
                and self.health.backups_off(now))

    def eligible_backup(self,role,now):
        entity=self.o.get("backup_"+role+"_entity")
        if not entity or not self.o["backup_"+role+"_approved"] or not self.configuration_safe():
            return False
        if not self.o.get("mains_power_entity") or not self.health.power_ready:
            return False
        result=self.health.status.get("backup_"+role)
        if result is None or result.state!="normal":
            return False
        return self.scope.capable({entity:frozenset((role,))})

    def requested(self,role,plan,monitor):
        if not plan.permits_write or monitor.temperature_c is None:
            return None
        season,heat,cool=self.scope._season()
        protective_role={"frost_protection":"heat","pet_protection_low":"heat",
                         "pet_protection_high":"cool"}.get(plan.reason)
        lo=self.o["protected_min_c"] if self.o["pet_guard"] else 5
        hi=self.o["protected_max_c"] if self.o["pet_guard"] else 40
        if protective_role is not None:
            if role!=protective_role:
                return None
        else:
            primary_roles=set().union(*self.health.primary.values())
            heat,cool=configured_season_roles(season,monitor.temperature_c,lo,hi,
                heat_enabled=heat and "heat" in primary_roles,
                cool_enabled=cool and "cool" in primary_roles,pet_guard=self.o["pet_guard"])
            if season=="unknown" or not (heat if role=="heat" else cool):
                return None
        requested=plan.target_c if role=="heat" else self.scope._cool_target(plan)
        target=essential_target(role,requested,self.o["backup_"+role+"_target_c"],lo,hi)
        if target is None:
            return None
        indoor=monitor.temperature_c
        # Ventilation suspends ordinary demand, but not a breached protection limit.
        if plan.reason in ("window_open","suspected_ventilation"):
            if not self.o["pet_guard"] or not (indoor<lo if role=="heat" else indoor>hi):
                return None
        threshold=0.0 if self.o["pet_guard"] and (indoor<lo if role=="heat" else indoor>hi) else self.o["demand_tolerance_c"]
        return target if (indoor<target-threshold if role=="heat" else indoor>target+threshold) else None

    def choose(self,plan,monitor,now,session_armed):
        if self.parallel:
            cold=self.cold_watch.update(now,monitor.temperature_c,self.scope.zone.monitor_report,
                self.o["backup_heat_target_c"],self.o["failed_start_minutes"]*60,
                source=self.scope.zone.monitor_source)
            role="heat"
            health=self.health.status.get("primary_heat")
            if health is None:
                self.phase="backup_ineligible"
                return None
            self.phase=select_parallel_heat_pump(health,
                enabled=self.o["failover_policy"]!="notify",
                authorized=self.authorization.allowed(now,role,self.o["failover_policy"]),
                session_armed=session_armed,eligible=self.eligible_backup(role,now) and not self.scope.ownership_conflict(),
                electrical_capacity_verified=self.o["parallel_load_verified"],
                cooling_inactive=self.health.value("cool_activity_entity",now) is False
                    and self.scope.backups_reported_off(),
                competing_writer=self.competing_writer(),power_ready=self.health.power_ready,
                plan_valid=plan.permits_write,demand_present=self.requested(role,plan,monitor) is not None,
                temperature_unserved=cold=="temperature_unserved")
            return role if self.phase=="backup_ready" else None
        failed=[r for r in ("heat","cool") if self.health.failed(r)]
        candidates=[r for r in failed if self.requested(r,plan,monitor) is not None]
        if len(candidates)>1:
            self.phase="backup_ineligible"
            return None
        if not failed:
            self.phase="normal"
            return None
        if not candidates:
            self.phase="failed_no_demand"
            return None
        role=candidates[0]
        self.phase=select_backup(role,self.health.status["primary_"+role],
            policy=self.o["failover_policy"],
            authorized=self.authorization.allowed(now,role,self.o["failover_policy"]),
            eligible=self.eligible_backup(role,now) and not self.scope.ownership_conflict(),
            transfer=self.transfer(now),primary_off=self.health.primary_off(now),
            backup_off=self.health.backups_off(now) and self.scope.backups_reported_off(),
            power_ready=self.health.power_ready,plan_valid=plan.permits_write,
            demand_present=True,session_armed=session_armed)
        return role if self.phase=="backup_ready" else None

    def activate(self,role,now):
        """Switch selection, not equipment. Existing changeover still enforces dwell."""
        if not self.scope.zone.dispatch_permitted or self.scope.ownership_conflict() or self.scope.machine.pending or self.scope.profile_pending:
            return False
        self.selected=role
        self.backup_started=now
        self.recovery_latched=False
        self.recovery_since=None
        self.scope.reset_profile()
        self.scope.machine.stop("transfer")
        if not self.scope.machine.arm(self.scope.states(),self.scope.roles,now):
            self.selected=None
            self.phase="backup_ineligible"
            return False
        self.authorization.clear()
        self.phase="backup_active"
        return True

    def backup_safe(self,now):
        role=self.selected
        status=self.health.status.get("backup_"+role) if role else None
        if self.parallel and role=="heat":
            return (self.configuration_safe() and self.o["backup_heat_approved"]
                    and self.health.value("cool_activity_entity",now) is False
                    and self.health.power_ready and status is not None and status.state=="normal"
                    and not self.scope.ownership_conflict() and not self.competing_writer())
        return (role is not None and self.configuration_safe() and self.o["backup_"+role+"_approved"]
                and self.transfer(now) is True and self.health.primary_off(now)
                and self.health.power_ready and status is not None and status.state!="failed"
                and status.reason not in ("fault_evidence_unknown","activity_evidence_unknown","unavailable")
                and self.scope.backup_other_inactive(role,now)
                and not self.scope.ownership_conflict())

    def recovery(self,now):
        if self.recovery_latched:
            return True
        signal=self.health.signal("primary_recovery_entity",now)
        # Recovery is independent verified function evidence, not availability.
        # All primary devices must also report a safe standby state before failback.
        good=(signal is not None and signal[0] and self.backup_started is not None
              and signal[1]>=self.backup_started and self.scope.primary_reported_off()
              and self.health.primary_off(now)
              and all(self.health.status[k].state=="normal" for k in self.health.status if k.startswith("primary_")))
        if not good:
            self.recovery_since=None
            return False
        if self.recovery_since is None:
            self.recovery_since=now
        if now-self.recovery_since>=self.o["recovery_observation_minutes"]*60:
            self.recovery_latched=True
        return self.recovery_latched

    def approve(self,role,now):
        return (self.scope.zone.dispatch_permitted and self.o["control_mode"]=="standalone" and self.o["failover_policy"]=="manual"
                and self.health.failed(role) and self.o.get("backup_"+role+"_entity")
                and self.authorization.approve(now,role))
