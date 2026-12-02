"""Constants for Thermal Rhythm."""
DOMAIN = "thermal_rhythm"
CONF_CLIMATE = "climate_entity"
CONF_REFERENCE_C = "reference_temperature_c"
DEFAULT_REFERENCE_C = 21.0
MODE_OBSERVE = "observe"
MODE_STANDALONE = "standalone"
DEFAULTS = {
    "control_mode": MODE_OBSERVE,
    "eco_temperature_c": 19.0,
    "daily_schedule": False,
    "comfort_start": "06:00:00",
    "comfort_end": "22:00:00",
    "presence_entities": [],
    "window_entities": [],
    "profile": "auto",
    "rhythm_enabled": False,
    "sleep_temperature_c": 20.0,
    "wake_time": "07:00:00",
    "bed_time": "23:00:00",
    "rise_minutes": 90,
    "fall_minutes": 120,
    "pet_guard": False,
    "protected_min_c": 19.5,
    "protected_max_c": 27.0,
    "sensor_max_age_minutes": 120,
    "temperature_notifications": False,
    "thermal_window_detection": False,
    "window_drop_c": 0.8,
    "window_period_minutes": 10,
    "window_outdoor_gap_c": 5.0,
    "window_max_minutes": 30,
    "outdoor_max_age_minutes": 120,
}
OPTIONAL_ENTITIES = ("schedule_entity", "season_entity", "hold_entity", "wake_entity", "bed_entity", "room_temperature_entity", "outdoor_temperature_entity", "cooling_peer_entity")
