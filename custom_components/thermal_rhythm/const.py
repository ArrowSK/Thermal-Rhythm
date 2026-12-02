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
}
OPTIONAL_ENTITIES = ("schedule_entity", "season_entity", "hold_entity")
