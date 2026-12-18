# Living with Thermal Rhythm

This is the guide for people who live in the home, not people who maintain Home Assistant. An administrator should set up and verify the equipment before enabling automatic control.

## What to open

Open **Climate Control** in the Home Assistant sidebar or Companion App. The administrator creates this dashboard once.

- **Overview:** a prominent thermostat card with the effective comfort target, room reading, climate status, and guarded temperature adjustments.
- **History:** measured and recommended temperatures over the last 24 hours, when Recorder has history.
- **Health:** equipment problems and alerts. Acknowledge a problem to stop repeated reminders; snooze temporarily postpones noncritical reminders.
- **Equipment:** the same everyday thermostat card, followed by separate native appliance controls. Use the native controls only when you intend to change the appliance itself.

**Configuration** is an administrator-only dashboard tab containing the Thermal Rhythm configuration panel, schedule editor, diagnostics and the link to integration settings. The administrator creates the dashboard once from the Thermal Rhythm panel. On Home Assistant startup, the integration refreshes its generated views in place. Views you edit in Lovelace and any extra tabs stay as you configured them. The old sidebar entry is hidden only after the combined configuration tab and bundled resource are verified. The direct administrator panel URL remains available.

For a shorter setup, open **All integration settings**, select the zone's configuration and choose **Start here — essentials**. Choose the equipment and sensors, comfort temperatures, household presence and optional pet limits. Other settings remain under **More settings**. Saving reloads the zone and may pause automatic control; it does not arm equipment.

An administrator can optionally select a **Backup room temperature sensor** in the same room. Thermal Rhythm prefers the primary sensor and uses the backup if the primary is unavailable or its last report is too old. The dashboard identifies when the backup is in use, and the configured incident system can warn about it. When both readings are unavailable or stale, the room temperature is unknown and protected control is suspended. Verify both sensors' placement, units, accuracy and reporting intervals; a plausible but incorrect reading is not automatically detected, and sensors sharing the same hub can fail together.

The Overview displays the operating mode separately from its permission and equipment status. **Monitoring only** sends no equipment commands. **Emergency backup only** monitors for backup conditions and does not run the normal heating schedule. **Direct control** shows whether automatic equipment control is actually active. **Existing controller** assigns equipment to the configured external controller; check that controller is available. The global permission switch does not itself arm a zone or prove an appliance is running. In emergency-only mode, the backup permission card explicitly says whether automatic backup requests are disabled, blocked, authorised or unknown. A named external controller being enabled does not prove that it is currently heating. The schedule editor labels an inactive schedule; saving that schedule does not transfer control from the existing controller.

## Choose the dashboard style

On **Overview**, open **Dashboard style** on the room card. Administrators can also change it at the top of **Configuration**.

- **Classic** follows your Home Assistant theme and keeps the familiar layout.
- **Console** uses dark instrument panels, numbered headers and cyan accents.

This preference applies to Thermal Rhythm cards in this browser, including other tabs on the same Home Assistant site. Choose separately on your phone. Native Home Assistant cards retain their own theme. If browser storage is blocked, the choice lasts until the page reloads. Changing style leaves the zone, pending safety checks and schedule edits alone.

### Read the dashboard

**Room temperature** is the sensor reading. The target below it is the requested comfort level or recommendation. With one available target and a validated reading, Console shows the difference on a scale. The centre marks the target. Left means cooler and right means warmer. The caption gives the difference even when the marker reaches the edge.

**System request** shows what Thermal Rhythm asks for. **Equipment activity** shows what each appliance reports. A thermostat may be set to heat while the burner is idle. An assumed state can be wrong, especially after using an infrared remote. Open **Appliance controls** for the device mode, setpoint and measured temperature.

During startup, **Auto on** means automatic control was requested. Wait for the checks shown on Overview. A clear temperature check on **Health** means that particular problem was not detected. It does not confirm that automatic protection or backup heat is available. If a check is unknown, review the sensor.

**History** lets you toggle individual traces above the graph. Gaps remain visible. The slider follows recorded values. Repeated schedule gap warnings list affected periods together.

### Updating an existing dashboard

Version 1.3.2 refreshes recognised stock views and uses the bundled `/thermal_rhythm/frontend-v132.js` resource. Edited views keep their existing cards, including any native tiles and permission controls. Changing styles only affects Thermal Rhythm cards. Back up the dashboard and resources before upgrading. For rollback, restore the previous integration, dashboard and resource together because 1.3.1 does not include the new summary card.

## Why does the boiler thermostat show 22.5 °C when I chose 22 °C?

With [gentle heating](BOILER.md), the room sensor can guide a small thermostat adjustment. Overview still shows the temperature you chose. Adjust that target as usual if you want a warmer or cooler room.

## Updates and saved settings

The saved schedule, curve points, selected sensors and other zone settings belong to the Home Assistant configuration entry. Installing another integration version does not intentionally reset them. After an update or restart, check the zone, its schedule and equipment. An explicitly authorized fixed-backup session may restore after a full Home Assistant restart when its safety checks pass; an integration reload disarms it. Other automatic control requires explicit rearming unless the optional clean-restart checkpoint is enabled for a supported standalone zone and all revalidation checks pass. Back up Home Assistant before updating. A future release that changes the configuration format must preserve existing settings through a tested migration; keeping a backup remains important because no update or rollback can be guaranteed under every failure condition.

## Add temperatures during the day

On Overview, open the daily schedule and select **Add schedule point**. Choose a time and heating and cooling temperatures. You can add up to 12 points alongside wake and bedtime, and drag their handles or use the arrow keys. For a continuous curve, the temperature changes smoothly between every pair of points, including across midnight; wake and sleep ramp durations do not apply. Existing schedules retain their previous behavior until you choose a continuous curve and save. Weekly heating adjustments blend in over 30 minutes from the rule time, and blend back at midnight; older timed-transition schedules keep their original weekly behavior. The shaded band shows the space between the scheduled heating and cooling targets; it is not a measured temperature or a guarantee of comfort. The graph is a preview until you save it. Points must have distinct times. Heating and cooling schedules can have different seasonal targets. In automatic seasonal operation, winter normally permits heating and summer normally permits cooling; the opposite role remains available for a breached Pet Guard limit when configured. When device-rounded targets are ordered but closer than the normal separation in a transition season, the controller selects only one role based on the room temperature and prior role, retaining the configured changeover protections. It does not silently change the targets. If rounded targets meet or cross, coordinated control suspends. Year-round operation requires the full configured separation. Presence, protection, weekly rules and configured dynamic helpers can change the actual recommendation. A validated schedule can be saved while a settled zone is active. If an equipment or recovery operation is in progress, wait for it to finish and try again.

Schedule anchors follow Home Assistant's local clock. Ramps and continuous transitions use elapsed time across daylight-saving changes. A schedule point in a skipped hour moves forward by the size of the clock change; an ambiguous time in a repeated hour uses its first occurrence. The chart marks a skipped hour as a gap and shows only the first occurrence of a repeated hour. Weekly rules on older timed schedules remain discrete.

You can select a Home Assistant date/time helper as a wake-up alarm during setup or in **Start here — essentials**. Set your usual wake-up time there and enable the smooth daily schedule. A dated helper moves the morning wake point on that date only; other days use your usual time. A time-only helper repeats every day. If a phone sends an old date when its alarm is disabled, that date does not override the usual wake time; the usual schedule still applies. Thermal Rhythm cannot tell whether an old date means an unchanged or disabled alarm. With a continuous curve, the segment leading to the wake point is recalculated from the previous point, while the other points keep their times. The editor shows the usual schedule as solid lines and the alarm-adjusted schedule as dashed lines for the selected date. Choose a weekday for the next occurrence or enter a specific date to preview a later alarm. These are schedule previews; presence, protection and other inputs can affect the actual recommendation. If the helper is unavailable or invalid, the integration stops the recommendation rather than guessing. The helper must be updated by its source; Thermal Rhythm does not read or change the phone's alarm itself.

## I feel too cold or too warm

The thermostat card on Overview and Equipment displays the effective comfort target for the eligible seasonal role, or both heating and cooling targets when both are eligible. The appliance standby setpoint is separate: for example, a 22 °C comfort target can coexist with a 19.5 °C protected standby setpoint. The adjustment buttons use guarded temporary-target entities and the supported device increment; they remain unavailable while monitoring or when the corresponding control is not eligible. Use the card to request a temporary heating or cooling target in a supported, verified, armed zone. The next configured schedule point shows the base schedule temperature where it can be calculated, not a forecast of the actual equipment target. These request a temperature, not an appliance mode. The system can wait for safe conditions before applying it. The wall thermostat can also be used if the administrator has verified it. For example, changing 22 °C to 24 °C can create a temporary hold. By default, the hold ends after three hours or at bedtime, whichever comes first, and returns gradually over 30 minutes. Adjusting it again renews the hold.

These are configurable defaults, and the feature is off until configured. Temperature controls are not available in every equipment configuration. They can become unavailable if automatic control is paused, an equipment command is awaiting confirmation, or protection is active. If the control is missing or a request is rejected, check the room status or ask the administrator. Direct equipment controls are not the same as a temporary adaptive adjustment.

Where Thermal Rhythm is not controlling the schedule, use the existing controller for everyday adjustments. The Equipment tab opens native device controls separately, with target temperature, device temperature and reported or assumed mode labelled. Review the current controller before making direct changes. Use **Resume schedule** to cancel a configured hold. It does not turn automatic control back on if it is paused.

## I want automatic control to stop

To pause one zone, turn off its **Automatic climate control** switch on Overview. To pause all rooms, expand **Whole-home control** under **Equipment activity**, select **Open global permission**, then turn off the master switch. Older customised layouts may show this switch under **Control permissions**. Your thermostat and appliances may continue at their current settings. Monitoring and configured alerts remain active.

To resume, turn the master switch on, then explicitly enable the relevant room's automatic-control switch after checking the equipment. Turning the master on alone never starts a zone. A settings change requires explicit rearming. A restart normally does too; the separately enabled clean-restart or fixed-backup recovery policies are limited exceptions. If you need physical shutdown, use the appliance's verified native controls instead.

## What the status means

| Status | Meaning |
|---|---|
| Following climate schedule | Automatic control is active. The target follows the configured rules. |
| Temporary temperature hold | A manual target is temporarily replacing the regular schedule. |
| Returning to schedule | The target is gradually returning to normal. |
| Away — saving energy / Eco | A lower heating target or configured economy policy applies. |
| Window open / Possible open window | Ventilation is influencing the target. An inferred open window is not a confirmed sensor reading. |
| Monitoring only | Recommendations are visible, but Thermal Rhythm is not controlling the equipment. |
| Automatic control paused | The global switch is off. |
| Automatic control not active | The room is not armed; check Health before trying to resume. |

The target is a requested temperature, not a promise that the room has reached it. The room can take time to warm or cool.

## Pets, travel and problems

Pet Guard can limit automatic targets and report measured temperature outside the configured range. It does not guarantee that a pet will be comfortable or safe, and it cannot repair a boiler or restore electricity. Ask the administrator to choose limits appropriate for the household and arrange local help if travelling. Do not treat example temperatures as veterinary advice.

Ordinary changes are silent. If you receive an equipment warning, open Health and check what has failed. If the temperature is unsafe or heating is unavailable, contact someone who can inspect the home. Health separates room-temperature monitoring from presence information and presents the alert consequence, next step and notification uncertainty. **Mark as seen** and **Snooze reminders for 1 hour** use the existing incident buttons; critical reminders are not silenced. Acknowledging an alert does not repair the problem. Never reset a safety lockout repeatedly or attempt to bypass it.

If Home Assistant stops working, use the native wall thermostat or appliance controls. A previously applied setting may remain in effect. Notifications also depend on Home Assistant and the delivery service being available.

### Emergency-only infrared backup heating

Emergency-only mode is a separate, explicitly armed operating mode. It leaves the primary boiler to its existing controller and claims only the selected backup climate device. Select a fixed heat pump approved for unattended use, check that the combined electrical load is appropriate, configure a room sensor and Pet Guard, and explicitly accept that IR commands and reported states may not confirm actual equipment operation. Any other automation or script that may command the same device must be reviewed and disabled or otherwise excluded before arming; the automatic reference audit is incomplete.

A boiler fault or loss of communication can produce an alert, but by itself does not start backup heat while the room remains above the protected target. When a fresh room reading remains below the protected backup target for the configured fault duration, the integration records an attempt, sends one discrete off command, waits for the configured compressor-off period, and sends one heat command if all permissions and inputs still hold. Notifications say that commands were attempted; an outlet temperature sensor can suggest warm air but does not prove that the appliance is running. The integration does not blindly repeat an attempt after a failure, reload or restart. The zone starts disarmed after restart; check the equipment and rearm manually. A failed off command, unavailable room sensor, lost ownership, storage failure or paused master prevents the next command. Room recovery does not prove that the boiler or backup has recovered, and a delivery acknowledgement does not prove notification receipt. This mode does not turn off the primary boiler. Before downgrading to a version without emergency-only mode, switch the zone back to Monitoring and retain a backup of its settings.

### Frontend update and rollback

The bundled frontend now uses `/thermal_rhythm/frontend-v121.js`; the prior module URLs remain supported by this build and managed dashboards can update their known resource in place. Customised dashboard views remain unchanged. Back up the Lovelace configuration and resources before updating. If rolling back to 1.2.0 or earlier, restore the previous dashboard and resource configuration as well as the integration version, because those builds do not define the new Health and Equipment cards or the new resource URL. If a browser still reports a custom-card configuration error, inspect the resource load and browser console before changing or recreating a dashboard. A hard refresh alone is not proof of a permanent fix.

### Compact Overview

The Overview keeps room temperature, selected operating mode, backup readiness, recommendations, active alerts, protected-temperature breaches, and available everyday controls visible. Open **More about the mode and equipment** for technical detail. The stock layout places zone permissions alongside the climate summary; custom views are preserved. The administrator schedule card shows saved anchor values, not the actual alarm-adjusted schedule or a temperature prediction. **Show graph and date preview** is read-only until **Edit schedule** is opened. Closing a disclosure keeps the draft in that card; unsaved changes and validation warnings remain visible. Cancel explicitly restores the saved settings; Save uses the existing server-side validation and ownership rules. Switching zones or refreshing the admin editor with unsaved changes asks before discarding them. A browser reload or navigating away may still discard a local draft; save intentionally before leaving. Ordinary non-admin users retain the existing guidance instead of receiving access to the administrator editor. The frontend resource now uses `/thermal_rhythm/frontend-v122.js` with earlier aliases retained. If reverting to 1.2.1, restore its resource URL as well. Browser rendering, keyboard focus, contrast and mobile layout require live testing.


### Heating and cooling standby

In **Equipment** settings, choose standby separately for heating and cooling. The default **Switch off when satisfied** preserves the previous behaviour. For a verified autonomous thermostat, **Maintain scheduled target** lets the selected appliance regulate its own temperature; **Maintain Pet Guard boundary** retains the protected minimum or maximum when ordinary demand is satisfied. Verify that your equipment retains the target and operates independently of HA before selecting either. Only one role is enabled; opposite-mode changeover still requires confirmed shutdown, existing delays and safety checks. Explicit shutdown settings, open-window handling, activation thresholds and protection requests remain in force. In transition season, both-off equipment remains off until there is demand. A lost connection can leave the last accepted setpoint, but does not guarantee room protection or automatic recovery. Review and rearm after saving the options. No standby policy is applied to the reserve heater.


### Recover after maintenance or reload

Before saving settings or restarting HA, check that the seasonal primary appliance has a suitable native mode and setpoint, with no conflicting equipment or controller. Saving settings may disarm the zone and reserve. On Overview, **Zone automatic control** opens the actual native switch (including renamed entities); the global switch alone does not arm it. A known presence qualification delay is displayed separately from unavailable recommendations. Do not repeatedly reload to clear the delay. Check the last rearm error, restore a suitable native appliance setting if required, and explicitly rearm only once the existing checks pass. The continuity notice is advisory and does not change an appliance, authorize backup or guarantee physical protection.

### Auto permission and waiting states

In supported standalone stationary-reserve zones with automatic restart recovery enabled, the zone switch stays ON while Auto is requested, even if equipment is temporarily unavailable. The card reports actual runtime readiness separately. OFF cancels permission; Auto does not bypass safety or ownership checks. If review is required, resolve the reported problem before turning the zone OFF and ON. Other equipment configurations retain their existing explicit arming behavior.

### Everyday preferences (1.2.8)

The household card now includes seasonal strategy, Pet Guard minimum and maximum, cross-season protection, the adaptive schedule toggle and room frost threshold (under More protection settings). Administrators edit a draft and select Apply changes; other users can see the saved values. Changes use the existing configuration entry, not additional helper entities. A settled authorised zone can retain its current automatic permission. Unsafe combinations, unresolved commands, active reserve operation and stale edits are rejected. Advanced settings remain available. Existing customised dashboard views are preserved; generated views remove duplicate controls. The new frontend resource is /thermal_rhythm/frontend-v128.js; earlier aliases remain available.

### Compact household card (1.2.10)

The thermostat identifies comfort, away, protection, frost and temporary targets and retains guarded temperature adjustments. Expand Season or Pet Guard to edit preferences, then Apply changes. Other settings and diagnostics remain available in the existing tabs. Routine backup authorisation and winter heating-only limitations are described in details; genuine active warnings link to Health. An inactive seasonal role does not create a missing-recommendation warning. A normal current operating assessment clears obsolete routine recovery warnings without requiring acknowledgement; actual fault clearance still follows the configured confirmation period.
