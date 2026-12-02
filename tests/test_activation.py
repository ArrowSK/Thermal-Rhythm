import unittest
from custom_components.thermal_rhythm.activation import restrict_demand,configuration_valid
from custom_components.thermal_rhythm.environment import HVACAdvice

class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.o={"activation_policy":"both","activation_outdoor_threshold_c":15,
            "activation_room_threshold_c":18,"activation_weather_fallback":False,
            "season_strategy":"heating","control_mode":"standalone","demand_tolerance_c":.3,
            "room_temperature_entity":"sensor.room","outdoor_temperature_entity":"sensor.outside"}

    def evaluate(self,role,indoor,outdoor,previous="idle",reason="ordinary",**kw):
        return restrict_demand(HVACAdvice(role,reason),indoor,outdoor,previous,self.o,**kw)

    def test_both_thresholds_and_hysteresis(self):
        self.assertEqual(self.evaluate("heat",17,14)[0].mode,"heat")
        self.assertEqual(self.evaluate("heat",17,16)[0].reason,"outdoor_activation_threshold")
        self.assertEqual(self.evaluate("heat",19,14)[0].reason,"room_activation_threshold")
        self.assertEqual(self.evaluate("heat",18.1,15.1,"heat")[0].mode,"heat")
        self.assertEqual(self.evaluate("cool",19,16)[0].mode,"cool")
        self.assertEqual(self.evaluate("cool",19,14)[0].mode,"idle")
        self.assertEqual(self.evaluate("idle",17,14)[0].mode,"idle")

    def test_unknown_and_protected_demand(self):
        self.assertFalse(self.evaluate("heat",17,None)[1])
        self.assertEqual(self.evaluate("heat",19,20,reason="protected_low")[0].mode,"heat")
        self.assertEqual(self.evaluate("heat",19,20,essential=True)[0].mode,"heat")
        self.o["activation_weather_fallback"]=True
        self.assertEqual(self.evaluate("heat",17,None)[0].mode,"heat")
        self.o["season_strategy"]="auto"
        self.assertFalse(self.evaluate("heat",17,None)[1])
        self.o["activation_weather_fallback"]=False
        self.o["shared_heat_room_entities"]=["climate.room"]
        self.assertFalse(configuration_valid(self.o,True))
