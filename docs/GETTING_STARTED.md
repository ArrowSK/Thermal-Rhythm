# Getting started

This guide explains installation, setup and verification. Start in Observe mode and verify the integration with your own equipment before enabling automatic control.

## 1. Prepare

You need a supported Home Assistant installation (2026.11 or later), an existing climate entity and access to the administrator account. For simple heating-only recommendations no external helpers are mandatory. A reliable independent room-temperature sensor is required for protection and coordinated operation. Check device reporting intervals, native safety and manual operation first.

Back up HA and record existing automations, settings, dashboards and device integrations. Do not remove them. If migrating AHC, read the [migration guide](MIGRATION_GUIDE.md).

## 2. Install and set up

Open HACS and search for **Thermal Rhythm** under integrations. Select **Download**, then restart Home Assistant. The integration is in the default HACS catalog. You can skip the custom repository setup.

In Settings → Devices & services, add Thermal Rhythm. Choose the existing climate entity and Comfort temperature; then select equipment type, any independent sensors, and optional household presence and Pet Guard. The wizard creates an Observe entry. It sends no equipment commands. Keep your existing controller active while comparing recommendations.

**Have a boiler?** If the thermostat can vary boiler output and you have a separate room sensor, select **Use gentle heating for a modulating boiler**. If you are unsure, leave it off. You can enable it later under **Start here — essentials**. [Check your connection](BOILER.md).

The daily schedule editor displays temperatures in the unit configured in Home Assistant and stores them internally in Celsius. Integration setup and advanced options currently use Celsius even when Home Assistant displays Fahrenheit; check the unit labels when entering those values.

The first selection, **Main thermostat, boiler or climate device**, is the primary device for this zone. To monitor a different boiler with its own temperature and schedule, add another Thermal Rhythm integration entry and choose that boiler. A separate zone must not control equipment already owned by another zone. Shared equipment and grouped devices have additional topology and verification requirements; see [shared heating](SHARED_HEATING.md). To replace a zone's main device, open its integration settings and choose **Change the main thermostat or boiler** while monitoring. The zone and entity IDs are retained, but the prior device increment and equipment confirmations are cleared for review.

Example, not a universal recommendation: heating-only, Comfort 22 °C, Eco 19 °C, Sleep 20 °C, wake 07:00, bed 23:00. Enable the daily rhythm if you want gradual transitions. The default ramp durations are 90 minutes before waking and 120 minutes before bedtime. Start with fixed times; add external time helpers only after the simple configuration is understood.

## 3. Check what would happen

Open the Thermal Rhythm administrator panel, select the zone and check its recommendation, reason, equipment health and independent temperature. Use the curve editor to preview a typical day. The preview is a base schedule, not a weather forecast or complete simulation of current occupancy and equipment behaviour.

Choose Create / open Climate Control dashboard. This creates a native dashboard using existing entity IDs. It does not replace your other dashboards. The integration can refresh views it recognizes as generated and unmodified; customized views are preserved and may need a manual review when zones or entities change.

## Removing a zone

Remove the zone's Thermal Rhythm entry from **Settings → Devices & services**. The integration removes that zone's own saved manual-hold, maintenance and incident state; other zones' state is retained. Home Assistant manages the zone's entities and Recorder history. The integration does not delete your climate devices, external automations, the Climate Control dashboard or shared dashboard resources. Review those separately if you no longer need them, because they may contain your customizations.

## 4. Optional features, one at a time

In the integration's options, choose a focused section. Use Comfort & daily rhythm for temperature settings and verified manual holds; Household & presence for people; Protection & ventilation for Pet Guard and windows; Intelligent notifications for existing destinations. The settings guide explains the remaining advanced sections.

Start without backup heating, native valve commands, cooling coordination or fan automation unless you have verified the additional equipment requirements. Enable optional activation thresholds only if you need restrictions separate from ordinary temperature targets. Select private notification destinations first, then optionally assign individual alert preferences and combine related noncritical alerts. A sensor state or successful service call alone is not proof of safe physical operation.

## 5. Enable automatic control after verification

Compare recommendations against a full representative day and relevant away/sleep/window cases. Verify temperature changes at the appliance. Resolve competing writers, keep an export for rollback, and check the independent fallback. Select Standalone only if it is appropriate. For ordinary setpoint-only heating the thermostat must already be in heat mode. Verified coordinated heating demand uses the existing safe changeover and activity checks. Confirm that the global switch is enabled and explicitly arm the zone. Check the first command and its feedback. If something is wrong, pause; inspect the native equipment and follow the migration rollback procedure.

Compatibility mode keeps the existing controller and requires its verified target interface instead. Do not turn off a controller that you intend to retain in Compatibility. See [compatibility](COMPATIBILITY.md).

Changes made through the integration settings reload the zone disarmed. Validated schedule edits in the dashboard can be saved without reloading a settled zone; an operation in progress may require you to wait. Do not assume settings, master ON or restart will resume automatic control. The optional clean-restart and stationary fixed-backup recovery policies require separate authorization and revalidation. Stop owned fans and confirm they are off before reload or upgrade.
