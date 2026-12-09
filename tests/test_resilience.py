"""Fault timing, authorization and essential temperature constraints."""
import unittest
from custom_components.thermal_rhythm.resilience import (
    Health,HealthTracker,UnservedHeatWatch,UnverifiedHeatAttempt,PowerGuard,BackupAuthorization,select_backup,select_parallel_heat_pump,essential_target,backup_devices,backup_scope_issue,outlet_heat_evidence,backup_heat_observation)

class HealthTests(unittest.TestCase):
    def test_backup_observation_distinguishes_feedback_confidence(self):
        self.assertEqual(backup_heat_observation(activity_configured=False,activity=None,outlet_evidence="warm_air_suggested"),"warm_air_suggested")
        self.assertEqual(backup_heat_observation(activity_configured=False,activity=None,outlet_evidence="inconclusive"),"unconfirmed")
        self.assertEqual(backup_heat_observation(activity_configured=True,activity=True,outlet_evidence="inconclusive"),"independent_activity")
        self.assertEqual(backup_heat_observation(activity_configured=True,activity=False,outlet_evidence="warm_air_suggested"),"conflicting_evidence")
        self.assertEqual(backup_heat_observation(activity_configured=True,activity=None,outlet_evidence="warm_air_suggested"),"activity_unknown")
    def test_ir_attempt_requires_permission_and_durable_record(self):
        state=UnverifiedHeatAttempt()
        good=dict(opted_in=True,armed=True,master_enabled=True,valid_temperature=True,
            sustained_cold=True,supported=True,exclusive_owner=True,load_verified=True,
            reported_mode="off",dwell_seconds=300)
        self.assertEqual(state.next_action(0,**good),"persist_attempt_before_off")
        for key in ("opted_in","armed","master_enabled","valid_temperature","sustained_cold","supported","exclusive_owner","load_verified"):
            self.assertEqual(state.next_action(0,**{**good,key:False}),"not_permitted")
        self.assertFalse(state.record_heat(300,300))
        self.assertTrue(state.record_stop(0))
        self.assertFalse(state.record_heat(299,300))
        self.assertTrue(state.record_heat(300,300))
        self.assertEqual(state.next_action(1,**good),"already_attempted")
        self.assertEqual(UnverifiedHeatAttempt(attempt_recorded=True).next_action(20,**good),"already_attempted")
        self.assertFalse(state.reset_after_recovery(fresh_temperature=False,sustained_recovery=True))
        self.assertFalse(state.reset_after_recovery(fresh_temperature=True,sustained_recovery=False))
        self.assertTrue(state.reset_after_recovery(fresh_temperature=True,sustained_recovery=True))
        self.assertEqual(state.next_action(400,**good),"persist_attempt_before_off")

    def test_ir_transition_waits_after_off_attempt_without_claiming_physical_feedback(self):
        state=UnverifiedHeatAttempt()
        good=dict(opted_in=True,armed=True,master_enabled=True,valid_temperature=True,
            sustained_cold=True,supported=True,exclusive_owner=True,load_verified=True,
            reported_mode="cool",dwell_seconds=300)
        self.assertEqual(state.next_action(0,**good),"persist_attempt_before_off")
        self.assertTrue(state.record_stop(0))
        self.assertEqual(state.next_action(299,**good),"waiting_after_off_attempt")
        self.assertEqual(state.next_action(300,**good),"send_heat_once")
        self.assertTrue(state.record_heat(300,300))
        self.assertEqual(state.next_action(301,**good),"already_attempted")
        self.assertEqual(state.next_action(301,**{**good,"reported_mode":"unavailable"}),"equipment_unavailable")

    def test_sustained_cold_requires_fresh_independent_observations(self):
        watch=UnservedHeatWatch()
        self.assertEqual(watch.update(0,18,100,19,600,source="primary"),"waiting")
        self.assertEqual(watch.update(600,18,100,19,600,source="primary"),"waiting")
        self.assertEqual(watch.update(601,18,101,19,600,source="primary"),"temperature_unserved")
        self.assertEqual(watch.update(602,18,102,19,600,source="backup"),"waiting")
        self.assertEqual(watch.update(603,None,None,19,600,source="backup"),"unknown")
        self.assertEqual(watch.update(604,18,103,19,600,source="primary"),"waiting")
        self.assertEqual(watch.update(605,19,104,19,600,source="primary"),"normal")
        self.assertEqual(watch.update(606,18,105,19,600,source="primary"),"waiting")
        self.assertEqual(watch.update(1206,18,99,19,600,source="primary"),"waiting")
    def test_outlet_temperature_is_only_suggestive_and_must_be_fresh(self):
        args=dict(outlet_report=100,room_report=100,now=110,max_age=30,minimum_delta=3)
        self.assertEqual(outlet_heat_evidence(24,21,**args),"warm_air_suggested")
        self.assertEqual(outlet_heat_evidence(20,21,**args),"inconclusive")
        self.assertEqual(outlet_heat_evidence(21,21,**args),"inconclusive")
        for update in ({"outlet_report":79},{"room_report":79},{"outlet_report":111},
                       {"room_report":None},{"max_age":0},{"minimum_delta":0}):
            self.assertEqual(outlet_heat_evidence(24,21,**{**args,**update}),"unavailable")
        self.assertEqual(outlet_heat_evidence(float("nan"),21,**args),"unavailable")

    def test_unavailable_grace_and_recovery(self):
        h=HealthTracker()
        self.assertEqual(h.update("heat",0,available=False).state,"suspect")
        self.assertEqual(h.update("heat",299,available=False).state,"suspect")
        self.assertEqual(h.update("heat",300,available=False).state,"failed")
        self.assertEqual(h.update("heat",301,available=True).state,"normal")
        self.assertEqual(h.update("heat",302,available=False).state,"suspect")
    def test_lockout_and_unknown_evidence(self):
        h=HealthTracker()
        self.assertEqual(h.update("heat",0,available=True,fault=True).reason,"lockout")
        self.assertEqual(h.update("heat",1,available=True,fault_required=True).reason,"fault_evidence_unknown")
        self.assertEqual(h.update("heat",2,available=True,activity_required=True).reason,"activity_evidence_unknown")
    def test_failed_start_and_idle(self):
        h=HealthTracker()
        kw=dict(available=True,activity=False,demand=True,commanded=True)
        self.assertEqual(h.update("heat",0,**kw).state,"suspect")
        self.assertEqual(h.update("heat",900,**kw).state,"failed")
        self.assertEqual(h.update("heat",901,available=True,activity=False,demand=False,commanded=True).state,"normal")
    def test_single_dip_and_stable_temperature_are_not_warnings(self):
        for role,sign in (("primary_heat",1),("primary_cool",-1)):
            with self.subTest(role=role):
                h=HealthTracker()
                kw=dict(available=True,activity=True,demand=True,commanded=True,target=22+sign*2)
                for t in range(0,7201,60):
                    value=22-sign*.3 if t==3600 else 22
                    self.assertNotEqual(h.update(role,t,indoor=value,report=t,**kw).reason,"insufficient_recovery")

    def test_sustained_worsening_is_a_warning_not_failure(self):
        for role,sign in (("primary_heat",1),("backup_heat",1),("primary_cool",-1),("backup_cool",-1)):
            with self.subTest(role=role):
                h=HealthTracker()
                kw=dict(available=True,activity=True,demand=True,commanded=True,target=22+sign*2)
                for t in range(0,5401,60):
                    result=h.update(role,t,indoor=22-sign*t/3600,report=t,**kw)
                    if t<5400:
                        self.assertNotEqual(result.reason,"insufficient_recovery")
                self.assertEqual(result.reason,"insufficient_recovery")
                self.assertEqual(result.state,"suspect")
                self.assertEqual(h.update(role,5460,indoor=22,report=5460,**{**kw,"demand":False}).state,"normal")

    def test_cached_samples_sensor_change_and_reporting_gap(self):
        h=HealthTracker()
        kw=dict(available=True,activity=None,demand=True,commanded=True,target=23)
        h.update("heat",0,indoor=21,report=0,source="primary",**kw)
        self.assertEqual(h.update("heat",7200,indoor=20,report=0,source="primary",**kw).state,"normal")
        self.assertEqual(h.update("heat",7201,indoor=20,report=7201,source="primary",**kw).state,"normal")
        self.assertEqual(h.update("heat",7202,indoor=19,report=7202,source="fallback",**kw).state,"normal")
        self.assertEqual(h.update("heat",7203,indoor=19,report=7203,source="fallback",
            **{**kw,"activity_required":True}).reason,"activity_evidence_unknown")

    def test_protected_limit_retains_existing_fast_thermal_assessment(self):
        h=HealthTracker()
        kw=dict(available=True,activity=True,demand=True,commanded=True,target=22,protection_near=True)
        h.update("heat",0,indoor=19.9,report=0,**kw)
        result=h.update("heat",1800,indoor=19.8,report=1800,**kw)
        self.assertEqual(result.reason,"insufficient_recovery")
        self.assertEqual(result.state,"suspect")

    def test_power_restore(self):
        p=PowerGuard()
        self.assertEqual(p.update(0,False,300),"power_off")
        self.assertEqual(p.update(1,None,300),"power_unknown")
        self.assertEqual(p.update(2,True,300),"startup_grace")
        self.assertEqual(p.update(302,True,300),"power_ready")
        self.assertEqual(p.update(303,False,300),"power_off")
        self.assertEqual(p.update(304,True,300),"startup_grace")

class BackupTests(unittest.TestCase):
    def test_parallel_heat_pump_requires_explicit_independent_gates(self):
        failed=Health("failed","lockout")
        args=dict(enabled=True,authorized=True,session_armed=True,eligible=True,
            electrical_capacity_verified=True,cooling_inactive=True,competing_writer=False,
            power_ready=True,plan_valid=True,demand_present=True)
        self.assertEqual(select_parallel_heat_pump(failed,**args),"backup_ready")
        for key in args:
            for value in (None, not args[key]):
                self.assertNotEqual(select_parallel_heat_pump(failed,**{**args,key:value}),"backup_ready",(key,value))
        self.assertEqual(select_parallel_heat_pump(Health("suspect","unavailable"),**args),"normal")
        self.assertEqual(select_parallel_heat_pump(Health("normal","available"),**args,temperature_unserved=True),"backup_ready")
        self.assertEqual(select_parallel_heat_pump(Health("normal","available"),**args,temperature_unserved=None),"normal")

    def test_policy_and_all_gates(self):
        health=Health("failed","lockout")
        args=dict(policy="automatic",authorized=True,eligible=True,transfer=True,primary_off=True,
            backup_off=True,power_ready=True,plan_valid=True,demand_present=True,session_armed=True)
        self.assertEqual(select_backup("heat",health,**args),"backup_ready")
        for key in ("authorized","eligible","transfer","primary_off","backup_off","power_ready","plan_valid","demand_present","session_armed"):
            self.assertNotEqual(select_backup("heat",health,**{**args,key:False}),"backup_ready",key)
        self.assertEqual(select_backup("heat",health,**{**args,"policy":"notify"}),"notify_only")
        self.assertEqual(select_backup("heat",Health("suspect","unavailable"),**args),"normal")
    def test_manual_approval_expires_and_is_role_specific(self):
        a=BackupAuthorization()
        self.assertFalse(a.allowed(0,"heat","manual"))
        a.approve(0,"heat")
        self.assertTrue(a.allowed(600,"heat","manual"))
        self.assertFalse(a.allowed(601,"heat","manual"))
        self.assertFalse(a.allowed(1,"cool","manual"))
        a.clear()
        self.assertFalse(a.allowed(1,"heat","manual"))
    def test_essential_target(self):
        self.assertEqual(essential_target("heat",22,19,19.5,27),19.5)
        self.assertEqual(essential_target("heat",18,20,19.5,27),19.5)
        self.assertEqual(essential_target("cool",24,28,19.5,27),27)
        self.assertIsNone(essential_target("heat",22,20,27,19))
    def test_backup_scope_explains_each_conflict(self):
        primary={"climate.boiler":frozenset(("heat",))}
        heat={"climate.backup":frozenset(("heat",))}
        cool={"climate.cool_backup":frozenset(("cool",))}
        self.assertIsNone(backup_scope_issue(primary,heat,None))
        self.assertEqual(backup_scope_issue(primary,{"climate.boiler":frozenset(("heat",))},None),"backup_primary_duplicate")
        self.assertEqual(backup_scope_issue(primary,cool,None),"backup_role_missing")
        self.assertEqual(backup_scope_issue(primary,heat,"climate.backup"),"backup_peer_duplicate")

    def test_shared_heat_pump_requires_explicit_parallel_role(self):
        primary={"climate.boiler":frozenset(("heat",)),"climate.ac":frozenset(("cool",))}
        backup={"climate.ac":frozenset(("heat",))}
        self.assertEqual(backup_scope_issue(primary,backup,None),"backup_primary_duplicate")
        self.assertIsNone(backup_scope_issue(primary,backup,None,parallel_heat_pump=True))
        self.assertEqual(backup_scope_issue({"climate.ac":frozenset(("cool",))},backup,None,parallel_heat_pump=True),"backup_primary_duplicate")
        self.assertEqual(backup_scope_issue({"climate.ac":frozenset(("heat","cool"))},backup,None,parallel_heat_pump=True),"backup_primary_duplicate")

    def test_backup_roles(self):
        self.assertEqual(backup_devices({"backup_heat_entity":"climate.fixed"}),{"climate.fixed":frozenset(("heat",))})
        with self.assertRaises(ValueError):
            backup_devices({"backup_heat_entity":"climate.both","backup_cool_entity":"climate.both"})
