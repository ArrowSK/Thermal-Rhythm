"""Advanced policy, helper representation and migration regression tests."""
import json
import unittest
from datetime import datetime
from custom_components.thermal_rhythm.advanced import (
    DelayedState,aggregate,select_schedule,proximity_home,bounded_adjustment,
    parse_adjustments,adjusted_temperatures)
from custom_components.thermal_rhythm.compatibility import helper_target
from custom_components.thermal_rhythm.migration import INVENTORY,preview_import

class AdvancedTests(unittest.TestCase):
    def test_delays_and_unknown(self):
        d=DelayedState()
        self.assertFalse(d.update(False,0))
        self.assertFalse(d.update(True,1,10,20))
        self.assertTrue(d.update(True,11,10,20))
        self.assertTrue(d.update(False,12,10,20))
        self.assertIsNone(d.update(None,13,10,20))
        self.assertIsNone(d.update(False,14,10,20))
        self.assertFalse(d.update(False,34,10,20))
        self.assertIsNone(aggregate([False,None]))
        self.assertTrue(aggregate([None,True]))
    def test_initial_qualification_is_not_missing_input(self):
        d=DelayedState()
        self.assertIsNone(d.initializing_seconds(0,902,0))
        self.assertIsNone(d.update(True,10,902,0))
        self.assertEqual(d.initializing_seconds(11,902,0),901)
        self.assertIsNone(d.update(True,911,902,0))
        self.assertTrue(d.update(True,912,902,0))
        self.assertIsNone(d.initializing_seconds(912,902,0))
        self.assertIsNone(d.update(None,913,902,0))
        self.assertIsNone(d.initializing_seconds(913,902,0))
    def test_schedule_selector(self):
        ids=["schedule.work","schedule.holiday"]
        states=dict(zip(ids,["off","on"]))
        names=dict(zip(ids,["Work","Holiday"]))
        self.assertTrue(select_schedule(ids,states,names))
        self.assertTrue(select_schedule(ids,states,names,"2"))
        self.assertFalse(select_schedule(ids,states,names,"off"))
        self.assertTrue(select_schedule(ids,states,names,"hol"))
        self.assertIsNone(select_schedule(ids,states,names,"unknown"))
        self.assertIsNone(select_schedule(ids,states,{x:"holiday" for x in ids},"hol"))
    def test_proximity(self):
        self.assertTrue(proximity_home(1,"towards",2))
        self.assertFalse(proximity_home(1,"away_from",2))
        self.assertIsNone(proximity_home(None,"towards",2))
        self.assertFalse(proximity_home(1,"stationary",2))
        self.assertIsNone(proximity_home(1,"unexpected",2))
    def test_responsive(self):
        self.assertEqual(bounded_adjustment(22,20,1,1),23)
        self.assertEqual(bounded_adjustment(22,21.5,1,1),22)
        self.assertIsNone(bounded_adjustment(22,None,1,1))
        self.assertIsNone(bounded_adjustment(22,20,-1,1))
    def test_weekly_rules(self):
        rules=parse_adjustments('[{"days":[0],"time":"09:00","comfort":23},{"days":[0],"time":"17:00","eco":20}]')
        self.assertEqual(adjusted_temperatures(datetime(2026,12,7,8),22,19,rules),(22,19))
        self.assertEqual(adjusted_temperatures(datetime(2026,12,7,18),22,19,rules),(23,20))
        self.assertEqual(adjusted_temperatures(datetime(2026,12,8,18),22,19,rules),(22,19))
        self.assertEqual(adjusted_temperatures(datetime(2026,12,7,18),22,19,parse_adjustments('[{"time":"00:00","eco":25}]')),(None,None))
        for value in ('[{"time":"09:00","action":"switch.turn_on"}]','[{"days":[8],"time":"09:00","eco":20}]'):
            with self.assertRaises(ValueError):
                parse_adjustments(value)
    def test_helper_grid(self):
        self.assertEqual(helper_target(19.5,5,30,0.5),19.5)
        self.assertIsNone(helper_target(19.5,5,30,1))
        self.assertIsNone(helper_target(31,5,30,1))
        self.assertIsNone(helper_target(21,5,30,None))
    def test_inventory_and_import(self):
        self.assertEqual(len(INVENTORY),85)
        raw={"input_trvs":["climate.test"],"input_temperature_comfort_static":22,
            "input_temperature_eco_static":19,"input_custom_action":[{"action":"switch.turn_on"}],
            "input_calibration_generic":True,"input_persons":["person.test"],"unknown_field":1}
        preview=preview_import(json.dumps(raw),"climate.test")
        self.assertEqual(preview.options["control_mode"],"observe")
        self.assertEqual(preview.options["reference_temperature_c"],22)
        self.assertEqual(preview.options["eco_temperature_c"],19)
        self.assertNotIn("presence_entities",preview.options)
        self.assertNotIn("input_custom_action",preview.options)
        self.assertEqual(len(preview.review),4)
    def test_weekly_transition_is_continuous_across_dst(self):
        from datetime import datetime,timezone
        from zoneinfo import ZoneInfo
        from custom_components.thermal_rhythm.advanced import smooth_weekly_temperatures,parse_adjustments
        zone=ZoneInfo("Europe/Budapest")
        for before,after,clock in ((datetime(2026,3,29,0,59,59,tzinfo=timezone.utc),datetime(2026,3,29,1,0,tzinfo=timezone.utc),"01:50"),
                                   (datetime(2026,10,25,0,59,59,tzinfo=timezone.utc),datetime(2026,10,25,1,0,tzinfo=timezone.utc),"02:50")):
            rules=parse_adjustments([{"days":[6],"time":clock,"comfort":21}])
            values=[smooth_weekly_temperatures(t.astimezone(zone),22,19,rules)[0] for t in (before,after)]
            self.assertLess(abs(values[1]-values[0]),0.01,(before,values))

    def test_legacy_away_options_are_reviewed_not_silently_enabled(self):
        import json
        result=preview_import(json.dumps({"input_away_offset":7,"input_away_options":["scheduler"]}),"climate.test")
        self.assertNotIn("away_offset_c",result.options)
        self.assertTrue(any("stored offset alone" in message for message in result.review))
        self.assertTrue(any("away-mode selections" in message for message in result.review))

    def test_legacy_eco_input_names_are_imported_and_conflicts_are_reviewed(self):
        import json
        raw={"input_temperature_minimum":"input_number.example_eco","input_temperature_minimum_static":17}
        result=preview_import(json.dumps(raw),"climate.test")
        self.assertEqual(result.options["eco_temperature_entity"],"input_number.example_eco")
        self.assertEqual(result.options["eco_temperature_c"],17)
        self.assertEqual(result.options["control_mode"],"observe")
        raw["input_temperature_eco_static"]=19
        conflict=preview_import(json.dumps(raw),"climate.test")
        self.assertNotIn("eco_temperature_c",conflict.options)
        self.assertTrue(any("duplicate Eco inputs" in message for message in conflict.review))

    def test_fahrenheit_and_invalid(self):
        preview=preview_import(json.dumps({"input_fahrenheit":True,"input_temperature_comfort_static":72,
            "input_temperature_eco_static":66}),"climate.test")
        self.assertAlmostEqual(preview.options["reference_temperature_c"],22.2222)
        self.assertAlmostEqual(preview.options["eco_temperature_c"],18.8889)
        for value in ("[]",'{"use_blueprint":{"path":"other.yaml"}}'):
            with self.assertRaises(ValueError):
                preview_import(value,"climate.test")

    def test_import_rejects_ambiguous_json_and_unsafe_yaml(self):
        for raw in (
            '{"input_temperature_comfort_static":21,"input_temperature_comfort_static":24}',
            '{"use_blueprint":{"path":"advanced_heating_control.yaml","input":{"input_fahrenheit":true,"input_fahrenheit":false}}}',
            '{"input_temperature_comfort_static":NaN}',
            '{"input_temperature_eco_static":Infinity}',
            "input_temperature_comfort_static: !!python/object/apply:os.system ['echo not executed']",
            "input_persons: &people [person.test]\ninput_trvs: *people",
            "input_temperature_comfort_static: 21\ninput_temperature_comfort_static: 24",
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    preview_import(raw,"climate.test")

    def test_import_wrong_domains_never_become_live_options(self):
        preview=preview_import(json.dumps({"input_temperature_sensor":"switch.not_a_sensor",
            "input_windows":["binary_sensor.window","binary_sensor.window"],
            "input_mode_guest":"bad..entity","input_temperature_comfort":"input_number.comfort"}),"climate.test")
        self.assertNotIn("room_temperature_entity",preview.options)
        self.assertNotIn("window_entities",preview.options)
        self.assertNotIn("guest_entity",preview.options)
        self.assertEqual(preview.options["comfort_temperature_entity"],"input_number.comfort")
        self.assertEqual(len(preview.review),3)

    def test_import_panhans_blueprint_path(self):
        preview=preview_import(json.dumps({"use_blueprint":{"path":"panhans/heating_control.yaml","input":{"input_trvs":["climate.test"],"input_temperature_comfort_static":22}}}),"climate.test")
        self.assertEqual(preview.options["reference_temperature_c"],22)
        self.assertEqual(preview.options["control_mode"],"observe")
        with self.assertRaises(ValueError):
            preview_import(json.dumps({"use_blueprint":{"path":"other/heating_control.yaml","input":{}}}),"climate.test")
