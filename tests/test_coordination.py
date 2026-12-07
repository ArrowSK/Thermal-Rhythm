"""Shared mode arbiter and strict changeover invariants."""
import unittest
from custom_components.thermal_rhythm.coordination import Changeover, Equipment, demand, scope_devices, seasonal_roles, configured_season_roles, narrow_transition_roles

ROLES={"climate.heat":frozenset(("heat",)),"climate.cool":frozenset(("cool",))}
H,C="climate.heat","climate.cool"
def state(h="off",c="off",ht=22,ct=25):
    return {H:Equipment(h,ht),C:Equipment(c,ct)}
def proof(now,h=False,c=False):
    return {"heat":(h,now),"cool":(c,now)}
TARGETS={H:22,C:25}

class DemandTests(unittest.TestCase):
    def test_narrow_transition_always_selects_one_role_and_protects_limits(self):
        args=dict(lower=19.5,upper=27,protection=True)
        self.assertEqual(narrow_transition_roles(18,23,24,"cool",**args),(True,False))
        self.assertEqual(narrow_transition_roles(28,23,24,"heat",**args),(False,True))
        self.assertEqual(narrow_transition_roles(22,23,24,"cool",**args),(True,False))
        self.assertEqual(narrow_transition_roles(25,23,24,"heat",**args),(False,True))
        self.assertEqual(narrow_transition_roles(23.5,23,24,"cool",**args),(False,True))
        self.assertEqual(narrow_transition_roles(23.5,23,24,"heat",**args),(True,False))
        self.assertEqual(narrow_transition_roles(23,24,24,"heat",**args),(True,False))
    def test_overlapping_transition_never_enables_both_roles(self):
        args=dict(lower=19.5,upper=27,protection=True)
        self.assertEqual(narrow_transition_roles(18,23,20,"idle",**args),(True,False))
        self.assertEqual(narrow_transition_roles(28,23,20,"idle",**args),(False,True))
        self.assertEqual(narrow_transition_roles(21,23,20,"idle",**args),(False,False))
        self.assertEqual(narrow_transition_roles(21,23,20,"heat",**args),(True,False))
        self.assertEqual(narrow_transition_roles(21,23,20,"cool",**args),(False,True))
    def test_winter_cooling_only_for_protection_breach(self):
        kw=dict(heat_enabled=True,cool_enabled=True,protection=True)
        self.assertEqual(seasonal_roles("winter",24,19.5,27,**kw),(True,False))
        self.assertEqual(seasonal_roles("winter",27,19.5,27,**kw),(True,False))
        self.assertEqual(seasonal_roles("winter",27.1,19.5,27,**kw),(False,True))
        self.assertEqual(seasonal_roles("winter",None,19.5,27,**kw),(True,False))
        self.assertEqual(seasonal_roles("winter",28,19.5,27,**{**kw,"protection":False}),(True,False))
        self.assertEqual(seasonal_roles("summer",28,19.5,27,**kw),(False,True))
        self.assertEqual(seasonal_roles("summer",19.4,19.5,27,**kw),(True,False))
        self.assertEqual(seasonal_roles("summer",19.5,19.5,27,**kw),(False,True))
        self.assertEqual(seasonal_roles("transition",28,19.5,27,**kw),(True,True))
        self.assertEqual(seasonal_roles("summer",22,19.5,27,**{**kw,"cool_enabled":False}),(True,False))
        self.assertEqual(seasonal_roles("winter",24,19.5,27,**{**kw,"heat_enabled":False}),(False,True))
    def test_configured_protection_respects_automatic_season(self):
        for season,temp,expected in (("winter",28,(True,False)),
                                     ("summer",18,(False,True)),
                                     ("transition",28,(True,True))):
            self.assertEqual(configured_season_roles(season,temp,19.5,27,
                heat_enabled=True,cool_enabled=True,pet_guard=True),expected)
        self.assertEqual(configured_season_roles("summer",18,19.5,27,
            heat_enabled=True,cool_enabled=False,pet_guard=True),(False,False))
        self.assertEqual(configured_season_roles("summer",22,19.5,27,
            heat_enabled=True,cool_enabled=False,pet_guard=True),(True,False))
    def test_season_bias_and_hysteresis(self):
        self.assertEqual(demand(21.5,22,25,"summer").mode,"idle")
        self.assertEqual(demand(21.5,22,25,"winter").mode,"heat")
        self.assertEqual(demand(21.9,22,25,"winter","heat").mode,"heat")
        self.assertEqual(demand(22,22,25,"winter","heat").mode,"idle")
        self.assertEqual(demand(25.1,22,25,"summer","cool").mode,"cool")
        self.assertEqual(demand(27,22,25,"winter").mode,"cool")
    def test_protection_and_ventilation(self):
        self.assertEqual(demand(18,22,25,"summer",lower=19.5,upper=27,ventilating=True).mode,"heat")
        self.assertEqual(demand(28,22,25,"winter",lower=19.5,upper=27,ventilating=True).mode,"cool")
        self.assertEqual(demand(24,22,25,"summer",ventilating=True).mode,"idle")
        self.assertEqual(demand(18,22,25,"summer",lower=19.5,upper=27,heat_enabled=False).reason,"protection_unserved_low")
    def test_band_and_single_mode(self):
        self.assertEqual(demand(20,22,23,"winter").reason,"invalid_comfort_band")
        self.assertEqual(demand(27,None,25,"summer",heat_enabled=False).mode,"cool")
        self.assertEqual(demand(27,22,25,"unknown").mode,"idle")
    def test_roles(self):
        self.assertEqual(scope_devices({"climate_entity":H,"equipment_mode":"combined","additional_cooling_entities":[C]}),ROLES)
        with self.assertRaises(ValueError):
            scope_devices({"climate_entity":H,"equipment_mode":"combined","additional_cooling_entities":[H]})

class ChangeoverTests(unittest.TestCase):
    def test_observe_never_commands(self):
        m=Changeover()
        self.assertIsNone(m.step(state(),ROLES,proof(0),"cool",TARGETS,0))
    def test_initial_off_dwell(self):
        m=Changeover(); self.assertTrue(m.arm(state(),ROLES,0))
        self.assertIsNone(m.step(state(),ROLES,proof(0),"cool",TARGETS,0))
        self.assertIsNone(m.step(state(),ROLES,proof(299),"cool",TARGETS,299))
        cmd=m.step(state(),ROLES,proof(300),"cool",TARGETS,300)
        self.assertEqual((cmd.entity,cmd.mode,cmd.target),(C,"cool",25))
        self.assertIsNone(m.step(state(),ROLES,proof(330),"cool",TARGETS,330))
    def test_break_before_make(self):
        m=Changeover(); m.arm(state(h="heat"),ROLES,0)
        cmd=m.step(state(h="heat"),ROLES,proof(0,h=True),"cool",TARGETS,0)
        self.assertEqual((cmd.entity,cmd.mode),(H,"off"))
        self.assertIsNone(m.step(state(),ROLES,proof(30,h=True),"cool",TARGETS,30))
        self.assertEqual(m.status,"waiting_physical_shutdown")
        self.assertIsNone(m.step(state(),ROLES,proof(-1),"cool",TARGETS,60))
        self.assertIsNone(m.step(state(),ROLES,proof(90),"cool",TARGETS,90))
        self.assertIsNone(m.step(state(),ROLES,proof(389),"cool",TARGETS,389))
        cmd=m.step(state(),ROLES,proof(390),"cool",TARGETS,390)
        self.assertEqual((cmd.entity,cmd.mode),(C,"cool"))
    def test_unknown_proof_and_conflict(self):
        m=Changeover(); m.arm(state(),ROLES,0)
        self.assertIsNone(m.step(state(),ROLES,{"heat":(False,0)},"cool",TARGETS,0))
        self.assertFalse(m.armed)
        self.assertFalse(m.arm(state(h="heat",c="cool"),ROLES,0))
    def test_unacknowledged_stop_no_retry(self):
        m=Changeover(); m.arm(state(h="heat"),ROLES,0)
        self.assertEqual(m.step(state(h="heat"),ROLES,proof(0,h=True),"cool",TARGETS,0).mode,"off")
        self.assertIsNone(m.step(state(h="heat"),ROLES,proof(90,h=True),"cool",TARGETS,90))
        self.assertEqual(m.status,"ack_timeout")
    def test_external_change(self):
        m=Changeover(); m.arm(state(h="heat"),ROLES,0)
        self.assertIsNone(m.step(state(h="heat",ht=23),ROLES,proof(1,h=True),"cool",TARGETS,1))
        self.assertFalse(m.armed)
    def test_cooling_minimum_run(self):
        m=Changeover(); m.arm(state(c="cool"),ROLES,0)
        self.assertIsNone(m.step(state(c="cool"),ROLES,proof(10,c=True),"idle",TARGETS,10))
        self.assertEqual(m.status,"minimum_run")
        self.assertEqual(m.step(state(c="cool"),ROLES,proof(180,c=True),"idle",TARGETS,180).mode,"off")
    def test_reversible(self):
        roles={H:frozenset(("heat","cool"))}
        m=Changeover(); m.arm({H:Equipment("heat",22)},roles,0)
        self.assertEqual(m.step({H:Equipment("heat",22)},roles,proof(0,h=True),"cool",{H:25},0).mode,"off")
        self.assertIsNone(m.step({H:Equipment("off",22)},roles,proof(30),"cool",{H:25},30))
        cmd=m.step({H:Equipment("off",22)},roles,proof(330),"cool",{H:25},330)
        self.assertEqual((cmd.entity,cmd.mode),(H,"cool"))
    def test_multi_device_no_overlap(self):
        roles={**ROLES,"climate.cool2":frozenset(("cool",))}
        states={**state(),"climate.cool2":Equipment("off",25)}
        targets={**TARGETS,"climate.cool2":25}
        m=Changeover(); m.arm(states,roles,0)
        m.step(states,roles,proof(0),"cool",targets,0)
        cmd=m.step(states,roles,proof(300),"cool",targets,300)
        self.assertEqual(cmd.entity,C)
        states[C]=Equipment("cool",25)
        self.assertIsNone(m.step(states,roles,proof(330,c=True),"cool",targets,330))
        cmd=m.step(states,roles,proof(360,c=True),"cool",targets,360)
        self.assertEqual(cmd.entity,"climate.cool2")

    def test_change_of_demand_during_shutdown(self):
        roles={**ROLES,"climate.heat2":frozenset(("heat",))}
        states={**state(h="heat"),"climate.heat2":Equipment("heat",22)}
        targets={**TARGETS,"climate.heat2":22}
        m=Changeover(); m.arm(states,roles,0)
        self.assertEqual(m.step(states,roles,proof(0,h=True),"cool",targets,0).entity,H)
        states[H]=Equipment("off",22)
        cmd=m.step(states,roles,proof(30,h=True),"heat",targets,30)
        self.assertEqual((cmd.entity,cmd.mode),("climate.heat2","off"))
        states["climate.heat2"]=Equipment("off",22)
        self.assertIsNone(m.step(states,roles,proof(60),"heat",targets,60))
        self.assertIsNone(m.step(states,roles,proof(359),"heat",targets,359))
        self.assertEqual(m.step(states,roles,proof(360),"heat",targets,360).mode,"heat")
    def test_physical_shutdown_timeout(self):
        m=Changeover(); m.arm(state(h="heat"),ROLES,0)
        m.step(state(h="heat"),ROLES,proof(0,h=True),"cool",TARGETS,0)
        self.assertIsNone(m.step(state(),ROLES,proof(30,h=True),"cool",TARGETS,30))
        self.assertIsNone(m.step(state(),ROLES,proof(900,h=True),"cool",TARGETS,900))
        self.assertEqual(m.status,"physical_shutdown_timeout")
        self.assertFalse(m.armed)
    def test_reported_action_lingers_after_mode_off(self):
        m=Changeover(); m.arm(state(h="heat"),ROLES,0)
        m.step(state(h="heat"),ROLES,proof(0,h=True),"cool",TARGETS,0)
        states=state()
        states[H]=Equipment("off",22,"heating")
        self.assertIsNone(m.step(states,ROLES,proof(30),"cool",TARGETS,30))
        self.assertEqual(m.status,"waiting_physical_shutdown")
        self.assertIsNone(m.step(state(),ROLES,proof(60),"cool",TARGETS,60))
        self.assertEqual(m.step(state(),ROLES,proof(360),"cool",TARGETS,360).mode,"cool")


class SeparateModeStartTests(unittest.TestCase):
    def begin(self):
        machine=Changeover()
        states=state()
        states[H]=Equipment("off",None,"off")
        self.assertTrue(machine.arm(states,ROLES,0))
        self.assertIsNone(machine.step(states,ROLES,proof(0),"heat",TARGETS,0,separate_start=(H,)))
        cmd=machine.step(states,ROLES,proof(300),"heat",TARGETS,300,separate_start=(H,))
        self.assertEqual((cmd.entity,cmd.mode,cmd.target,cmd.mode_only),(H,"heat",None,True))
        return machine,states

    def test_mode_ack_then_recomputed_target_with_existing_rate_limit(self):
        m,states=self.begin()
        self.assertIsNone(m.step(states,ROLES,proof(320),"heat",TARGETS,320))
        states[H]=Equipment("heat",6,"idle")
        self.assertIsNone(m.step(states,ROLES,proof(330),"heat",TARGETS,330))
        self.assertTrue(m.pending.mode_only)
        self.assertEqual(m.status,"rate_limited")
        self.assertIsNone(m.step(states,ROLES,proof(359),"heat",TARGETS,359))
        cmd=m.step(states,ROLES,proof(360),"heat",{**TARGETS,H:23},360)
        self.assertEqual((cmd.entity,cmd.mode,cmd.target,cmd.mode_only),(H,"heat",23,False))
        states[H]=Equipment("heat",23,"heating")
        self.assertIsNone(m.step(states,ROLES,proof(380,h=True),"heat",{**TARGETS,H:23},380))
        self.assertIsNone(m.pending)
        self.assertTrue(m.armed)

    def test_missing_mode_ack_disarms_without_target_or_retry(self):
        m,states=self.begin()
        self.assertIsNone(m.step(states,ROLES,proof(390),"heat",TARGETS,390))
        self.assertFalse(m.armed)
        self.assertEqual(m.status,"ack_timeout")
        self.assertIsNone(m.step(states,ROLES,proof(500),"heat",TARGETS,500))

    def test_missing_target_ack_disarms_without_retry(self):
        m,states=self.begin()
        states[H]=Equipment("heat",6,"idle")
        self.assertEqual(m.step(states,ROLES,proof(360),"heat",TARGETS,360).target,22)
        self.assertIsNone(m.step(states,ROLES,proof(450),"heat",TARGETS,450))
        self.assertEqual(m.status,"ack_timeout")
        self.assertFalse(m.armed)

    def test_demand_cancelled_after_mode_ack(self):
        m,states=self.begin()
        states[H]=Equipment("heat",6,"idle")
        self.assertIsNone(m.step(states,ROLES,proof(320),"idle",TARGETS,320))
        cmd=m.step(states,ROLES,proof(330),"idle",TARGETS,330)
        self.assertEqual((cmd.entity,cmd.mode,cmd.target),(H,"off",None))

    def test_intermediate_external_change_and_lost_proof_block_target(self):
        for external in (True,False):
            with self.subTest(external=external):
                m,states=self.begin()
                states[H]=Equipment("heat",6,"idle")
                self.assertIsNone(m.step(states,ROLES,proof(330),"heat",TARGETS,330))
                if external:
                    states[H]=Equipment("heat",24,"idle")
                evidence=proof(360) if external else {"heat":(False,360)}
                self.assertIsNone(m.step(states,ROLES,evidence,"heat",TARGETS,360))
                self.assertFalse(m.armed)
                self.assertEqual(m.status,"external_change" if external else "activity_confirmation_unavailable")

    def test_opposite_activity_blocks_second_stage(self):
        m,states=self.begin()
        states[H]=Equipment("heat",6,"idle")
        self.assertIsNone(m.step(states,ROLES,proof(360,c=True),"heat",TARGETS,360))
        self.assertFalse(m.armed)
        self.assertEqual(m.status,"physical_activity_conflict")

    def test_mode_ack_already_has_target_no_redundant_write(self):
        m,states=self.begin()
        states[H]=Equipment("heat",22,"idle")
        self.assertIsNone(m.step(states,ROLES,proof(360),"heat",TARGETS,360))
        self.assertIsNone(m.pending)
        self.assertTrue(m.armed)


class NativeStandbyTests(unittest.TestCase):
    def test_role_selection_season_and_transition(self):
        from custom_components.thermal_rhythm.coordination import standby_role
        from custom_components.thermal_rhythm.environment import HVACAdvice
        options={"heat_standby_policy":"scheduled","cool_standby_policy":"protected"}
        for season,active,expected in (("winter",set(),"heat"),("summer",set(),"cool"),
                ("transition",{"heat"},"heat"),("transition",{"cool"},"cool"),
                ("transition",set(),None),("transition",{"heat","cool"},None),("unknown",set(),None)):
            with self.subTest(season=season,active=active):
                self.assertEqual(standby_role(HVACAdvice("idle","comfort_band"),season,active,
                    heat_enabled=True,cool_enabled=True,options=options),expected)
        self.assertIsNone(standby_role(HVACAdvice("idle","comfort_band"),"winter",set(),
            heat_enabled=False,cool_enabled=True,options=options))
        self.assertIsNone(standby_role(HVACAdvice("idle","comfort_band"),"summer",set(),
            heat_enabled=True,cool_enabled=True,options={}))

    def test_standby_never_replaces_shutdown_or_protection(self):
        from custom_components.thermal_rhythm.coordination import standby_role
        from custom_components.thermal_rhythm.environment import HVACAdvice
        for reason in ("ventilation","away_shutdown","protection_unserved_high","protection_unserved_low",
                       "room_activation_threshold","outdoor_activation_threshold","invalid_scope_inputs","verified_primary_recovery"):
            self.assertIsNone(standby_role(HVACAdvice("idle",reason),"winter",{"heat"},
                heat_enabled=True,cool_enabled=True,options={"heat_standby_policy":"scheduled"}))
        self.assertIsNone(standby_role(HVACAdvice("cool","protected_high"),"winter",{"heat"},
            heat_enabled=True,cool_enabled=True,options={"heat_standby_policy":"scheduled"}))

    def test_standby_scope_validation(self):
        from custom_components.thermal_rhythm.coordination import standby_configuration_valid
        o={"equipment_mode":"combined","control_mode":"standalone","heat_standby_policy":"scheduled","cool_standby_policy":"protected","pet_guard":True}
        self.assertTrue(standby_configuration_valid(o,ROLES))
        for change in ({"pet_guard":False},{"control_mode":"compatibility"},{"shared_heat_room_entities":["climate.other"]},{"heat_standby_policy":"unknown"},{"heating_demand_control":True},{"equipment_mode":"heating"}):
            self.assertFalse(standby_configuration_valid({**o,**change},ROLES))
        self.assertFalse(standby_configuration_valid(o,{**ROLES,"climate.heat2":frozenset(("heat",))}))
        self.assertTrue(standby_configuration_valid({},ROLES))


    def test_standby_mode_and_demand_history_are_distinct(self):
        machine=Changeover()
        states=state(h="heat")
        self.assertTrue(machine.arm(states,ROLES,0))
        self.assertIsNone(machine.step(states,ROLES,proof(0),"heat",TARGETS,0,demanded_role="idle"))
        self.assertEqual(machine.desired_role,"heat")
        self.assertEqual(machine.demand_role,"idle")
        self.assertEqual(demand(21.9,22,25,"winter",machine.demand_role).mode,"idle")
        self.assertEqual(demand(21.6,22,25,"winter",machine.demand_role).mode,"heat")
        machine.stop()
        self.assertEqual((machine.desired_role,machine.demand_role),("idle","idle"))
