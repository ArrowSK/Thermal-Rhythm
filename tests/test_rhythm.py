"""Deterministic rhythm, guard grid and monitor tests."""
import unittest
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo
from custom_components.thermal_rhythm.rhythm import parse_anchor, smooth_target, protected_target, monitor_temperature

class RhythmTests(unittest.TestCase):
    def curve(self, hour, minute=0, **kwargs):
        return smooth_target(datetime(2026,12,2,hour,minute),22,20,time(7),time(23),120,120,**kwargs)
    def test_endpoints(self):
        for h,m,v in [(0,0,20),(5,0,20),(6,0,21),(7,0,22),(21,0,22),(22,0,21),(23,0,20)]:
            self.assertEqual(self.curve(h,m),v)
    def test_extra_points_affect_the_same_runtime_curve(self):
        points=[{"time":"12:00","heat":21.0,"cool":25.0,"transition_minutes":60},
                {"time":"18:00","heat":22.0,"cool":24.0,"transition_minutes":60}]
        self.assertEqual(self.curve(9,30,extra_points=points,continuous_curve=True),21.5)
        self.assertEqual(self.curve(12,extra_points=points,continuous_curve=True),21)
        self.assertEqual(self.curve(18,extra_points=points,continuous_curve=True),22)
        self.assertEqual(smooth_target(datetime(2026,12,2,12),24,23,time(7),time(23),120,120,cooling=True,extra_points=points,continuous_curve=True),25)
    def test_existing_extra_point_ramps_are_preserved(self):
        points=[{"time":"12:00","heat":21.0,"cool":25.0,"transition_minutes":60}]
        self.assertEqual(self.curve(11,30,extra_points=points),21.5)
        self.assertEqual(self.curve(9,30,extra_points=points),22)
    def test_extra_points_reject_duplicate_anchor_times(self):
        points=[{"time":"07:30","heat":21,"cool":25,"transition_minutes":60}]
        self.assertEqual(self.curve(7,extra_points=points,continuous_curve=True),22)
        points=[{"time":"12:00","heat":21,"cool":25,"transition_minutes":60}]
        self.assertIsNone(self.curve(12,wake_override=parse_anchor("12:00:00"),extra_points=points,continuous_curve=True))
    def test_extra_points_wrap_around_midnight(self):
        points=[{"time":"01:00","heat":19,"cool":26,"transition_minutes":60}]
        self.assertEqual(self.curve(1,extra_points=points,continuous_curve=True),19)
        self.assertEqual(self.curve(0,extra_points=points,continuous_curve=True),19.5)
    def test_monotonic_and_bounded(self):
        samples=[self.curve(h,m) for h in range(5,7) for m in range(60)]
        self.assertEqual(samples,sorted(samples))
        self.assertTrue(all(20<=x<=22 for x in samples))
    def test_dated_wake(self):
        self.assertEqual(self.curve(7,wake_override=parse_anchor("2026-12-02 09:00:00")),20)
        self.assertEqual(self.curve(8,wake_override=parse_anchor("2026-12-02 09:00:00")),21)
        self.assertEqual(self.curve(7,wake_override=parse_anchor("2026-12-03 09:00:00")),22)
    def test_alarm_moves_morning_anchor_in_continuous_curve_only_on_its_date(self):
        points=[{"time":"01:00","heat":20,"cool":23,"transition_minutes":30},
                {"time":"12:00","heat":21,"cool":24,"transition_minutes":30}]
        alarm=parse_anchor("2026-12-02 09:00:00")
        args=dict(extra_points=points,continuous_curve=True,wake_override=alarm)
        self.assertAlmostEqual(self.curve(5,**args),21)
        self.assertEqual(self.curve(9,**args),22)
        self.assertEqual(self.curve(12,**args),21)
        tomorrow=smooth_target(datetime(2026,12,3,7),22,20,time(7),time(23),120,120,**args)
        self.assertEqual(tomorrow,22)
    def test_past_alarm_does_not_replace_the_usual_wake_time(self):
        old=parse_anchor("2026-11-30 06:00:00")
        self.assertEqual(smooth_target(datetime(2026,12,3,7,35),22,20,time(7,35),time(23),120,120,wake_override=old),22)
        self.assertLess(smooth_target(datetime(2026,12,3,6),22,20,time(7,35),time(23),120,120,wake_override=old),22)
    def test_dated_alarm_moves_nearby_point_and_preserves_surrounding_days(self):
        points=[{"time":"08:30:00","heat":22,"cool":24,"transition_minutes":30}]
        alarm=parse_anchor("2026-12-05 08:35:00")
        for day in (4,5,6):
            for cooling in (False,True):
                now=datetime(2026,12,day,10,tzinfo=ZoneInfo("Europe/Budapest"))
                args=(now,24 if cooling else 23,23 if cooling else 21,time(7,35),time(23),90,120)
                expected=smooth_target(*args,cooling=cooling,extra_points=points)
                self.assertEqual(expected,24 if cooling else 22)
                self.assertEqual(smooth_target(*args,wake_override=alarm,cooling=cooling,extra_points=points),expected)
        for hour,minute,expected in [(8,35,23),(9,0,23),(9,30,22)]:
            self.assertEqual(smooth_target(datetime(2026,12,5,hour,minute),23,21,time(7,35),time(23),90,120,
                wake_override=alarm,extra_points=points,strict_dated_overrides=True),expected)

    def test_dated_alarm_keeps_distant_point_fixed(self):
        points=[{"time":"10:30:00","heat":22,"cool":24,"transition_minutes":30}]
        alarm=parse_anchor("2026-12-05 08:35:00")
        self.assertEqual(smooth_target(datetime(2026,12,5,10,30),23,21,time(7,35),time(23),90,120,
            wake_override=alarm,extra_points=points),22)
    def test_alarm_shift_collision_falls_back_to_valid_schedule(self):
        points=[{"time":"08:30","heat":22,"cool":24,"transition_minutes":30},
                {"time":"10:00","heat":21.5,"cool":24,"transition_minutes":30}]
        alarm=parse_anchor("2026-12-05 09:30:00")
        args=(datetime(2026,12,5,8,35),23,21,time(7,35),time(23),90,120)
        self.assertIsNone(smooth_target(*args,wake_override=alarm,extra_points=points,strict_dated_overrides=True))
        self.assertEqual(smooth_target(*args,wake_override=alarm,extra_points=points),smooth_target(*args,extra_points=points))

    def test_conflicting_dated_alarm_does_not_rescue_invalid_base_schedule(self):
        points=[{"time":"07:35:00","heat":22,"cool":24,"transition_minutes":30}]
        self.assertIsNone(smooth_target(datetime(2026,12,4,10),23,21,time(7,35),time(23),90,120,
            wake_override=parse_anchor("2026-12-05 08:35:00"),extra_points=points))
    def test_repeating_bed(self):
        self.assertEqual(self.curve(21,bed_override=parse_anchor("21:00:00")),20)
    def test_cross_midnight_ramp(self):
        self.assertEqual(smooth_target(datetime(2026,12,2,23,30),22,20,time(1),time(21),180,120),21)
    def test_tomorrow_dated_ramp(self):
        self.assertEqual(smooth_target(datetime(2026,12,2,23),22,20,time(7),time(21),120,60,
            wake_override=parse_anchor("2026-12-03 00:00:00")),21)
    def test_invalid_and_overlap(self):
        self.assertIsNone(self.curve(7,wake_override=parse_anchor("22:30:00")))
        self.assertIsNone(smooth_target(datetime(2026,12,2,7),20,22,time(7),time(23),60,60))
        for value in ("unknown","2026-12-02","2026","07:00+01:00"):
            with self.assertRaises(ValueError): parse_anchor(value)
    def test_zero_duration(self):
        self.assertEqual(smooth_target(datetime(2026,12,2,7),22,20,time(7),time(23),0,0),22)
    def test_dst_wall_time(self):
        self.assertEqual(smooth_target(datetime(2026,3,29,6,tzinfo=timezone.utc),22,20,time(7),time(23),120,120),21)
    def test_dst_transition_is_continuous_in_real_time(self):
        zone=ZoneInfo("Europe/Budapest")
        for before,after in ((datetime(2026,3,29,0,59,59,tzinfo=timezone.utc),datetime(2026,3,29,1,0,tzinfo=timezone.utc)),
                             (datetime(2026,10,25,0,59,59,tzinfo=timezone.utc),datetime(2026,10,25,1,0,tzinfo=timezone.utc))):
            for cooling in (False,True):
                values=[smooth_target(t.astimezone(zone),24 if cooling else 22,23 if cooling else 20,time(3),time(23),120,120,cooling=cooling) for t in (before,after)]
                self.assertLess(abs(values[1]-values[0]),0.01,(before,cooling,values))

    def test_continuous_multi_point_curve_is_smooth_across_dst(self):
        zone=ZoneInfo("Europe/Budapest")
        points=[{"time":"12:00","heat":21,"cool":25,"transition_minutes":30}]
        for before,after in ((datetime(2026,3,29,0,59,59,tzinfo=timezone.utc),datetime(2026,3,29,1,0,tzinfo=timezone.utc)),
                             (datetime(2026,10,25,0,59,59,tzinfo=timezone.utc),datetime(2026,10,25,1,0,tzinfo=timezone.utc))):
            for cooling in (False,True):
                values=[smooth_target(t.astimezone(zone),24 if cooling else 22,23 if cooling else 20,time(7),time(23),120,120,cooling=cooling,extra_points=points,continuous_curve=True) for t in (before,after)]
                self.assertLess(abs(values[1]-values[0]),0.01,(before,cooling,values))

    def test_dst_shifted_duplicate_anchors_fail_closed(self):
        zone=ZoneInfo("Europe/Budapest")
        alarm=parse_anchor("2026-03-29 02:30:00")
        points=[{"time":"03:30","heat":21,"cool":25,"transition_minutes":30}]
        value=smooth_target(datetime(2026,3,29,3,15,tzinfo=zone),22,20,time(7),time(23),120,120,wake_override=alarm,extra_points=points,continuous_curve=True)
        self.assertIsNone(value)

    def test_dst_alarm_uses_first_fold_and_shifts_missing_time_forward(self):
        zone=ZoneInfo("Europe/Budapest")
        spring=parse_anchor("2026-03-29 02:30:00")
        before=datetime(2026,3,29,3,29,tzinfo=zone)
        reached=datetime(2026,3,29,3,30,tzinfo=zone)
        args=dict(wake_override=spring)
        self.assertLess(smooth_target(before,22,20,time(7),time(23),120,120,**args),22)
        self.assertEqual(smooth_target(reached,22,20,time(7),time(23),120,120,**args),22)
        autumn=parse_anchor("2026-10-25 02:30:00")
        first=datetime(2026,10,25,2,30,tzinfo=zone,fold=0)
        self.assertEqual(smooth_target(first,22,20,time(7),time(23),120,120,wake_override=autumn),22)

    def test_dst_gap_and_fold_follow_local_clock(self):
        zone=ZoneInfo("Europe/Budapest")
        points=[{"time":"12:00","heat":21,"cool":25,"transition_minutes":30}]
        def target(utc):
            local=utc.replace(tzinfo=timezone.utc).astimezone(zone)
            return smooth_target(local,22,20,time(7),time(23),120,120,extra_points=points,continuous_curve=True)
        # Repeated wall times are one real hour apart and advance smoothly.
        first=target(datetime(2026,10,25,0,30))
        second=target(datetime(2026,10,25,1,30))
        self.assertLess(first,second)
        self.assertTrue(20 <= first <= second <= 22)
        # The missing spring hour is skipped; each real instant still yields a bounded value.
        for utc in (datetime(2026,3,29,0,59),datetime(2026,3,29,1,0)):
            self.assertTrue(20 <= target(utc) <= 22)

class ProtectionTests(unittest.TestCase):
    def test_round_inward(self):
        self.assertEqual(protected_target(18,5,30,1,lower=19.5,upper=26.5).target,20)
        self.assertEqual(protected_target(29,5,30,1,lower=19.5,upper=26.5).target,26)
    def test_original_grid(self):
        self.assertEqual(protected_target(19,5.2,30,0.5,lower=19.4,upper=26).target,19.7)
    def test_impossible_or_unknown(self):
        for step in (None,0,1):
            self.assertIsNone(protected_target(20,5,30,step,lower=20.1,upper=20.4).target)
        self.assertIsNone(protected_target(20,5,18,0.5,lower=19.5,upper=27).target)
    def test_fahrenheit(self):
        self.assertEqual(protected_target(64,41,86,1,lower=67.1,upper=80.6).target,68)
    def test_bounds_invariant(self):
        for n in range(50,350):
            result=protected_target(n/10,5.2,30,0.5,lower=19.4,upper=26.4).target
            self.assertGreaterEqual(result,19.4)
            self.assertLessEqual(result,26.4)
    def test_monitor(self):
        for value,status in [(19,"too_cold"),(19.5,"normal"),(27,"normal"),(27.1,"too_hot")]:
            self.assertEqual(monitor_temperature(value,10,60,19.5,27).status,status)
        self.assertEqual(monitor_temperature(22,61,60,19.5,27).status,"sensor_stale")
        self.assertEqual(monitor_temperature(None,0,60,19.5,27).status,"sensor_unavailable")
        self.assertIsNone(monitor_temperature(22,61,60,19.5,27).low)

    def test_monitor_rejects_implausible_and_future_readings(self):
        for value in (-30.1, 60.1, 85, 65535, float("inf"), float("nan")):
            with self.subTest(value=value):
                result=monitor_temperature(value,10,60,19.5,27)
                self.assertEqual(result.status,"sensor_unavailable")
                self.assertIsNone(result.temperature_c)
        self.assertEqual(monitor_temperature(-30,10,60,19.5,27).status,"too_cold")
        self.assertEqual(monitor_temperature(60,10,60,19.5,27).status,"too_hot")
        self.assertIsNone(monitor_temperature(22,-1,60,19.5,27).temperature_c)

class ConfiguredStepTests(unittest.TestCase):
    def test_device_step_takes_precedence(self):
        from custom_components.thermal_rhythm.rhythm import resolve_primary_step
        self.assertEqual(resolve_primary_step(1, 0.5, '°C'), 1)
        self.assertEqual(resolve_primary_step(0, 0.5, '°C'), 0)

    def test_missing_step_needs_user_choice_and_converts_units(self):
        from custom_components.thermal_rhythm.rhythm import resolve_primary_step
        self.assertIsNone(resolve_primary_step(None, None, '°C'))
        self.assertEqual(resolve_primary_step(None, 0.5, '°C'), 0.5)
        self.assertAlmostEqual(resolve_primary_step(None, 0.5, '°F'), 0.9)
        self.assertIsNone(resolve_primary_step(None, 0.5, 'K'))
