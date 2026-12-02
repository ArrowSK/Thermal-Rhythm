"""Outdoor and ventilation regression tests."""
import unittest
from custom_components.thermal_rhythm.environment import VentilationDetector, OutdoorSeason, advise_hvac, heating_peer_clear

class EnvironmentTests(unittest.TestCase):
    def test_inference_and_expiry(self):
        d=VentilationDetector()
        self.assertFalse(d.update(0,0,22,3).suspected)
        self.assertFalse(d.update(60,60,21.7,3).suspected)
        self.assertTrue(d.update(120,120,21.2,3).suspected)
        self.assertFalse(d.update(1920,1920,20,3).suspected)
        self.assertEqual(d.update(1950,1950,19,3).reason,"cooldown")
    def test_no_duplicates_or_small_gap(self):
        d=VentilationDetector()
        d.update(0,0,22,3)
        d.update(60,0,21,3)
        self.assertFalse(d.update(120,120,21,3).suspected)
        self.assertFalse(d.update(180,180,20,19).suspected)
    def test_invalid_or_cooling(self):
        d=VentilationDetector()
        d.update(0,0,22,3)
        d.update(60,60,21.7,3)
        self.assertFalse(d.update(120,120,21.1,3,cooling_possible=True).suspected)
        self.assertEqual(d.update(120,120,21, None).reason,"insufficient_sensor_data")
    def test_recovery(self):
        d=VentilationDetector()
        for x,t in ((0,22),(60,21.5),(120,21)):
            result=d.update(x,x,t,3)
        self.assertTrue(result.suspected)
        self.assertEqual(d.update(180,180,21.4,3).reason,"temperature_recovering")
    def test_weather_preference(self):
        s=OutdoorSeason()
        self.assertEqual(s.update(0,10),"winter")
        self.assertEqual(s.update(60,27),"winter")
        for now in range(120,50000,60):
            result=s.update(now,27)
        self.assertEqual(result,"summer")
        self.assertEqual(s.update(50100,None),"unknown")
    def test_demand_exclusive_and_season_exception(self):
        for season in ("winter","summer","transition"):
            self.assertEqual(advise_hvac(20,22,25,season).mode,"heat")
            self.assertEqual(advise_hvac(27,22,25,season).mode,"cool")
            self.assertEqual(advise_hvac(23,22,25,season).mode,"idle")
        self.assertEqual(advise_hvac(18,22,25,"summer",protected_min=19,protected_max=27,ventilating=True).mode,"heat")
        self.assertEqual(advise_hvac(18,22,25,"unknown").mode,"idle")
        self.assertEqual(advise_hvac(22,22,23,"winter").mode,"idle")
    def test_peer(self):
        self.assertTrue(heating_peer_clear("off"))
        for mode,action in (("cool","idle"),("off","cooling"),("unavailable",None),("auto",None)):
            self.assertFalse(heating_peer_clear(mode,action))

    def test_outdoor_season_biases_marginal_demand(self):
        self.assertEqual(advise_hvac(21.5,22,25,"winter").mode,"heat")
        self.assertEqual(advise_hvac(21.5,22,25,"summer").reason,"opposite_season_margin")
        self.assertEqual(advise_hvac(25.5,22,25,"summer").mode,"cool")
        self.assertEqual(advise_hvac(25.5,22,25,"winter").reason,"opposite_season_margin")
        self.assertEqual(advise_hvac(20,22,25,"summer").mode,"heat")
        self.assertEqual(advise_hvac(27,22,25,"winter").mode,"cool")
        self.assertEqual(advise_hvac(18,22,25,"summer",protected_min=19,protected_max=27).reason,"protected_low")
