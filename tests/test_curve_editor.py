import unittest
from datetime import date
from custom_components.thermal_rhythm.const import DEFAULTS
from custom_components.thermal_rhythm.curve_editor import preview_curve,validate_curve

class CurveEditorTests(unittest.TestCase):
    def setUp(self):
        self.o={**DEFAULTS,"reference_temperature_c":22}
    def test_curve_matches_anchors(self):
        r=preview_curve(self.o,{"rhythm_enabled":True},date(2026,12,2))
        points={p["minute"]:p for p in r["points"]}
        self.assertEqual(len(points),97)
        self.assertEqual(points[420]["heat"],22)
        self.assertEqual(points[1380]["heat"],20)
        self.assertIsNone(points[420]["cool"])
    def test_preview_uses_local_timezone_across_dst(self):
        from zoneinfo import ZoneInfo
        from datetime import datetime,time
        from custom_components.thermal_rhythm.rhythm import smooth_target
        zone=ZoneInfo("Europe/Budapest")
        patch={"rhythm_enabled":True,"wake_time":"03:00","rise_minutes":120}
        spring=preview_curve(self.o,patch,date(2026,3,29),timezone_info=zone)
        points={p["minute"]:p for p in spring["points"]}
        self.assertTrue(points[135]["skipped"])
        for minute in (105,180,195):
            stamp=datetime(2026,3,29,minute//60,minute%60,tzinfo=zone)
            expected=smooth_target(stamp,22,20,time(3),time(23),120,120)
            self.assertAlmostEqual(points[minute]["heat"],expected,places=3)
        self.assertIn("skipped",spring["timeline_note"])
        from custom_components.thermal_rhythm.rhythm import parse_anchor
        alarm=parse_anchor("2026-03-29 02:07:00")
        adjusted=preview_curve(self.o,patch,date(2026,3,29),alarm,timezone_info=zone)
        shifted=next(p for p in adjusted["points"] if p["minute"]==187)
        self.assertEqual(shifted["heat"],22)
        fall=preview_curve(self.o,patch,date(2026,10,25),timezone_info=zone)
        self.assertIn("first occurrence",fall["timeline_note"])

    def test_date_specific_alarm_preview_changes_only_relevant_day(self):
        from custom_components.thermal_rhythm.rhythm import parse_anchor
        options={**self.o,"equipment_mode":"combined"}
        patch={"rhythm_enabled":True}
        alarm=parse_anchor("2026-12-03 08:07:00")
        usual=preview_curve(options,patch,date(2026,12,3))
        adjusted=preview_curve(options,patch,date(2026,12,3),alarm)
        values={p["minute"]:p for p in adjusted["points"]}
        self.assertIn(487,values)
        self.assertEqual(values[487]["heat"],22)
        self.assertEqual(values[487]["cool"],options["cool_comfort_c"])
        self.assertNotEqual(next(p for p in usual["points"] if p["minute"]==420)["heat"],next(p for p in adjusted["points"] if p["minute"]==420)["heat"])
        later=preview_curve(options,patch,date(2026,12,5),alarm)
        usual_later=preview_curve(options,patch,date(2026,12,5))
        later_by_minute={p["minute"]:p for p in later["points"]}
        for point in usual_later["points"]:
            self.assertEqual(later_by_minute[point["minute"]],point)

    def test_additional_points_are_previewed_and_validated(self):
        o={**self.o,"equipment_mode":"combined","season_strategy":"year_round"}
        extra=[{"time":"12:00","heat":21,"cool":25,"transition_minutes":60}]
        r=preview_curve(o,{"rhythm_enabled":True,"curve_points":extra},date(2026,12,2))
        points={p["minute"]:p for p in r["points"]}
        self.assertEqual((points[720]["heat"],points[720]["cool"]),(21,25))
        self.assertEqual(r["settings"]["curve_points"][0]["time"],"12:00:00")
        with self.assertRaises(ValueError):
            validate_curve(o,{"rhythm_enabled":True,"curve_points":[{**extra[0],"cool":22}]})
        with self.assertRaises(ValueError):
            validate_curve(o,{"rhythm_enabled":True,"curve_points":extra+extra})
    def test_protection_and_deadband(self):
        o={**self.o,"equipment_mode":"combined","season_strategy":"year_round","pet_guard":True,"protected_min_c":21,"protected_max_c":26}
        r=preview_curve(o,{"rhythm_enabled":True},date(2026,12,2))
        self.assertEqual(r["points"][0]["heat"],21)
        with self.assertRaises(ValueError):
            validate_curve(o,{"cool_comfort_c":23})
    def test_invalid_gap_is_previewed_but_not_saved(self):
        o={**self.o,"equipment_mode":"combined","hvac_deadband_c":2,"season_strategy":"year_round"}
        patch={"rhythm_enabled":True,"reference_temperature_c":22.5,"cool_comfort_c":24}
        preview=preview_curve(o,patch,date(2026,12,2))
        wake=next(p for p in preview["points"] if p["minute"]==420)
        self.assertEqual((wake["heat"],wake["cool"]),(22.5,24))
        self.assertIn("Daytime",preview["warnings"][0])
        self.assertIn("2 °C",preview["warnings"][0])
        with self.assertRaisesRegex(ValueError,"Daytime"):
            validate_curve(o,patch)

    def test_auto_season_accepts_narrow_ordered_targets_without_changing_them(self):
        o={**self.o,"equipment_mode":"combined","hvac_deadband_c":2,"season_strategy":"auto"}
        result=validate_curve(o,{"rhythm_enabled":True,"reference_temperature_c":23,"cool_comfort_c":24})
        self.assertEqual((result["reference_temperature_c"],result["cool_comfort_c"]),(23,24))
        preview=preview_curve(o,{"rhythm_enabled":True,"reference_temperature_c":23,"cool_comfort_c":24},date(2026,12,4))
        self.assertFalse(any("weekly rule" in warning for warning in preview["warnings"]))
        overlapping=validate_curve(o,{"reference_temperature_c":24,"cool_comfort_c":24})
        self.assertEqual(overlapping["reference_temperature_c"],24)

    def test_single_season_preserves_independent_comfort_targets(self):
        patch={"rhythm_enabled":True,"reference_temperature_c":23,"cool_comfort_c":20,
               "cool_sleep_c":20,"cool_eco_c":21}
        for season in ("heating","cooling"):
            with self.subTest(season=season):
                options={**self.o,"equipment_mode":"combined","season_strategy":season}
                result=validate_curve(options,{**patch,"weekly_adjustments":[{"days":[0],"time":"12:00","comfort":23}]})
                self.assertEqual((result["reference_temperature_c"],result["cool_comfort_c"]),(23,20))
                self.assertFalse(preview_curve(options,patch,date(2026,12,2))["warnings"])
        with self.assertRaises(ValueError):
            validate_curve({**self.o,"equipment_mode":"combined","season_strategy":"year_round"},patch)
    def test_preview_includes_a_point_between_quarter_hours(self):
        o={**self.o,"equipment_mode":"combined"}
        point={"time":"12:07","heat":21,"cool":25,"transition_minutes":30}
        preview=preview_curve(o,{"rhythm_enabled":True,"continuous_curve":True,"curve_points":[point]},date(2026,12,2))
        samples={item["minute"]:item for item in preview["points"]}
        self.assertEqual((samples[727]["heat"],samples[727]["cool"]),(21,25))
    def test_weekly_change_is_continuous_in_multi_point_mode(self):
        from datetime import datetime
        from custom_components.thermal_rhythm.advanced import smooth_weekly_temperatures,parse_adjustments
        rules=parse_adjustments([{"days":[3],"time":"12:00","comfort":21}])
        before=smooth_weekly_temperatures(datetime(2026,12,3,11,59,59),22,19,rules)[0]
        boundary=smooth_weekly_temperatures(datetime(2026,12,3,12),22,19,rules)[0]
        after=smooth_weekly_temperatures(datetime(2026,12,3,12,30),22,19,rules)[0]
        self.assertAlmostEqual(before,boundary,places=4)
        self.assertEqual(after,21)
        before_midnight=smooth_weekly_temperatures(datetime(2026,12,3,23,59,59),22,19,rules)[0]
        midnight=smooth_weekly_temperatures(datetime(2026,12,4),22,19,rules)[0]
        self.assertAlmostEqual(before_midnight,midnight,places=4)
        patch={"rhythm_enabled":True,"continuous_curve":True,"curve_points":[{"time":"16:00","heat":21,"cool":25,"transition_minutes":30}],"weekly_adjustments":rules}
        preview=preview_curve({**self.o,"equipment_mode":"combined"},patch,date(2026,12,3))
        at_noon=next(p["heat"] for p in preview["points"] if p["minute"]==720)
        self.assertAlmostEqual(at_noon,21.417,places=3)
    def test_forbidden_fields_and_invalid_inputs(self):
        for p in ({"control_mode":"standalone"},{"rise_minutes":True},{"wake_time":"abc"},{"reference_temperature_c":float("nan")},{"rhythm_enabled":True,"wake_time":"22:55","bed_time":"23:00"}):
            with self.assertRaises(ValueError):
                validate_curve(self.o,p)

    def test_weekly_visual_rules(self):
        r=preview_curve(self.o,{"weekly_adjustments":[{"days":[2],"time":"12:00","comfort":23}]},date(2026,12,2))
        points={p["minute"]:p for p in r["points"]}
        self.assertEqual(points[660]["heat"],22)
        self.assertEqual(points[720]["heat"],23)
        for rules in ([{"days":[7],"time":"12:00","comfort":23}],[{"days":[2],"time":"12:00","eco":24}]):
            with self.assertRaises(ValueError):
                validate_curve(self.o,{"weekly_adjustments":rules})
