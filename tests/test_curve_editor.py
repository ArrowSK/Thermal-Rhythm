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
    def test_protection_and_deadband(self):
        o={**self.o,"equipment_mode":"combined","pet_guard":True,"protected_min_c":21,"protected_max_c":26}
        r=preview_curve(o,{"rhythm_enabled":True},date(2026,12,2))
        self.assertEqual(r["points"][0]["heat"],21)
        with self.assertRaises(ValueError):
            validate_curve(o,{"cool_comfort_c":23})
    def test_forbidden_fields_and_invalid_inputs(self):
        for p in ({"control_mode":"standalone"},{"rise_minutes":True},{"wake_time":"abc"},{"reference_temperature_c":float("nan")},{"rhythm_enabled":True,"wake_time":"22:55","bed_time":"23:00"}):
            with self.assertRaises(ValueError):
                validate_curve(self.o,p)
