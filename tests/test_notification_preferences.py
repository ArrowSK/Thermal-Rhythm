import unittest
from custom_components.thermal_rhythm.notification_preferences import preferences

class RecipientPreferencesTests(unittest.TestCase):
    def test_selected_only_and_channel_independent(self):
        o={"incident_mobile_services":["mobile_app_one","mobile_app_two"],
           "incident_telegram_entities":["notify.group"],
           "incident_recipient_critical":["mobile:mobile_app_one"],
           "incident_recipient_off":["telegram:notify.group"]}
        self.assertEqual(preferences(o),{"mobile:mobile_app_one":"critical","telegram:notify.group":"off"})
        self.assertEqual(preferences({}),{})
        with self.assertRaises(ValueError):
            preferences({**o,"incident_recipient_warning":["mobile:mobile_app_one"]})
        with self.assertRaises(ValueError):
            preferences({**o,"incident_recipient_advisory":["mobile:mobile_app_unknown"]})
        with self.assertRaises(ValueError):
            preferences({**o,"incident_recipient_off":"telegram:notify.group"})
