"""Manual hold policy, expiry, return and persistence."""
import unittest
from datetime import datetime,time,timedelta,timezone,date
from zoneinfo import ZoneInfo
from custom_components.thermal_rhythm.manual import ManualOverride,expiry
from custom_components.thermal_rhythm.rhythm import Anchor

class ManualTests(unittest.TestCase):
    def test_expiry(self):
        now=datetime(2026,12,2,21,tzinfo=timezone.utc)
        common=(180,[Anchor(time(23))],[time(22),time(7)],time(0))
        self.assertEqual(expiry(now,"duration_or_bed",*common),now.timestamp()+7200)
        self.assertEqual(expiry(now,"duration",*common),now.timestamp()+10800)
        self.assertEqual(expiry(now,"bedtime",*common),now.timestamp()+7200)
        self.assertEqual(expiry(now,"next_period",*common),now.timestamp()+3600)
        self.assertEqual(expiry(now,"nightly",*common),now.timestamp()+10800)
        self.assertIsNone(expiry(now,"permanent",*common))
    def test_dated_and_weekly_anchors(self):
        now=datetime(2026,12,2,21,tzinfo=timezone.utc)
        later=Anchor(time(8),date(2026,12,7))
        self.assertEqual(expiry(now,"next_period",180,time(23),[later],time(0)),
            datetime(2026,12,7,8,tzinfo=timezone.utc).timestamp())
    def test_dst_duration_is_real_elapsed_time(self):
        now=datetime(2026,3,29,1,30,tzinfo=ZoneInfo("Europe/Budapest"))
        self.assertEqual(expiry(now,"duration",180,time(23),[],time(0)),now.timestamp()+10800)
    def test_hold_and_smooth_return(self):
        m=ManualOverride()
        self.assertTrue(m.begin("heat",24,0,1800,30))
        self.assertEqual(m.apply("heat",22,1799),24)
        self.assertEqual(m.apply("heat",20,2700),22)
        self.assertEqual(m.apply("heat",20,3600),20)
        self.assertIsNone(m.role)
    def test_pause_no_safety_override(self):
        m=ManualOverride()
        m.begin("heat",24,0,100,30)
        self.assertEqual(m.apply("heat",19,10,False),19)
        self.assertEqual(m.status,"paused")
        self.assertEqual(m.apply("cool",26,11),26)
    def test_repeated_changes_and_restore(self):
        m=ManualOverride()
        for i in range(6):
            self.assertTrue(m.begin("heat",24,i,i+300,30))
        copy=ManualOverride()
        self.assertTrue(copy.restore(m.snapshot(),7))
        self.assertEqual(copy.status,"restored_disarmed")
        self.assertFalse(m.begin("heat",24,8,300,30))
        self.assertEqual(m.status,"repeated_external_changes")
        self.assertFalse(copy.restore({"role":"heat","target":float("nan")},10))
