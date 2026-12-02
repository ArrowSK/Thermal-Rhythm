"""Policy and command safety regression tests."""
import unittest
from datetime import time
from custom_components.thermal_rhythm.heating import policy, in_period, CommandGuard

class HeatingPolicyTests(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(policy(22, 19).target_c, 22)
        self.assertEqual(policy(22, 19, scheduled=False).target_c, 19)
        self.assertFalse(policy(22, 19, scheduled=None).permits_write)
    def test_period(self):
        self.assertTrue(in_period(time(23), time(22), time(6)))
        self.assertTrue(in_period(time(3), time(22), time(6)))
        self.assertFalse(in_period(time(6), time(22), time(6)))
        self.assertTrue(in_period(time(12), time(6), time(22)))
        self.assertTrue(in_period(time(12), time(6), time(6)))
    def test_presence(self):
        self.assertEqual(policy(22,19,presence=("home","away")).target_c,22)
        self.assertEqual(policy(22,19,presence=("work","not_home")).reason,"away")
        self.assertFalse(policy(22,19,presence=("unknown","not_home")).permits_write)
        self.assertEqual(policy(22,19,presence=("home","unavailable")).target_c,22)
    def test_windows_and_overrides(self):
        self.assertEqual(policy(22,19,windows=("on",),profile="comfort").target_c,19)
        self.assertFalse(policy(22,19,windows=("unknown",)).permits_write)
        self.assertEqual(policy(22,19,profile="eco").target_c,19)
        self.assertEqual(policy(22,19,profile="comfort",presence=("not_home",)).target_c,22)
    def test_suspension(self):
        for kwargs in ({"season":"off"},{"season":"unknown"},{"hold":"on"},{"hold":"unavailable"},{"profile":"invalid"}):
            self.assertFalse(policy(22,19,**kwargs).permits_write)
        self.assertFalse(policy(19,22).permits_write)
        self.assertFalse(policy(float("nan"),19).permits_write)

class GuardTests(unittest.TestCase):
    def test_default_and_ack(self):
        g=CommandGuard()
        self.assertFalse(g.ready(22,20,0))
        self.assertTrue(g.arm(20))
        self.assertTrue(g.ready(22,20,0))
        self.assertFalse(g.ready(22,20,30))
        self.assertFalse(g.ready(22,22,31))
        self.assertFalse(g.ready(19,22,59))
        self.assertTrue(g.ready(19,22,60))
    def test_external_change(self):
        g=CommandGuard(); g.arm(20)
        self.assertFalse(g.ready(22,21,0))
        self.assertFalse(g.armed)
        self.assertEqual(g.status,"external_change")
    def test_unconfirmed(self):
        g=CommandGuard(); g.arm(20); g.ready(22,20,0)
        self.assertFalse(g.ready(22,20,90))
        self.assertFalse(g.armed)
        self.assertEqual(g.status,"ack_timeout")
    def test_unavailable(self):
        g=CommandGuard(); g.arm(20)
        self.assertFalse(g.inspect(None,0))
        self.assertFalse(g.armed)
    def test_pending_conflict(self):
        g=CommandGuard(); g.arm(20); g.ready(22,20,0)
        self.assertFalse(g.arm(20))
        self.assertFalse(g.inspect(23,1))
        self.assertFalse(g.armed)
    def test_no_duplicate(self):
        g=CommandGuard(); g.arm(20)
        self.assertFalse(g.ready(20,20,0))
        self.assertIsNone(g.pending)

    def test_late_ack_still_disarms(self):
        g=CommandGuard(); g.arm(20); g.ready(22,20,0)
        self.assertFalse(g.inspect(22,91))
        self.assertFalse(g.armed)
        self.assertEqual(g.status,"ack_timeout")
