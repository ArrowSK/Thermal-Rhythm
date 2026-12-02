import unittest
from custom_components.thermal_rhythm.input_limits import strict_json,check_structure
from custom_components.thermal_rhythm.advanced import parse_adjustments

class ConfigurationLimits(unittest.TestCase):
    def test_strict_json(self):
        self.assertEqual(strict_json('{"text":"[[[[{","ok":true}'),{"text":"[[[[{","ok":True})
        for raw in ('{"x":1,"x":2}','{"x":NaN}','['*30+'0'+']'*30,'['+','.join(['0']*4097)+']'):
            with self.subTest(length=len(raw)),self.assertRaises(ValueError):
                strict_json(raw)

    def test_weekly_rules_reject_duplicate_and_deep_input(self):
        for raw in ('[{"time":"12:00","comfort":22,"comfort":23}]',
                    '['*30+'0'+']'*30):
            with self.assertRaises(ValueError):
                parse_adjustments(raw)
        self.assertEqual(parse_adjustments('[{"time":"12:00","comfort":22}]')[0]["comfort"],22)

    def test_structural_budget_for_native_lists(self):
        with self.assertRaises(ValueError):
            check_structure([0]*4097)
