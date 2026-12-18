# Settings guide

All settings are listed below by their integration options section. The labels follow the English UI. Defaults are the built-in values, not recommended values for every home; initial setup may adjust them. Optional entity fields start unset. Times are local, temperatures internally °C. Changes reload the zone disarmed. For the household workflow see [Everyday user guide](USER_GUIDE.md).

## Intelligent notifications

Start with no destinations or Warning (Balanced). Select only private, existing destinations. Critical alerts bypass quiet hours; delivery is not guaranteed.

| Setting | Initial value |
|---|---|
| Companion App notification devices | None |
| Existing Telegram notify entities | None |
| Companion minimum severity (off / critical / warning / advisory) | warning |
| Telegram minimum severity | warning |
| Recipients: no notifications | None |
| Recipients: Essential (critical only) | None |
| Recipients: Balanced (warnings and critical) | None |
| Recipients: Detailed (all incidents) | None |

Recipient preferences override the channel default for selected destinations only. Leave a recipient out of these four groups to use the channel default. Assign each recipient to at most one group. Remove its override when deselecting a destination.
| Defer noncritical alerts during quiet hours | On |
| Quiet hours start | 22:00:00 |
| Quiet hours end | 07:00:00 |
| Send recovery after a reported incident | On |
| Optional daily summary at 08:00 | Off |
| Combine matching noncritical alerts and daily summaries across rooms | Off |
| Protected temperature breach confirmation (seconds) | 120 |
| Missing protection sensor confirmation (seconds) | 300 |
| Stable recovery confirmation (seconds) | 300 |

## Equipment & operating mode

Select the operating mode and equipment. Observe never writes. Verification checkboxes are factual confirmations, not shortcuts; confirm the real equipment before enabling them.

| Setting | Initial value |
|---|---|
| Use gentle heating for a modulating boiler | Off. [Check your thermostat connection](BOILER.md) first. |
| Use verified heating demand to switch heat on and off | Off |
| Heating standby behaviour | Switch off when satisfied |
| Cooling standby behaviour | Switch off when satisfied |
| Minimum startup grace before arming (seconds) | 0 |
| Resume previously armed climate after an HA restart | Off |
| Allow heating-only recovery without verified cooling shutdown | Off |
| Allow reported-state emergency cooling recovery | Off |
| Allow ordinary reported-state cooling recovery (IR) | Off by default. Use only for a verified absolute-command, separate assumed-state cooler with native compressor protection and acceptable undetected overlap. Restores ordinary seasonal cooling and Pet Guard without treating software state as physical feedback. |
| Resume heating after a reported AC OFF (IR) | Off by default. Only for a separate, absolute-command IR AC with native compressor protection where undetected overlap is safe. A fresh reported OFF can be wrong. After a heating-only conflict, wait at least five minutes and respect longer changeover and compressor-off delays. A restart or missing AC state requires manual review. Does not grant cooling control. |
| Control mode | Observe |
| Equipment configuration (heating / cooling / combined / reversible) | heating |
| Primary thermostat temperature step (°C) | Not set; enter a verified value only when the device does not report it. |
| Additional space-heating devices in this shared scope | None |
| Additional cooling devices in this shared scope | None |
| Independent room temperature sensor (optional) | Not selected |
| Backup room temperature sensor (optional) | Not selected; choose a different sensor in the same space and verify its readings |
| Outdoor temperature sensor (optional) | Not selected |
| Paired cooling climate entity — heating write interlock (optional) | Not selected |
| I verified that switching these climate entities off stops only space heating, not domestic hot water or required protections | Off |
| Independent heating activity sensor (on = active) | Not selected |
| Independent cooling activity sensor (on = active) | Not selected |
| I reviewed discovered and indirect external dependencies; no competing writer | Off |
| I reviewed the import warnings, unresolved differences and external dependencies | Off |
| Existing controller (generic / AHC / Better Thermostat / Versatile Thermostat) | generic |
| External controller transport (dedicated helper / verified virtual climate) | helper |
| I verified the external controller is sole equipment writer, consumes this dedicated target in all relevant modes and enforces protection independently | Off |
| Dedicated output input_number (same temperature unit as HA) | Not selected |
| Legacy AHC automation | Not selected |
| Physical climate entities owned by the virtual thermostat (reserved, never written directly) | None |

## Comfort & daily rhythm

Choose ordinary temperature targets and schedule. Heating Eco is normally lower; cooling Eco higher. Manual holds are opt-in. The visual editor is available in Observe.

| Setting | Initial value |
|---|---|
| Comfort temperature (°C) | 21 °C (setup selection) |
| Eco temperature (°C) | 19.0 |
| Sleep temperature (°C) | 20.0 |
| Cooling comfort (°C) | 25.0 |
| Cooling sleep (°C) | 23.0 |
| Cooling Eco (°C) | 28.0 |
| Temperature profile | auto |
| Use smooth daily rhythm (replaces daily comfort period) | Off |
| Default wake-up time | 07:00:00 |
| Default bedtime | 23:00:00 |
| Minutes to warm up before waking | 90 |
| Minutes to lower temperature before bedtime | 120 |
| Wake-up alarm or time helper (optional) | Not selected |
| Dynamic bedtime input_datetime (optional) | Not selected |
| Use daily comfort period | Off |
| Comfort starts | 06:00:00 |
| Comfort ends | 22:00:00 |
| External comfort schedule (optional) | Not selected |
| Multiple comfort schedules | None |
| Schedule selector | Not selected |
| Weekly adjustments (JSON rules, days 0=Monday to 6=Sunday; time, comfort and/or eco; optional) | No rules |
| Accept temporary manual thermostat changes | Off |
| I verified the selected thermostat reports deliberate setpoint changes reliably and competing writers are disabled | Off |
| When a temporary temperature hold ends | duration_or_bed |
| Maximum temporary hold duration (minutes) | 180 |
| Gradual return to the schedule (minutes; 0 = immediate) | 30 |
| Nightly reset local time | 00:00:00 |
| Cancel temporary hold when everyone leaves | On |

## Household & presence

Use people or trackers to establish household presence. Room presence and proximity are optional; unknown presence is not confirmed home. Guests, party and force inputs use existing HA helpers. If using proximity for two people, select a distance sensor and its matching direction sensor for each person. Configure the approach and clear delays separately; an unavailable sensor is not treated as a confirmed approach. Review these settings against the previous controller before enabling automatic control.

| Setting | Initial value |
|---|---|
| Stop automatic demand when everyone is away (protection takes precedence) | Off |
| Household presence | None |
| Room presence sensors | None |
| Room presence schedule | Not selected |
| Guest presence | Not selected |
| Party/Boost timers or switches | None |
| Party heating temperature (°C) | 22.0 |
| Dynamic party temperature | Not selected |
| Force Eco switches | None |
| Force elevated heating target input (optional) | Not selected |
| Maximum requested heating target (°C), still protected | 25.0 |
| Household arrival delay (seconds) | 0 |
| Household departure delay (seconds) | 0 |
| Room presence activation delay (seconds) | 0 |
| Room absence delay (seconds) | 0 |
| Proximity distance sensor | Not selected |
| Second proximity distance sensor | Optional distance sensor for another person. |
| Second proximity direction sensor | Direction sensor for the same person as the second distance sensor. |
| Proximity direction sensor | Not selected |
| Approach confirmation delay (seconds) | 0 |
| Approach clear delay (seconds) | 0 |
| Approach distance (km) | 2.0 |
| Scheduled away setback offset (°C) | 0.0 |
| Apply offset during scheduled household absence | On |
| Apply offset during room absence | Off |
| Allow room-away offset even when nobody is home | Off |

## Protection & ventilation

Use a reliable independent temperature sensor. Bounds constrain automatic targets; actual temperature may breach them. Window sensors and optional thermal inference influence demand.

| Setting | Initial value |
|---|---|
| Open-window behaviour (default / reduced target / verified shutdown) | default |
| Fixed open-window heating target (0 = use Eco) | 0 |
| Pet Guard — enforce protected setpoint range | Off |
| Ignore seasonal restrictions for Pet Guard | Off |
| Protected minimum (°C) | 19.5 |
| Protected maximum (°C) | 27.0 |
| Maximum sensor age (minutes) | 120 |
| Show Home Assistant temperature notifications | Off |
| Open-window sensors | None |
| Window opening delay (seconds) | 0 |
| Window closing delay (seconds) | 0 |
| Dynamic window setback temperature | Not selected |
| Infer ventilation from temperature changes (optional) | Off |
| Minimum indoor temperature drop (°C) | 0.8 |
| Temperature drop observation period (minutes) | 10 |
| Minimum indoor/outdoor temperature difference (°C) | 5.0 |
| Maximum inferred ventilation duration (minutes) | 30 |
| Room frost-protection target (°C) | 5.0 |
| Always protect against a cold room (frost) | Off |
| Hours away before frost target (0 = disabled) | 0 |
| Suspend automatic control (optional) | Not selected |
| Reviewed external condition (on = enable) | Not selected |
| Heating season enabled (optional) | Not selected |
| Invert seasonal enable signal | Off |

## Climate coordination & device profiles

For coordinated cooling/heating, verify independent activity feedback, safe shutdown and manufacturer compressor timings. Outdoor preference does not replace indoor demand.

| Setting | Initial value |
|---|---|
| Season policy (auto / heating / cooling / year-round) | auto |
| Optional activation thresholds (coordinated control only) | Off |
| Outdoor activation threshold (°C) | 15 |
| Room activation threshold (°C) | 18 |
| If outdoor data is missing, use indoor demand in an explicit season | Off |
| Season control: use the existing Winter Mode helper, or ignore it | legacy |
| Outdoor heating preference below (°C) | 15.0 |
| Outdoor cooling preference above (°C) | 22.0 |
| Maximum outdoor sensor age (minutes) | 120 |
| Minimum separation between heating and cooling (°C) | 2.0 |
| Indoor demand tolerance (°C) | 0.3 |
| Additional opposite-season tolerance (°C) | 0.5 |
| Minimum all-off changeover time (minutes) | 5 |
| Minimum compressor off time (minutes) | 5 |
| Minimum cooling run time (minutes) | 3 |
| Maximum activity report age (minutes) | 10 |
| Maximum time waiting for physical shutdown confirmation (minutes) | 15 |
| Cooling device for optional profile | Not selected |
| Native preset name (optional) | Not selected |
| Native fan mode (optional) | Not selected |
| Native swing mode (optional) | Not selected |
| Existing discrete device-profile script (optional) | Not selected |
| Reapply verified idempotent script after target changes | Off |
| I verified the script does not toggle power, HVAC mode or target, and only affects the selected device | Off |

## Equipment resilience

Notify-only is default. Any active backup requires approved unattended equipment, independent physical transfer evidence and verified native safety; no raw heater relay.

| Setting | Initial value |
|---|---|
| Backup policy (notify only / manual approval / automatic) | notify |
| Secondary heating climate entity | Not selected |
| Shared boiler: additional room thermostats (read only) | None |
| I verified independent local room regulation, safe boiler heat requests and hydraulic protection | Off |
| Secondary cooling climate entity | Not selected |
| Essential backup heating temperature (°C) | 19.5 |
| Essential backup cooling temperature (°C) | 27.0 |
| I verified backup heating is fixed or manufacturer-approved for unattended use; not a portable space heater | Off |
| I verified backup cooling is approved for unattended operation | Off |
| I verified an independent hardware interlock isolates primaries or backups and prevents uncontrolled simultaneous loads | Off |
| Use the same air conditioner for cooling and emergency heating | Off by default. Requires independent cooling and backup-heating feedback and exclusive control. |
| I verified the boiler and backup heater can safely operate together on this electrical installation | Confirm combined equipment and circuit capacity before enabling parallel heating. |
| I accept that an infrared backup command may not reach the device or confirm its actual mode | Explicit opt-in for emergency-only IR backup; commands and temperature evidence do not confirm physical operation. |
| Use a fixed heat-only backup with reported state | Off |
| Independent backup heating activity (on = active) | Not selected |
| Optional warm-air temperature sensor (diagnostic only) | Not selected; indication only, not proof of operation or shutdown |
| Warm-air indication threshold above room (°C) | 3 °C example; validate for the installation |
| Independent backup cooling activity (on = active) | Not selected |
| Primary heating fault/lockout (on = fault) | Not selected |
| Primary cooling fault (on = fault) | Not selected |
| Backup heating fault (on = fault) | Not selected |
| Backup cooling fault (on = fault) | Not selected |
| Independent mains available (on = available) | Not selected |
| Hardware transfer proof (on = primary isolated/backup permitted; off = backup isolated/primary permitted) | Not selected |
| Independent verified primary recovery and safe standby (on = verified) | Not selected |
| Unavailable equipment fault grace (minutes) | 5 |
| Maximum demand without activity (minutes) | 15 |
| Use reported equipment states without independent activity sensors | Off |
| Boiler unavailable before fixed backup (minutes) | 15 |
| Temperature recovery / verified failback observation (minutes) | 30 |
| Power restoration grace (minutes) | 5 |
| Native HA equipment health notifications | On |

## Air circulation

Optional ordinary fans only, off by default. Never use a fan heater. Confirm reliable on/off feedback and native safety; software timers cannot guarantee shutdown.

| Setting | Initial value |
|---|---|
| Existing circulation-only fan entities | None |
| Air circulation mode | off |
| I verified these are safe circulation-only fans with reliable explicit on/off commands and native unattended safety | Off |
| Allow unoccupied HVAC-follow or temperature balancing | Off |
| Respect quiet hours | On |
| Quiet hours start | 22:00:00 |
| Quiet hours end | 07:00:00 |
| Comfort fan activation temperature (°C) | 25.0 |
| Temperature balancing threshold (°C) | 2.0 |
| Circulation hysteresis (°C) | 0.5 |
| Maximum continuous automatic run (minutes) | 30 |
| Second independent temperature sensor | Not selected |

## Advanced thermostat settings

Leave disabled for ordinary homes. Native valve, calibration and maintenance require explicit hardware verification. Only configure supported combinations.

| Setting | Initial value |
|---|---|
| Optional independent calibration enable helper | Not selected |
| Use configured static/fallback temperature if dynamic input is unavailable | Off |
| Dynamic heating Comfort temperature | Not selected |
| Dynamic heating Eco temperature | Not selected |
| Fallback Comfort temperature source | Not selected |
| Fallback Eco temperature source | Not selected |
| Responsive heating setpoint offset (0 = disabled) | 0.0 |
| Responsive heating deficit threshold (°C) | 1.0 |
| Thermostat calibration (off / generic target compensation / native offset) | off |
| Native TRV offset number entity (°C or K difference) | Not selected |
| I verified the native offset belongs to this TRV, sign, units, corrected temperature reporting and native safety | Off |
| Offset sign (1 = increases reported temperature, -1 = decreases) | 1 |
| Maximum absolute calibration offset (°C) | 3.0 |
| Minimum temperature error (°C) | 0.5 |
| Minimum calibration interval (minutes) | 15 |
| Advisory valve curve (off / linear / optimistic / pessimistic) | off |
| Temperature deficit for maximum valve recommendation (°C) | 3.0 |
| Maximum recommended valve opening (%) | 100 |
| Valve recommendation step (%) | 5 |
| Enable native valve positioning (experimental, off by default) | Off |
| I verified the native actuator accepts percentage requests, retains local thermostat and safety authority, and has an independent fallback on communication failure | Off |
| Native valve request number entity (%) | Not selected |
| Minimum valve command interval (minutes) | 5 |
| Weekly valve maintenance reminder (no actuation) | Off |
| Enable scheduled native valve exercise (experimental) | Off |
| I verified this button is a documented self-terminating valve exercise, not a reset, and cannot bypass local protection or activate the boiler | Off |
| Manufacturer-native valve exercise button | Not selected |
| Maintenance weekday (0 Monday – 6 Sunday) | 0 |
| Maintenance reminder time | 12:00:00 |
| Maximum expected native exercise duration / command quiet period (minutes) | 5 |

## Further details

See the [technical reference index](TECHNICAL_INDEX.md) for exact prerequisites and behaviour of advanced settings. Do not enable verification flags until you have independently confirmed their claims. Some features are intentionally incompatible with each other. Unknown or invalid inputs may disarm control; review the reported reason rather than bypassing safeguards.
