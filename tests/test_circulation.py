import unittest
from custom_components.thermal_rhythm.circulation import FanSession,request_fan

class FanTests(unittest.TestCase):
    def test_comfort_occupancy_and_hysteresis(self):
        self.assertEqual(request_fan("comfort",occupied=True,indoor=25)[0],True)
        self.assertFalse(request_fan("comfort",occupied=False,indoor=30,allow_empty=True)[0])
        self.assertFalse(request_fan("comfort",occupied=None,indoor=30)[0])
        self.assertTrue(request_fan("comfort",occupied=True,indoor=24.6,running=True)[0])
        self.assertFalse(request_fan("comfort",occupied=True,indoor=30,quiet=True)[0])
    def test_balance_and_follow(self):
        self.assertTrue(request_fan("balance",occupied=False,allow_empty=True,gradient=3)[0])
        self.assertFalse(request_fan("balance",occupied=True,gradient=None)[0])
        self.assertFalse(request_fan("follow",occupied=True,hvac_active=None)[0])
        self.assertTrue(request_fan("follow",occupied=True,hvac_active=True)[0])
        self.assertFalse(request_fan("follow",occupied=False,hvac_active=True)[0])
    def test_manual_on_never_claimed(self):
        f=FanSession()
        self.assertIsNone(f.step("on",False,0,60,True))
        self.assertTrue(f.blocked)
        self.assertIsNone(f.step("on",False,120,60,False))
    def test_timeout_and_manual_change(self):
        f=FanSession()
        self.assertEqual(f.step("off",True,0,60,True),"on")
        self.assertIsNone(f.step("off",True,90,60,True))
        self.assertTrue(f.blocked)
        f.reset()
        self.assertEqual(f.step("off",True,100,60,True),"on")
        self.assertIsNone(f.step("on",True,101,60,True))
        self.assertIsNone(f.step("off",True,102,60,True))
        self.assertEqual(f.status,"manual_override")
    def test_maximum_runtime_and_disarm(self):
        f=FanSession()
        self.assertEqual(f.step("off",True,0,60,True),"on")
        self.assertIsNone(f.step("on",True,1,60,True))
        self.assertEqual(f.step("on",True,60,60,True),"off")
        self.assertIsNone(f.step("off",True,61,60,True))
        self.assertIsNone(f.step("off",True,200,60,True))
        self.assertIsNone(f.step("off",False,201,60,True))
        self.assertEqual(f.step("off",True,202,60,True),"on")
        self.assertEqual(f.step("on",True,203,60,False),"off")
