# AHC 5.5.10 migration inventory

Pinned source: [Blueprint at ae5100c30d80825524650cbc80579c63da058ba8](https://github.com/panhans/HomeAssistant/blob/ae5100c30d80825524650cbc80579c63da058ba8/blueprints/automation/panhans/advanced_heating_control.yaml). 85 input keys. This is an input-level audit, not a claim of behavioral parity. Supported mapping means eligible for Observe-only import; partial mappings require manual review; review-required settings are not automatically transferred. Upstream defaults omitted by the user are not imported. No original Blueprint code is copied.

| Upstream input | Migration status | Thermal Rhythm option / note |
|---|---|---|
| `input_trvs` | review_required | Selected climate retained; additional devices need review. |
| `input_temperature_sensor` | supported_mapping | `room_temperature_entity` — Supported input mapping; review policy and protection differences. |
| `input_temperature_comfort_static` | supported_mapping | `reference_temperature_c` — Supported input mapping; review policy and protection differences. |
| `input_temperature_comfort_static_entity` | review_required | Dynamic fallback chain not imported; unknown input suspends. |
| `input_temperature_comfort` | supported_mapping | `comfort_temperature_entity` — Supported input mapping; review policy and protection differences. |
| `input_hvac_mode_comfort` | review_required | Review explicit equipment ownership and HVAC modes. |
| `input_temperature_eco_static` | supported_mapping | `eco_temperature_c` — Supported input mapping; review policy and protection differences. |
| `input_temperature_eco_static_entity` | review_required | Dynamic fallback chain not imported; unknown input suspends. |
| `input_temperature_eco` | supported_mapping | `eco_temperature_entity` — Supported input mapping; review policy and protection differences. |
| `input_hvac_mode_eco` | review_required | Review explicit equipment ownership and HVAC modes. |
| `input_schedulers` | partial_mapping | `schedule_entities` — Related implementation exists; semantics differ, requires review. |
| `input_scheduler_selector` | supported_mapping | `schedule_selector_entity` — Supported input mapping; review policy and protection differences. |
| `input_persons` | partial_mapping | `presence_entities` — Related implementation exists; semantics differ, requires review. |
| `input_people_entering_home_duration` | partial_mapping | `presence_on_seconds` — Related implementation exists; semantics differ, requires review. |
| `input_people_leaving_home_duration` | partial_mapping | `presence_off_seconds` — Related implementation exists; semantics differ, requires review. |
| `input_mode_guest` | supported_mapping | `guest_entity` — Supported input mapping; review policy and protection differences. |
| `input_proximity` | review_required | Select explicit distance and direction sensors instead of a device ID. |
| `input_proximity_duration` | review_required | Review timing with explicit proximity sensors. |
| `input_proximity_distance` | review_required | Review distance units with explicit proximity sensors. |
| `input_presence_sensor` | partial_mapping | `room_presence_entities` — Related implementation exists; semantics differ, requires review. |
| `input_scheduler_presence` | partial_mapping | `room_presence_schedule` — Related implementation exists; semantics differ, requires review. |
| `input_presence_reaction_on_time` | review_required | No automatic equivalent; review before migration. |
| `input_presence_reaction_off_time` | review_required | No automatic equivalent; review before migration. |
| `input_adjustments` | review_required | Per-day/time modifiers not yet implemented. |
| `input_sync_adjustments_with_entities` | review_required | No automatic helper synchronization. |
| `input_force_max_temperature` | review_required | No direct force-max valve operation. |
| `input_force_eco_temperature` | supported_mapping | `force_eco_entities` — Supported input mapping; review policy and protection differences. |
| `input_mode_party` | partial_mapping | `party_entities` — Related implementation exists; semantics differ, requires review. |
| `input_temperature_party` | partial_mapping | `party_temperature_entity` — Related implementation exists; semantics differ, requires review. |
| `input_party_legacy_restore` | review_required | Normal policy resumes after party. |
| `input_min_instead_of_off` | review_required | Protected setpoint or confirmed shutdown semantics differ. |
| `input_fahrenheit` | review_required | Static temperatures converted; HA units used at runtime. |
| `input_reset_temperature` | review_required | No automatic resetting of external helpers. |
| `input_off_if_above_room_temperature` | review_required | No automatic equivalent; review before migration. |
| `input_off_if_nobody_home` | review_required | No automatic equivalent; review before migration. |
| `input_off_if_nobody_home_and_window_open_temp` | review_required | No automatic equivalent; review before migration. |
| `input_ui_change` | review_required | Manual setpoint change disarms control. |
| `input_physical_change` | review_required | Manual setpoint change disarms control. |
| `input_away_offset` | partial_mapping | `away_offset_c` — Related implementation exists; semantics differ, requires review. |
| `input_away_scheduler_mode` | review_required | No automatic equivalent; review before migration. |
| `input_away_presence_mode` | review_required | No automatic equivalent; review before migration. |
| `input_away_presence_ignor_people` | review_required | No automatic equivalent; review before migration. |
| `input_windows` | supported_mapping | `window_entities` — Supported input mapping; review policy and protection differences. |
| `input_windows_reaction_time_open` | supported_mapping | `window_on_seconds` — Supported input mapping; review policy and protection differences. |
| `input_windows_reaction_time_close` | supported_mapping | `window_off_seconds` — Supported input mapping; review policy and protection differences. |
| `input_window_open_temperature` | review_required | Zero/off semantics not imported; protected Eco default. |
| `input_window_open_temperature_number` | partial_mapping | `window_temperature_entity` — Related implementation exists; semantics differ, requires review. |
| `input_window_legacy_restore` | review_required | Normal policy recalculated. |
| `input_is_calibration_enabled` | review_required | Device-specific control deferred; use external verified controller. |
| `input_calibration_key_word` | review_required | Device-specific control deferred; use external verified controller. |
| `input_calibration_timeout` | review_required | Device-specific control deferred; use external verified controller. |
| `input_calibration_delta` | review_required | Device-specific control deferred; use external verified controller. |
| `input_calibration_step_size` | review_required | Device-specific control deferred; use external verified controller. |
| `input_calibration_generic` | review_required | Device-specific control deferred; use external verified controller. |
| `input_generic_calibration_offset` | review_required | Device-specific control deferred; use external verified controller. |
| `input_aggressive_mode_range` | partial_mapping | `responsive_threshold_c` — Related implementation exists; semantics differ, requires review. |
| `input_aggressive_mode_offset` | partial_mapping | `responsive_offset_c` — Related implementation exists; semantics differ, requires review. |
| `input_aggressive_mode_calibration` | review_required | Device-specific control deferred; use external verified controller. |
| `input_frost_protection_temp` | partial_mapping | `frost_temperature_c` — Related implementation exists; semantics differ, requires review. |
| `input_frost_protection_duration` | partial_mapping | `frost_after_hours` — Related implementation exists; semantics differ, requires review. |
| `input_liming_protection` | review_required | Device-specific control deferred; use external verified controller. |
| `input_liming_protection_day` | review_required | Device-specific control deferred; use external verified controller. |
| `input_liming_protection_time` | review_required | Device-specific control deferred; use external verified controller. |
| `input_liming_protection_duration` | review_required | Device-specific control deferred; use external verified controller. |
| `input_liming_in_winter` | review_required | Device-specific control deferred; use external verified controller. |
| `input_mode_winter` | supported_mapping | `season_entity` — Supported input mapping; review policy and protection differences. |
| `input_invert_winter_mode_value` | supported_mapping | `season_invert` — Supported input mapping; review policy and protection differences. |
| `input_mode_outside_temperature` | partial_mapping | `outdoor_temperature_entity` — Related implementation exists; semantics differ, requires review. |
| `input_mode_outside_temperature_threshold` | review_required | Outdoor preference differs from hard enable threshold. |
| `input_fallback_outside_temperature_unavailable` | review_required | Unknown outdoor state suspends automatic coordinated demand. |
| `input_temperature_off` | review_required | No automatic equivalent; review before migration. |
| `input_mode_room_temperature` | review_required | No automatic equivalent; review before migration. |
| `input_mode_room_temperature_threshold` | review_required | No automatic equivalent; review before migration. |
| `input_valve_positioning_mode` | review_required | Device-specific control deferred; use external verified controller. |
| `input_fully_open_difference` | review_required | Device-specific control deferred; use external verified controller. |
| `input_valve_positioning_step_size` | review_required | Device-specific control deferred; use external verified controller. |
| `input_valve_positioning_max_opening` | review_required | Device-specific control deferred; use external verified controller. |
| `input_valve_positioning_timeout` | review_required | Device-specific control deferred; use external verified controller. |
| `input_valve_opening_keyword` | review_required | Device-specific control deferred; use external verified controller. |
| `input_action_call_delay` | review_required | No automatic equivalent; review before migration. |
| `input_startup_delay` | review_required | No automatic equivalent; review before migration. |
| `input_custom_action` | review_required | Imported arbitrary actions never executed. |
| `input_custom_condition` | review_required | Use a reviewed external gate. |
| `input_custom_condition_calibration` | review_required | No imported arbitrary conditions. |
| `input_log_level` | review_required | Use native HA logger. |
