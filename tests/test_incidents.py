import unittest
from custom_components.thermal_rhythm.incidents import describe_incident

class IncidentDescriptionTests(unittest.TestCase):
    def test_backup_wait_does_not_claim_boiler_failure(self):
        text=describe_incident("waiting_for_confirmation")
        self.assertIn("Backup",text)
        self.assertIn("checks",text)
        self.assertNotIn("boiler failed",text)

    def test_unknown_reason_remains_visible(self):
        self.assertEqual(describe_incident("new_reason"),"new reason")

    def test_warm_air_message_does_not_claim_confirmation(self):
        text=describe_incident("heat_attempt_warm_air_suggested")
        self.assertIn("suggests warm air",text)
        self.assertIn("unconfirmed",text)
from types import SimpleNamespace
from custom_components.thermal_rhythm.incidents import Incident,assess
from custom_components.thermal_rhythm.const import DEFAULTS

class IncidentTests(unittest.TestCase):
    def test_restart_checkpoint_mismatch_is_not_itself_a_critical_temperature_alert(self):
        opts={**DEFAULTS,"pet_guard":True}
        attrs={"resilience_reason":"primary_restart_checkpoint_changed","resilience_severity":"warning"}
        self.assertEqual(assess(attrs,SimpleNamespace(status="normal",temperature_c=22),opts),
            ("warning","primary_restart_checkpoint_changed",opts["incident_sensor_seconds"]))
        self.assertEqual(assess(attrs,SimpleNamespace(status="sensor_unavailable",temperature_c=None),opts),
            ("warning","temperature_monitor_unavailable",opts["incident_sensor_seconds"]))
        self.assertEqual(assess(attrs,SimpleNamespace(status="too_cold",temperature_c=17),opts),
            ("critical","too_cold",0))
        self.assertEqual(assess({"resilience_reason":"physical_activity_conflict","resilience_severity":"critical"},
            SimpleNamespace(status="sensor_unavailable",temperature_c=None),opts),
            ("critical","physical_activity_conflict",0))

    def test_always_frost_warns_even_without_pet_guard(self):
        opts={**DEFAULTS,"frost_always_enabled":True,"frost_temperature_c":7,"pet_guard":False}
        self.assertEqual(assess({},SimpleNamespace(status="normal",temperature_c=6),opts),("critical","frost_room_temperature_low",0))
        self.assertEqual(assess({},SimpleNamespace(status="sensor_unavailable",temperature_c=None),opts),
            ("warning","temperature_monitor_unavailable",opts["incident_sensor_seconds"]))

    def test_out_of_season_backup_lockout_does_not_hide_primary_lockout(self):
        opts={**DEFAULTS,"pet_guard":True}
        monitor=SimpleNamespace(status="normal",temperature_c=22)
        attrs={"equipment_health":{"backup_heat":{"reason":"lockout"}},"incident_inactive_backup":"backup_heat"}
        self.assertEqual(assess(attrs,monitor,opts),("normal","normal",0))
        attrs["equipment_health"]["primary_heat"]={"reason":"lockout"}
        self.assertEqual(assess(attrs,monitor,opts),("warning","equipment_lockout",0))
        attrs["equipment_health"].pop("primary_heat")
        self.assertEqual(assess(attrs,SimpleNamespace(status="too_cold",temperature_c=17),opts),("critical","too_cold",0))

    def test_backup_sensor_warns_but_does_not_hide_low_temperature(self):
        attrs={"using_fallback_temperature":True}
        opts={**DEFAULTS,"pet_guard":True}
        normal=SimpleNamespace(status="normal",temperature_c=21)
        low=SimpleNamespace(status="too_cold",temperature_c=17)
        self.assertEqual(assess(attrs,normal,opts),("warning","primary_temperature_sensor_unavailable_using_fallback",opts["incident_sensor_seconds"]))
        self.assertEqual(assess(attrs,low,opts),("critical","too_cold",0))
    def test_idle_reserve_warning_is_delayed_but_protection_is_not(self):
        opts={**DEFAULTS,"pet_guard":True}
        attrs={"resilience_severity":"warning","resilience_reason":"reserve_not_ready"}
        self.assertEqual(assess(attrs,SimpleNamespace(status="normal",temperature_c=22),opts),("warning","reserve_not_ready",600))
        self.assertEqual(assess(attrs,SimpleNamespace(status="too_cold",temperature_c=17),opts),("critical","too_cold",0))

    def test_no_stale_notification_during_clearance(self):
        incident=Incident()
        incident.update(0,"warning","primary_restart_checkpoint_changed")
        incident.record("m",0,"alert")
        incident.update(3600,"normal","normal")
        self.assertIsNone(incident.due("m",3600,"warning",False,True))
        self.assertIsNone(incident.due("new",3600,"warning",False,True))
        incident.update(3601,"critical","physical_activity_conflict")
        self.assertEqual(incident.due("m",3601,"warning",False,True),"alert")

    def test_confirm_and_deduplicate(self):
        i=Incident()
        i.update(0,"warning","sensor",300)
        self.assertEqual(i.severity,"normal")
        i.update(299,"warning","sensor",300)
        self.assertEqual(i.severity,"normal")
        i.update(300,"warning","sensor",300)
        self.assertEqual(i.due("m",300,"warning",False,True),"alert")
        i.record("m",300,"alert")
        self.assertIsNone(i.due("m",301,"warning",False,True))
        self.assertEqual(i.due("m",3900,"warning",False,True),"reminder")
        self.assertIsNone(i.due("m",3900,"warning",True,True))

    def test_escalation_overrides_ack_and_quiet(self):
        i=Incident()
        i.update(0,"warning","fault")
        i.record("m",0,"alert")
        i.acknowledge()
        self.assertIsNone(i.due("m",4000,"warning",False,True))
        i.update(4001,"critical","too_cold")
        self.assertEqual(i.due("m",4001,"warning",True,True),"alert")
        i.record("m",4001,"alert")
        self.assertEqual(i.due("m",4901,"warning",True,True),"reminder")
        i.record("m",4901,"reminder")
        self.assertEqual(i.due("m",7601,"warning",True,True),"reminder")

    def test_snooze_and_recovery(self):
        i=Incident()
        i.update(0,"warning","fault")
        i.record("m",0,"alert")
        i.snooze(3500)
        self.assertIsNone(i.due("m",3600,"warning",False,True))
        self.assertEqual(i.due("m",7101,"warning",False,True),"reminder")
        i.update(7200,"normal","normal")
        i.update(7499,"normal","normal")
        self.assertFalse(i.recovery)
        i.update(7500,"normal","normal")
        self.assertTrue(i.recovery)
        self.assertIsNone(i.due("m",7500,"warning",True,True))
        self.assertEqual(i.due("m",7500,"warning",False,True),"recovery")
        self.assertIsNone(i.due("new",7500,"warning",False,True))
        i.record("m",7500,"recovery")
        self.assertIsNone(i.due("m",7501,"warning",False,True))

    def test_restart_and_downgrade(self):
        i=Incident()
        i.update(100,"critical","lockout")
        i.record("m",100,"alert")
        restored=Incident.load(i.dump())
        self.assertIsNone(restored.due("m",101,"warning",False,True))
        restored.update(200,"warning","fault")
        self.assertEqual(restored.severity,"critical")
        restored.update(500,"warning","fault")
        self.assertEqual(restored.severity,"warning")
        restored.update(501,"critical","lockout")
        self.assertEqual(restored.due("m",501,"warning",True,True),"alert")

    def test_priority_and_non_pet_monitoring(self):
        normal=SimpleNamespace(status="normal",temperature_c=21)
        low=SimpleNamespace(status="too_cold",temperature_c=19)
        missing=SimpleNamespace(status="sensor_stale",temperature_c=None)
        self.assertEqual(assess({},normal,DEFAULTS),("normal","normal",0))
        opts={**DEFAULTS,"pet_guard":True}
        self.assertEqual(assess({},low,opts),("critical","too_cold",120))
        self.assertEqual(assess({"resilience_reason":"physical_activity_conflict"},missing,opts),("critical","physical_activity_conflict",0))
        self.assertEqual(assess({},low,{**DEFAULTS,"temperature_notifications":True}),("warning","too_cold",120))
        self.assertEqual(assess({"resilience_severity":"warning","resilience_reason":"startup_grace"},normal,DEFAULTS),("normal","normal",0))

    def test_new_critical_cause_overrides_ack_but_not_flapping(self):
        i=Incident()
        i.update(0,"critical","too_cold")
        i.record("m",0,"alert")
        i.acknowledge()
        i.update(10,"critical","physical_activity_conflict")
        self.assertEqual(i.due("m",10,"warning",True,True),"alert")
        i.record("m",10,"alert")
        i.acknowledge()
        i.update(11,"critical","too_cold")
        self.assertIsNone(i.due("m",11,"warning",True,True))
        self.assertEqual(assess({"resilience_reason":"physical_activity_conflict"},
            SimpleNamespace(status="too_cold",temperature_c=19),{**DEFAULTS,"pet_guard":True}),
            ("critical","physical_activity_conflict",0))

    def test_corrupt_delivery_revision_does_not_break_incident_engine(self):
        i=Incident()
        i.update(0,"warning","fault")
        i.record("m",0,"alert")
        data=i.dump()
        data["deliveries"]["m"]["revision"]="corrupt"
        restored=Incident.load(data)
        self.assertEqual(restored.severity,"normal")
        restored.update(1,"critical","fault")
        self.assertEqual(restored.due("m",1,"warning",False,True),"alert")

class EquipmentConfirmationTests(unittest.TestCase):
    monitor=SimpleNamespace(status="normal",temperature_c=20.3)
    opts={**DEFAULTS,"pet_guard":True,"protected_min_c":20.0}

    def event(self,role,cause="unavailable",**changes):
        details={key:{"state":"normal","reason":"available"} for key in ("primary_heat","backup_heat")}
        details[role]={"state":"suspect","reason":cause}
        return dict({"equipment_health":details,"resilience_reason":"protected_temperature_approaching",
                     "resilience_severity":"critical","power_status":"not_configured"},**changes)

    def test_short_dropouts_and_transient_recovery_never_open_or_resolve(self):
        incident=Incident()
        for start,role,cause,duration in ((0,"backup_heat","unavailable",5),
                (600,"primary_heat","unavailable",0.3),(1200,"primary_heat","unavailable",0.4),
                (1800,"primary_heat","insufficient_recovery",8),(2400,"backup_heat","unavailable",0.8)):
            incident.update(start,*assess(self.event(role,cause),self.monitor,self.opts))
            self.assertEqual(incident.severity,"normal")
            incident.update(start+duration,"normal","normal")
            self.assertIsNone(incident.due("m",start+duration,"advisory",False,True))
            self.assertFalse(incident.recovery)

    def test_persistent_conditions_and_escalation(self):
        for role,cause,delay,level in (("primary_heat","unavailable",180,"critical"),
                ("backup_heat","unavailable",900,"warning"),("primary_heat","insufficient_recovery",1800,"critical")):
            incident=Incident()
            attrs=self.event(role,cause)
            for now in (0,delay-1,delay):
                if now and cause=="unavailable":
                    attrs["equipment_health"][role]["state"]="failed"
                incident.update(now,*assess(attrs,self.monitor,self.opts))
                self.assertEqual(incident.severity,level if now==delay else "normal")
            incident.update(delay+1,*assess(self.event(role,resilience_reason="stop_attempt_unconfirmed"),self.monitor,self.opts))
            self.assertEqual(incident.reason,"stop_attempt_unconfirmed")

    def test_do_not_delay_hazards(self):
        for attrs in (self.event("backup_heat",selected_backup="heat"),
                      self.event("primary_heat",power_status="power_off"),
                      self.event("primary_heat","lockout"),self.event("primary_heat","failed_start"),
                      self.event("primary_heat",resilience_reason="emergency_external_change")):
            severity,_,delay=assess(attrs,self.monitor,self.opts)
            self.assertEqual((severity,delay),("critical",0))
        cold=SimpleNamespace(status="too_cold",temperature_c=17)
        self.assertEqual(assess(self.event("backup_heat"),cold,self.opts),("critical","too_cold",0))

    def test_simultaneous_loss_and_active_reserve(self):
        attrs=self.event("primary_heat",failover_phase="suspect")
        attrs["equipment_health"]["backup_heat"]={"state":"suspect","reason":"unavailable"}
        self.assertEqual(assess(attrs,self.monitor,self.opts),("critical","protected_temperature_approaching",60))
        attrs["incident_reserve_in_use"]=True
        self.assertEqual(assess(attrs,self.monitor,self.opts)[2],0)

    def test_trend_does_not_prequalify_disconnection(self):
        incident=Incident()
        incident.update(0,*assess(self.event("primary_heat","insufficient_recovery"),self.monitor,self.opts))
        incident.update(1200,*assess(self.event("primary_heat"),self.monitor,self.opts))
        self.assertEqual(incident.severity,"normal")

class StartupReportingTests(unittest.TestCase):
    def test_controller_evidence_and_startup_deadline(self):
        from custom_components.thermal_rhythm.incidents import startup_reporting
        def check(age,legacy="off",**kw):
            return startup_reporting(age,legacy,kw.get("status","waiting_for_fresh_evidence"),
                kw.get("reason","external_controller_active"),kw.get("presence",True))
        self.assertEqual(check(53),("","presence"))
        self.assertEqual(check(53,"unavailable"),("","controller"))
        self.assertEqual(check(53,"on"),("external_controller_active",None))
        self.assertEqual(check(1199),("","presence"))
        self.assertEqual(check(1200),("","overdue"))
        self.assertEqual(check(1200,"unknown"),("external_controller_active","overdue"))
        self.assertEqual(check(None),("external_controller_active",None))
        self.assertEqual(check(30,status="unresolved_command"),("external_controller_active",None))
        self.assertEqual(check(30,reason="external_hvac_conflict")[0],"external_hvac_conflict")
        self.assertEqual(check(30,reason="command_failed"),("command_failed",None))
        self.assertEqual(check(30,presence=False),("","evidence"))
