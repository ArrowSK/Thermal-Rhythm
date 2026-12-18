import unittest
from custom_components.thermal_rhythm.boiler import BoilerTrim, HeatingPeriods, setup_error


class BoilerTests(unittest.TestCase):
    def test_confirm_median_rate_limit_and_schedule_change(self):
        trim = BoilerTrim()
        def step(t, reading):
            return trim.update(t, "room", t, reading, 22)
        for t in (0, 60, 120):
            self.assertEqual(step(t, 26 if t == 120 else 21), 0)
        self.assertEqual(step(180, 21), 0.5)
        for t in range(240, 780, 60):
            self.assertEqual(step(t, 23), 0.5)
        self.assertEqual(step(780, 23), 0)
        self.assertEqual(step(840, 23), 0)
        for t in range(900, 1381, 60):
            step(t,23)
        self.assertEqual(trim.offset, -0.5)
        self.assertEqual(trim.update(1410, "room", 1410, 23, 21), 0)

    def test_boundary_missing_repeated_report_and_sensor_change(self):
        trim = BoilerTrim()
        for t in range(0, 360, 30):
            self.assertEqual(trim.update(t, "room", 1, 21, 22), 0)
        for t in range(360, 780, 30):
            self.assertEqual(trim.update(t, "room", t, 21.7, 22), 0)
        self.assertEqual(trim.update(780, "fallback", 780, 21, 22), 0)
        self.assertEqual(trim.update(960, "fallback", 960, 21, 22), 0.5)
        self.assertEqual(trim.update(990, "fallback", 990, None, 22), 0)

    def test_exclusions(self):
        base=dict(modulating_boiler=True,equipment_mode="combined",room_temperature_entity="sensor.room")
        self.assertIsNone(setup_error(base))
        for key,value in (("equipment_mode","reversible"),("control_mode","compatibility"),
                          ("room_temperature_entity",None),("heating_demand_control",True),
                          ("calibration_mode","generic"),("responsive_offset_c",1),
                          ("additional_heating_entities",["climate.second"])):
            self.assertTrue(setup_error({**base,key:value}))

    def test_reported_periods_exclude_gaps_and_initial_run(self):
        periods=HeatingPeriods()
        for t,action in enumerate(["heating","idle","heating","idle","heating",None,"idle","heating"]):
            periods.observe(action,t*30)
        self.assertEqual(periods.observe("idle",400),{"periods":1,"under_5_min":1})
