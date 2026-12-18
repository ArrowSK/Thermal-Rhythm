# Shared boiler and guarded heating demand

Shared heating is opt-in. Verify the boiler, room valves and independent safety controls before authorizing demand from multiple rooms.

## Choose a topology

Ordinary heating remains unchanged: Thermal Rhythm supplies a bounded target to a native thermostat already in heat mode. No physical mode switching is added to an existing configuration.

For independently controllable heat/off equipment, **Use verified heating demand** opts into the existing coordinator. It may stop heat when the room target is satisfied, and restart after the existing independent off confirmation and dwell. A group can contain multiple heating climate entities; the independently verified activity signal must cover all of them. The coordinator remains the sole writer.

For one shared boiler serving several independently regulated rooms, select additional **room thermostats (read only)** in Equipment settings, one independent reference-room temperature sensor and an independent physical boiler activity signal. Confirm safe space-heating off and the shared-system verification. Keep the existing local room controllers authoritative for local valves. The integration never writes to those room thermostats or opens their valves. Only the single central boiler climate entity is controlled. No second Thermal Rhythm zone may claim the same boiler.

Use a supported native heating-only topology; no mixed cooling, backup, compatibility, direct valve/calibration, native maintenance, responsive offset or automatic manual-hold feature in the shared-room scope. This restriction prevents competing sources of demand and unverified interactions. Existing separate scopes and heating-only wall-thermostat operation retain their own features.

## How room demand works

Each selected room thermostat reports its current and requested temperature and its heat/off mode. The central schedule caps the local target. A cold room with heat enabled can request heat even if the boiler reference room is comfortable. Off rooms do not initiate heat. The main reference room participates in demand. The boiler still receives only the ordinary protected central setpoint; it is not given a raw relay or flow-temperature command.

All room reports must be valid and fresh; unknown or stale evidence disarms automatic control rather than guessing. Pet Guard limits the central target and reports out-of-bounds readings from every selected room, including a room that is locally off. A room at the configured upper bound suppresses shared heat demand. A locally off room cannot be made warm by this integration; if limits conflict, arrange local assistance. Physical protection is not guaranteed. Monitoring remains active when automatic control is suspended.

Independent local regulation, hydraulic bypass/minimum flow, native boiler safety, accurate readings and a boiler interface that can actually serve a cold secondary room are mandatory. A thermostat mounted in an already warm room may refuse to fire the boiler despite a heat request; do not assume any Baxi, OpenTherm or other device will work without verification.

## Other new heating controls

- A fixed positive open-window setback can replace Eco; 0 means use Eco, not off. A configured temperature helper takes precedence. Choose verified shutdown only for coordinated equipment. Cooling is not activated during ordinary ventilation.
- Optional away shutdown requires household presence and a coordinated scope. Confirmed protected demand and configured frost-after-absence take precedence.
- Startup grace adds a delay before explicit arming, not an automatic restart. An optional independent calibration enable helper blocks calibration alone, preserving ordinary control and acknowledgement handling.

## Acceptance

Verify the native local thermostats, independent activity feedback and real hydraulic behaviour before activation. Test a warm reference room with a cold secondary room, all rooms satisfied, an off local thermostat, unknown/stale data, conflicting protection limits, master pause, restart and failed heat delivery. Use simulated equipment for fault injection. Existing dashboards are not replaced; review the room diagnostics in the native recommendation sensor attributes and administrator panel.

Real-boiler testing and manufacturer compatibility are not claimed. Observe mode alone cannot validate automatic equipment control.
