import unittest
from datetime import date
from custom_components.thermal_rhythm.const import DEFAULTS
from custom_components.thermal_rhythm.curve_editor import preview_curve,validate_curve

class CurveEditorTests(unittest.TestCase):
    def setUp(self):
        self.o={**DEFAULTS,"reference_temperature_c":22}
    def test_curve_matches_anchors(self):
        r=preview_curve(self.o,{"rhythm_enabled":True},date(2026,12,2))
        points={p["minute"]:p for p in r["points"]}
        self.assertEqual(len(points),97)
        self.assertEqual(points[420]["heat"],22)
        self.assertEqual(points[1380]["heat"],20)
        self.assertIsNone(points[420]["cool"])
    def test_additional_points_are_previewed_and_validated(self):
        o={**self.o,"equipment_mode":"combined"}
        extra=[{"time":"12:00","heat":21,"cool":25,"transition_minutes":60}]
        r=preview_curve(o,{"rhythm_enabled":True,"curve_points":extra},date(2026,12,2))
        points={p["minute"]:p for p in r["points"]}
        self.assertEqual((points[720]["heat"],points[720]["cool"]),(21,25))
        self.assertEqual(r["settings"]["curve_points"][0]["time"],"12:00:00")
        with self.assertRaises(ValueError):
            validate_curve(o,{"rhythm_enabled":True,"curve_points":[{**extra[0],"cool":22}]})
        with self.assertRaises(ValueError):
            validate_curve(o,{"rhythm_enabled":True,"curve_points":extra+extra})
    def test_protection_and_deadband(self):
        o={**self.o,"equipment_mode":"combined","pet_guard":True,"protected_min_c":21,"protected_max_c":26}
        r=preview_curve(o,{"rhythm_enabled":True},date(2026,12,2))
        self.assertEqual(r["points"][0]["heat"],21)
        with self.assertRaises(ValueError):
            validate_curve(o,{"cool_comfort_c":23})
    def test_invalid_gap_is_previewed_but_not_saved(self):
        o={**self.o,"equipment_mode":"combined","hvac_deadband_c":2}
        patch={"rhythm_enabled":True,"reference_temperature_c":22.5,"cool_comfort_c":24}
        preview=preview_curve(o,patch,date(2026,12,2))
        wake=next(p for p in preview["points"] if p["minute"]==420)
        self.assertEqual((wake["heat"],wake["cool"]),(22.5,24))
        self.assertIn("Daytime",preview["warnings"][0])
        self.assertIn("2 °C",preview["warnings"][0])
        with self.assertRaisesRegex(ValueError,"Daytime"):
            validate_curve(o,patch)
    def test_forbidden_fields_and_invalid_inputs(self):
        for p in ({"control_mode":"standalone"},{"rise_minutes":True},{"wake_time":"abc"},{"reference_temperature_c":float("nan")},{"rhythm_enabled":True,"wake_time":"22:55","bed_time":"23:00"}):
            with self.assertRaises(ValueError):
                validate_curve(self.o,p)

    def test_weekly_visual_rules(self):
        r=preview_curve(self.o,{"weekly_adjustments":[{"days":[2],"time":"12:00","comfort":23}]},date(2026,12,2))
        points={p["minute"]:p for p in r["points"]}
        self.assertEqual(points[660]["heat"],22)
        self.assertEqual(points[720]["heat"],23)
        for rules in ([{"days":[7],"time":"12:00","comfort":23}],[{"days":[2],"time":"12:00","eco":24}]):
            with self.assertRaises(ValueError):
                validate_curve(self.o,{"weekly_adjustments":rules})
