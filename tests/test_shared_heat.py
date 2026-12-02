import unittest
from custom_components.thermal_rhythm.shared_heat import Room,aggregate_heat,compatible

class SharedHeatTests(unittest.TestCase):
    def evaluate(self,rooms,**kwargs):
        return aggregate_heat(rooms,22,"winter","idle",tolerance=.3,margin=.5,**kwargs)

    def test_colder_room_calls_for_heat(self):
        advice,valid=self.evaluate([Room(22,22,True),Room(19,21,True)])
        self.assertTrue(valid)
        self.assertEqual(advice.mode,"heat")

    def test_local_target_and_common_ceiling(self):
        self.assertEqual(self.evaluate([Room(22,24,True),Room(20,19,True)])[0].mode,"idle")
        self.assertEqual(self.evaluate([Room(22,22,True),Room(18,None,False)])[0].mode,"idle")

    def test_protection_and_invalid_inputs(self):
        self.assertEqual(self.evaluate([Room(18,20,True),Room(27,22,True)],lower=19.5,upper=27)[0].reason,"shared_room_upper_limit")
        self.assertEqual(self.evaluate([Room(19,19,True)],lower=19.5,upper=27,ventilating=True)[0].reason,"protected_low")
        self.assertFalse(self.evaluate([Room(float("nan"),22,True)])[1])
        self.assertFalse(self.evaluate([Room(20,None,True)])[1])
        self.assertFalse(compatible({"shared_heat_room_entities":["climate.room"]}))
