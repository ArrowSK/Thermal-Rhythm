# AHC 5.5.10 migration inventory — v0.5.1

Pinned source: [Blueprint at ae5100c30d80825524650cbc80579c63da058ba8](https://github.com/panhans/HomeAssistant/blob/ae5100c30d80825524650cbc80579c63da058ba8/blueprints/automation/panhans/advanced_heating_control.yaml). 85 input keys. This is an input-level audit, not a claim of identical behavior. Supported mapping means eligible for Observe-only import; partial mappings require manual review; review-required settings are not automatically transferred. Upstream defaults omitted by the user are not imported. No original Blueprint code is copied.

| Upstream input | Migration status | Thermal Rhythm option / note |
|---|---|---|
| `input_trvs` | review_required | Selected climate retained; additional devices need review. |
| `input_temperature_sensor` | supported_mapping | `room_temperature_entity` — Supported input mapping; review policy and protection differences. |
| `input_temperature_comfort_static` | supported_mapping | `reference_temperature_c` — Supported input mapping; review policy and protection differences. |
| `input_temperature_comfort_static_entity` | partial_mapping | Optional Comfort fallback source is supported; enable dynamic fallback explicitly. |
| `input_temperature_comfort` | supported_mapping | `comfort_temperature_entity` — Supported input mapping; review policy and protection differences. |
| `input_hvac_mode_comfort` | review_required | Review explicit equipment ownership and HVAC modes. |
| `input_temperature_eco_static` | supported_mapping | `eco_temperature_c` — Supported input mapping; review policy and protection differences. |
| `input_temperature_eco_static_entity` | partial_mapping | Optional Eco fallback source is supported; enable dynamic fallback explicitly. |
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
| `input_presence_reaction_on_time` | supported_mapping | `room_on_seconds` — Independent room presence delay is supported. |
| `input_presence_reaction_off_time` | supported_mapping | `room_off_seconds` — Independent room absence delay is supported. |
| `input_adjustments` | partial_mapping | Declarative weekday/time temperature rules are supported; AHC-specific modifier syntax still needs conversion. |
| `input_sync_adjustments_with_entities` | review_required | No automatic helper synchronization. |
| `input_force_max_temperature` | partial_mapping | Explicit bounded Force Max temperature input is supported; native safety and Pet Guard take precedence. |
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
| `input_away_scheduler_mode` | partial_mapping | Separate schedule-away offset is supported. |
| `input_away_presence_mode` | partial_mapping | Separate room-away offset is supported. |
| `input_away_presence_ignor_people` | partial_mapping | Optional room-away offset regardless of household absence is supported. |
| `input_windows` | supported_mapping | `window_entities` — Supported input mapping; review policy and protection differences. |
| `input_windows_reaction_time_open` | supported_mapping | `window_on_seconds` — Supported input mapping; review policy and protection differences. |
| `input_windows_reaction_time_close` | supported_mapping | `window_off_seconds` — Supported input mapping; review policy and protection differences. |
| `input_window_open_temperature` | review_required | Zero/off semantics not imported; protected Eco default. |
| `input_window_open_temperature_number` | partial_mapping | `window_temperature_entity` — Related implementation exists; semantics differ, requires review. |
| `input_window_legacy_restore` | review_required | Normal policy recalculated. |
| `input_is_calibration_enabled` | partial_mapping | Generic or native calibration supported; requires explicit opt-in and device verification. |
| `input_calibration_key_word` | review_required | Select the actual native offset number entity; keyword guessing is intentionally not used. |
| `input_calibration_timeout` | partial_mapping | Configurable native calibration interval is supported; review timing semantics. |
| `input_calibration_delta` | partial_mapping | Configurable calibration error threshold is supported. |
| `input_calibration_step_size` | partial_mapping | Native number increment and bounded rounding are used rather than guessing a step. |
| `input_calibration_generic` | partial_mapping | Generic bounded target compensation is supported. |
| `input_generic_calibration_offset` | partial_mapping | Configurable maximum calibration offset is supported. |
| `input_aggressive_mode_range` | partial_mapping | `responsive_threshold_c` — Related implementation exists; semantics differ, requires review. |
| `input_aggressive_mode_offset` | partial_mapping | `responsive_offset_c` — Related implementation exists; semantics differ, requires review. |
| `input_aggressive_mode_calibration` | partial_mapping | Responsive setpoints and calibration are separate; concurrent direct auxiliary modes are restricted. |
| `input_frost_protection_temp` | partial_mapping | `frost_temperature_c` — Related implementation exists; semantics differ, requires review. |
| `input_frost_protection_duration` | partial_mapping | `frost_after_hours` — Related implementation exists; semantics differ, requires review. |
| `input_liming_protection` | partial_mapping | Weekly reminder or verified manufacturer-native exercise button; never generic forced-open heating. |
| `input_liming_protection_day` | partial_mapping | Configurable local weekday for native exercise/reminder. |
| `input_liming_protection_time` | partial_mapping | Configurable local time for native exercise/reminder. |
| `input_liming_protection_duration` | partial_mapping | Native self-terminating exercise duration must be verified; configured quiet period is supported. |
| `input_liming_in_winter` | review_required | Native exercise is restricted to armed heating mode with valid policy; off-season exercise is not automated. |
| `input_mode_winter` | supported_mapping | `season_entity` — Supported input mapping; review policy and protection differences. |
| `input_invert_winter_mode_value` | supported_mapping | `season_invert` — Supported input mapping; review policy and protection differences. |
| `input_mode_outside_temperature` | partial_mapping | `outdoor_temperature_entity` — Related implementation exists; semantics differ, requires review. |
| `input_mode_outside_temperature_threshold` | review_required | Outdoor preference differs from hard enable threshold. |
| `input_fallback_outside_temperature_unavailable` | review_required | Unknown outdoor state suspends automatic coordinated demand. |
| `input_temperature_off` | review_required | No automatic equivalent; review before migration. |
| `input_mode_room_temperature` | review_required | No automatic equivalent; review before migration. |
| `input_mode_room_temperature_threshold` | review_required | No automatic equivalent; review before migration. |
| `input_valve_positioning_mode` | partial_mapping | Regular, optimistic and pessimistic curves supported; optional verified native valve number control. |
| `input_fully_open_difference` | partial_mapping | Configurable temperature deficit for maximum valve request is supported. |
| `input_valve_positioning_step_size` | partial_mapping | Configurable recommendation step and native device-grid rounding are supported. |
| `input_valve_positioning_max_opening` | partial_mapping | Configurable bounded maximum opening is supported. |
| `input_valve_positioning_timeout` | partial_mapping | Configurable command interval is supported; acknowledgement timeout remains fixed. |
| `input_valve_opening_keyword` | review_required | Explicit manufacturer-supported percentage number required; no keyword guessing. |
| `input_action_call_delay` | review_required | No automatic equivalent; review before migration. |
| `input_startup_delay` | review_required | No automatic equivalent; review before migration. |
| `input_custom_action` | review_required | Use existing HA automations triggered by native recommendation, mode, reason or maintenance entities; arbitrary imported actions are never executed. |
| `input_custom_condition` | review_required | Use a reviewed external gate. |
| `input_custom_condition_calibration` | review_required | Use the reviewed external boolean gate; no arbitrary imported condition execution. |
| `input_log_level` | review_required | Use native HA logger. |
