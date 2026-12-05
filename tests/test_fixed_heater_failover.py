"""Fixed-heater transition policy, with no Home Assistant or device I/O."""
import unittest

from custom_components.thermal_rhythm.resilience import FixedHeaterFailover


class FixedHeaterFailoverTests(unittest.TestCase):
    def setUp(self):
        self.policy = FixedHeaterFailover()
        self.args = dict(available=False, delay=900, heater_state="off", room_c=19,
                         target_c=19.5, start_below_c=19.5, boiler_action=None, recovery_delay=300,
                         permitted=True)

    def update(self, now, **changes):
        return self.policy.update(now, **{**self.args, "room_report":now,
            "room_source":"sensor.room", **changes})

    def test_outage_and_short_recovery_reset_timer(self):
        self.assertEqual(self.update(0), "waiting_for_boiler")
        self.assertEqual(self.update(899), "waiting_for_boiler")
        self.assertEqual(self.update(900, available=True), "normal")
        self.assertEqual(self.update(901), "waiting_for_boiler")
        self.assertEqual(self.update(1800), "waiting_for_boiler")
        self.assertEqual(self.update(1801), "start_backup")

    def test_start_acknowledgement_and_heating_recovery(self):
        self.update(0)
        self.assertEqual(self.update(900), "start_backup")
        self.policy.start_pending = True
        self.assertEqual(self.update(901), "awaiting_start")
        self.assertEqual(self.update(902, heater_state="heat"), "backup_active_unconfirmed")
        self.assertEqual(self.update(903, available=True, heater_state="heat", boiler_action="idle", room_c=18), "waiting_for_recovery")
        self.assertEqual(self.update(904, available=True, heater_state="heat", boiler_action="heating", room_c=18), "waiting_for_recovery")
        self.assertEqual(self.update(905, available=True, heater_state="heat", boiler_action="heating", room_c=19.5), "waiting_for_recovery")
        self.assertEqual(self.update(1204, available=True, heater_state="heat", boiler_action="heating", room_c=19.5), "waiting_for_recovery")
        self.assertEqual(self.update(1205, available=True, heater_state="heat", boiler_action="heating", room_c=19.5), "stop_backup")
        self.policy.stop_pending = True
        self.assertEqual(self.update(1206, available=True, heater_state="heat"), "awaiting_stop")
        self.assertEqual(self.update(1207, available=True), "backup_stopped")

    def test_recovery_idle_requires_warm_room_and_stable_availability(self):
        self.policy.owned = True
        self.assertEqual(self.update(0, available=True, heater_state="heat", room_c=22), "waiting_for_recovery")
        self.assertEqual(self.update(299, available=True, heater_state="heat", room_c=22), "waiting_for_recovery")
        self.assertEqual(self.update(300, available=True, heater_state="heat", room_c=18), "waiting_for_recovery")
        self.assertEqual(self.update(301, available=True, heater_state="heat", room_c=22), "waiting_for_recovery")
        self.assertEqual(self.update(601, available=True, heater_state="heat", room_c=22), "stop_backup")

    def test_recovery_requires_new_report_from_same_source(self):
        self.policy.owned=True
        args=dict(available=True,heater_state="heat",room_c=20,boiler_action="heating",room_report=100)
        self.assertEqual(self.update(0,**args),"waiting_for_recovery")
        self.assertEqual(self.update(300,**args),"waiting_for_recovery")
        self.assertEqual(self.update(301,**{**args,"room_report":101,"room_source":"sensor.backup"}),"waiting_for_recovery")
        self.assertEqual(self.update(601,**{**args,"room_report":102,"room_source":"sensor.backup"}),"stop_backup")

    def test_outage_timer_continues_while_room_is_warm(self):
        self.assertEqual(self.update(0, room_c=22), "waiting_for_boiler")
        self.assertEqual(self.update(900, room_c=19.5), "waiting_for_cold")
        self.assertEqual(self.update(901, room_c=19.4), "start_backup")

    def test_cold_does_not_bypass_the_outage_delay(self):
        self.assertEqual(self.update(0, room_c=18), "waiting_for_boiler")
        self.assertEqual(self.update(899, room_c=18), "waiting_for_boiler")
        self.assertEqual(self.update(900, room_c=18), "start_backup")

    def test_no_blind_takeover_and_missing_sensor(self):
        self.assertEqual(self.update(0, heater_state="heat"), "heater_not_available_for_control")
        self.assertEqual(self.update(0, room_c=None), "inputs_unknown")
        self.assertEqual(self.update(0, permitted=False), "not_permitted")
        self.policy.owned = True
        self.assertEqual(self.update(1), "manual_or_external_change")

    def test_unknown_primary_does_not_count_as_a_confirmed_outage(self):
        self.assertEqual(self.update(0), "waiting_for_boiler")
        self.assertEqual(self.update(899, available=None), "inputs_unknown")
        self.assertEqual(self.update(900), "waiting_for_boiler")
        self.assertEqual(self.update(1800), "start_backup")

    def test_new_instance_does_not_claim_a_running_heater(self):
        self.assertEqual(self.update(1000, heater_state="heat"), "heater_not_available_for_control")
        self.assertFalse(self.policy.owned)


if __name__ == "__main__":
    unittest.main()
