"""Calibration, valve recommendations and dependency discovery."""
import unittest
from datetime import datetime
from custom_components.thermal_rhythm.trv import calibration_offset,compensated_target,valve_target,maintenance_due
from custom_components.thermal_rhythm.dependency_audit import scan_references

class TRVTests(unittest.TestCase):
    def test_offset(self):
        self.assertEqual(calibration_offset(20,22,0,3,.5),-2)
        self.assertEqual(calibration_offset(20,22,0,3,.5,-1),2)
        self.assertEqual(calibration_offset(20,25,-1,3,.5),-3)
        self.assertIsNone(calibration_offset(20,22,6,3,.5))
        self.assertEqual(calibration_offset(20,20.2,1,3,.5),1)
    def test_generic(self):
        self.assertEqual(compensated_target(22,20,24,3),25)
        self.assertIsNone(compensated_target(22,None,24,3))
    def test_valve(self):
        self.assertEqual(valve_target(22,21,2,100,5,"regular"),50)
        self.assertEqual(valve_target(22,21,2,100,5,"optimistic"),25)
        self.assertEqual(valve_target(22,23,2,100,5,"regular"),0)
        self.assertEqual(valve_target(22,10,2,83,5,"pessimistic"),80)
    def test_maintenance(self):
        self.assertTrue(maintenance_due(datetime(2026,12,7,12,5),0,"12:00"))
        self.assertFalse(maintenance_due(datetime(2026,12,7,12,15),0,"12:00"))
        self.assertFalse(maintenance_due(datetime(2026,12,8,12,5),0,"12:00"))
    def test_dependency_literals(self):
        result=scan_references({"actions":[{"target":{"entity_id":"climate.test"}},{"template":"{{ states('climate.test2') }}"}]},["climate.test"])
        self.assertEqual(result,[{"entity_id":"climate.test","path":"actions/0/target/entity_id"}])
