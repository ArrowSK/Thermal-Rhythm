# Changelog

## 1.3.2 — Climate dashboard clarity

- Read room temperature, comfort target and system requests separately from reported appliance activity. Console shows the difference from a single available target.
- Choose Dashboard style directly on Overview. Generated Overview, Health and Equipment summaries follow Classic or Console.
- Separate whole-home permission from zone Auto and distinguish sensor checks from protection readiness. Reduce startup repetition and group matching schedule warnings.
- Improve small-screen headers, chart contrast, trace widths and legend position. Group setup help in Configuration.
- Preserve edited dashboard views, native controls, climate policy and safety checks. Back up dashboard and resources before upgrading or rolling back.

## 1.3.1 — Dashboard appearance and boiler status

- See the selected modulating boiler mode and its current status directly under the zone name.
- Choose Classic or Console under **More about the mode and equipment** on Overview or in Configuration. Each browser remembers its own choice.
- Keep existing climate controls, safety checks and dashboard customizations. Suppress duplicate rearm messages when the status already gives the same reason.

## 1.3.0 — Gentle heating for modulating boilers

- Choose gentle heating in first-time setup or **Start here — essentials**. The option is off by default. [Check your thermostat connection](docs/BOILER.md).
- Use a separate room sensor to make small, infrequent thermostat adjustments. Keep an active heating thermostat near its comfort target in combined zones.
- See why a thermostat request differs from the schedule and review reported heating periods in Configuration. No direct burner commands or new equipment permissions.

## 1.2.19 — HACS installation and documentation

- Install Thermal Rhythm directly from the default HACS catalog. No custom repository is required.
- Separate historical milestones from current setup instructions and retain equipment verification guidance.
- No changes to runtime behavior, settings or dashboards.

## 1.2.18 — Heating after manual AC use

- Show the saved AC conflict after temporary startup checks clear. Explain how to review it manually.
- Add an optional, default-off way to resume an interrupted heating-only session after a fresh IR AC OFF report and a stable wait. A restart during the wait or lost AC feedback requires manual review.
- Keep existing cooling permissions and unrelated heating controls unchanged. An IR report cannot confirm physical shutdown.

## 1.2.17 — Climate history and dashboard accessibility

- Compare recorded room temperature and recommendations over 6 hours, 24 hours, 7 days or 30 days. Inspect values by touch or keyboard and optionally show reported activity and event markers.
- Show time-weighted averages and data coverage, preserve gaps and retain the original HA chart.
- Improve spacing, reading sizes, focus visibility and mobile layouts without changing climate controls.

## 1.2.16 — Startup checks and household status

- Check the current legacy controller state before reporting a startup conflict. Allow up to 20 minutes for routine initial Auto checks. A confirmed competing controller still raises a warning.
- Consolidate startup progress and protection availability on Overview. Keep monitoring faults visible and make schedule points and routine Health details expandable.
- Preserve equipment control, restart authorization, temperature protection and existing equipment outage timers.

## 1.2.15 — Confirm equipment alerts

- Filter short communication interruptions and transient recovery estimates before opening a climate incident near a protection limit.
- Report sustained idle backup loss as a warning when the corresponding primary is healthy.
- Preserve immediate equipment diagnostics, existing temperature breach rules, emergency alerts and all control timing.

## 1.2.14 — Installation documentation

- Add HACS installation steps and update the setup and user guides for the stable release.
- Clarify that equipment-specific verification and safety limitations continue to apply.

## 1.2.13 — Schedule and temperature settings

- Allow fractional temperatures in native configuration fields.
- Save a validated schedule without reloading or disarming an active, settled zone. Keep the existing safety checks for pending operations and recovery.
- Preserve previous dashboard resource URLs for upgrades.

## 1.2.12 — Quieter household thermal diagnostics

- Assess ordinary thermal performance over at least 60 minutes using multiple distinct readings and 15-minute averages. Warn only for a sustained worsening trend with at least a 1 °C deficit, confirmed for a further 30 minutes.
- Keep slow or stable recovery in equipment diagnostics rather than opening a household alert. Preserve the existing faster assessment near Pet Guard limits and the configured failback observation interval.
- Collapse cleared noncritical incidents while recovery is confirmed; keep active and critical alerts prominent.
- Preserve existing authorization fingerprints and dashboard resources during upgrade.
- Preserve separately authorized reserve control during a live reported-cooler communication fault; keep its existing dispatch interlocks. Automatic recovery attempts no longer requeue themselves when refused, and retry on new reports or the normal evaluation interval.

## 1.2.11 — Reported-state cooling recovery

- Add a separate, disabled-by-default consent for ordinary seasonal cooling and Pet Guard with an assumed-state IR cooler. Retain the existing emergency-only option.
- Retain reported cooling state in the durable Auto journal, reconcile interrupted absolute cooler requests after the settlement window, and restore the combined scope without requiring physical IR feedback. Preserve native heating and reserve shutdown checks, ownership and compressor dwell.
- Keep an authorised fixed reserve available for later heating while cooling is active. Treat live cooling communication loss as a recoverable fault, retain Auto and retry; keep ordinary reported-state limitations in diagnostics.
- Preserve existing authorization fingerprints when the new option is disabled.

## 1.2.10 — Household experience and status consistency

- Compact horizontal thermostat controls, distinct target context and concise room/standby status.
- Collapsible seasonal and Pet Guard preferences, accessible switches and save actions only when needed. Preserve existing entities and advanced configuration.
- Keep routine standby, away, authorised reserve and winter-only recovery out of warning-heavy everyday presentation. Ignore inactive-role missing recommendations; keep real safety alerts and detailed diagnostics.
- Close obsolete routine recovery warnings when current operation and monitoring are normal, while preserving confirmation timing for genuine faults.
- Update bundled frontend resources with backward-compatible aliases.

## 1.2.9 — Autonomous native heating recovery

- Adopt fresh native heating mode and setpoint reports after restart instead of treating ordinary drift as lost authorization. Retain ownership and cooling gates, persist the reconciled baseline before dispatch, and recompute the current desired target.
- Reconcile interrupted absolute native heat commands after the acknowledgement window; never replay an unknown IR command. Retry native entity refreshes once per minute while unavailable.
- Retry changed dependency checks without discarding the saved authorization; inactive dependency changes no longer constitute active competition. Safely requalify previously blocked mismatch records where no potentially active dependencies remain.
- Refresh native heating equipment during both initial recovery and live availability loss. Warn after ten minutes of continuous recovery waiting; working heating-only recovery in winter is not itself a warning. Idle reserve readiness warnings also require sustained failure. Suppress stale incident reminders during confirmed clearance. Preserve actual temperature and physical-conflict alerts.

## 1.2.8 — Household controls and quiet recovery

- Add compact icon-based seasonal strategy, Pet Guard range, cross-season protection, adaptive schedule and room frost preferences on the household card. Use existing config entries, switches and temporary targets; create no extra entities.
- Save validated preferences in place while settled control is active. Preserve the existing permission and rebind the settled recovery record; refuse edits during unresolved or active reserve operations.
- Remove redundant stock Overview adjustment rows, retain advanced settings and user-customised views.

- Retain the recovery journal while a transient equipment or ownership mismatch settles; never dispatch until reconciliation passes.
- Treat a confirmed checkpoint mismatch as a delayed warning, not a critical incident by itself. Report prolonged waiting as a warning after startup. Preserve measured protection breaches, physical conflicts and unresolved-command safeguards.

## 1.2.7 — Everyday thermostat

- Put the effective seasonal comfort target and guarded adjustment controls first on Overview and Equipment. Keep appliance standby targets separate from comfort targets.
- Reuse the existing manual hold policy, including Resume schedule, for supported single-device heating and cooling roles. Preserve permission and equipment checks.
- Explain restart recovery status in household diagnostics; preserve custom dashboard views and legacy frontend resources.

- Separate persistent Auto permission from runtime arming in supported stationary-reserve recovery zones. Retry initial readiness and recoverable faults without requiring an operator. Preserve manual-review blocks and the existing actuator safeguards.

Controlled-testing candidate; physical installation acceptance remains separate.

## 1.2.6 — Independent primary recovery

- Persist explicitly armed primary recovery independently of an approved stationary reserve. Reconcile interrupted absolute native heating commands from fresh state, retry read-only recovery, and keep ambiguous commands disarmed.
- Retain stationary reserve authorization through temporary input failures; prevent cooling when reserve shutdown is not confirmed. Restore a narrowed heating-only scope automatically when reliable evidence and ordinary safety gates permit.
- Add a separate, disabled-by-default reported-state emergency rearm option for an approved assumed cooler after both heating sources report OFF, with normal changeover and explicit installation consent.
- Support independent seasonal comfort targets and show the ordinary heating-start threshold. Preserve native protected standby and existing ownership and safety gates.

Controlled-testing candidate. Simulated tests do not establish physical heating, outage or hot-water behaviour. Verify the installation and explicitly arm the zone before relying on recovery.

## 1.2.5 — Maintenance continuity and guided recovery

- Show remaining initial presence qualification separately from missing inputs without shortening configured delays or assuming presence.
- Display the actual zone control and latest coordinated rearm failure; global permission is not zone authorization.
- Warn before ordinary settings saves and when a disarmed standalone zone has an unsuitable reported native seasonal appliance mode or target. When season is unknown or transitional, report all-off equipment without choosing a role.
- Distinguish monitored Pet Guard limits from authorization to act and show configured stationary reserve permission in standalone operation.
- Retain previous frontend resource aliases and user dashboard edits.

Controlled-testing prerelease. This is a read-only continuity advisory and guided recovery improvement, not automatic native setpoint restoration or automatic rearming. Existing permission, safety, timing, ownership, standby and reserve policies remain unchanged. Before updating, verify a suitable native appliance mode and target and check other controllers and opposite-mode equipment. Physical operation and recovery acceptance remain necessary.

## 1.2.4 — Autonomous Climate Resilience

- Add independent, opt-in heating and cooling standby strategies for supported coordinated primary appliances: switch off when satisfied (unchanged default), maintain scheduled target, or maintain the Pet Guard boundary.
- Separate temperature-demand hysteresis from requested equipment mode. Native thermostat standby retains a target when ordinary comfort demand is satisfied, without treating enabled equipment as proof of physical activity.
- Retain seasonal restrictions, explicit shutdown and protection decisions, activation thresholds, ownership, changeover delays, compressor protection, acknowledgement and Remeha split-start logic. In transition season, standby may retain an existing permitted role but does not choose an arbitrary role from all-off.
- Preserve the separately authorised stationary reserve logic. Add configuration validation, status descriptions and settings documentation.

Controlled-testing prerelease. The implementation passed 612 automated test executions, HACS, Hassfest and security checks. Enable standby only after verifying that the primary appliance can independently regulate and retain the accepted target. Physical temperature protection during HA, communications or power failure is not guaranteed; equipment may still be off during a changeover or explicit shutdown. Review permissions and reserve authorisation after the configuration reload and explicitly rearm only when safe. See [settings guide](docs/SETTINGS_GUIDE.md) and [user guide](docs/USER_GUIDE.md).

## 1.2.3 — Remeha Home compatibility fix

- For coordinated OFF-to-heat starts on the registered Remeha Home platform, use separate native HVAC mode and temperature requests with acknowledgement at each stage.
- Retain the existing changeover delays, 60-second command interval, 90-second acknowledgement deadlines, demand recalculation, ownership and safety checks. Do not retry unacknowledged commands or treat partial starts as completed transactions.
- Preserve other platforms' existing command paths and the stationary reserve policy.

Controlled-testing prerelease. The implementation passed 600 automated test executions, HACS, Hassfest and security checks. Actual boiler startup, heating delivery and a repeated OFF-to-heat cycle require supervised installation acceptance. A failed partial start may leave the appliance in its native heating mode; inspect equipment state before rearming or rollback.

## 1.2.2 — Compact Overview

- Keep the measured temperature, operating mode, backup readiness, protection warnings, recommendations and everyday controls visible. Move technical equipment and protection explanations into collapsible details.
- Show saved schedule points before the separately expandable graph and editor. Preserve unsaved edits when the editor is collapsed, and require confirmation before discarding them when switching zones or refreshing settings.
- Keep graph editing disabled outside the editor and during saving; keep validation errors visible. Retain all existing server-side validation and control permissions.
- Rebalance the generated dashboard layout while preserving customized views, native controls and entity IDs.
- Refresh the bundled frontend resource to `frontend-v122.js` while retaining earlier aliases.

Controlled-testing prerelease. The merged implementation passed 589 automated test executions, HACS, Hassfest and security checks. Actual browser rendering, accessibility, mobile layout and physical equipment acceptance remain outstanding. Back up the Lovelace configuration and resources before updating. For rollback to 1.2.1, restore its resource URL as well. See the [user guide](docs/USER_GUIDE.md).

## 1.2.1 — Household usability

- Make the configured controller, backup permission and actual schedule authorization explicit; an enabled controller or global permission does not prove physical heating.
- Label inactive schedules and configured room sensors, consolidate unavailable recommendations, explain hold duration, and provide readable schedule anchors alongside the existing editor.
- Present actionable alerts, temperature monitoring and presence availability separately. Use existing incident buttons for acknowledgement and noncritical snooze, including buttons not yet pressed.
- Distinguish appliance target, measured temperature, reported activity and assumed infrared state. Open native appliance controls without introducing new equipment commands.
- Group maintenance actions separately and preserve customized dashboard views and entity identities. Use a fresh frontend resource URL while retaining previous aliases.

Controlled-testing prerelease. The merged implementation passed 583 automated test executions, HACS, Hassfest and security checks. Live browser, mobile, household and physical equipment acceptance remain outstanding. Back up the Lovelace dashboard and resources before updating; when rolling back to 1.2.0, restore the previous dashboard/resource configuration as well as the integration version because older bundles do not define the new cards. See [user guide](docs/USER_GUIDE.md) and [production validation](docs/PRODUCTION_VALIDATION.md).

## 1.2.0 — Reliability, seasonal protection and household diagnostics

- Enforce explicit permission and pause gates for frost protection and equipment dispatch. Reject stale, future-dated and implausible room readings; retain valid fallback sensor selection.
- Make opposite-season Pet Guard an explicit checkbox. It is off by default; enable **Ignore seasonal restrictions for Pet Guard** to retain previously implicit opposite-season protection in automatic seasonal coordination. Alerts remain available when a protective request is blocked. Frost and separately authorized emergency heating retain their distinct policies.
- Add opt-in clean-shutdown restoration for supported standalone zones, with a one-use, time-limited checkpoint and fresh matching equipment evidence. Ordinary unclean restarts, unsupported topologies and uncertain commands do not grant new authority.
- Strengthen fixed-heater recovery and infrared emergency attempts with fresh same-source measurement evidence, configuration-bound authorization and no blind repeat. Existing fixed-heater restart records without the configuration fingerprint require explicit rearming once.
- Include additional and alarm-shifted schedule points in next-period temporary hold expiry; reset room trend and ventilation evidence on source changes.
- Clarify requested versus reported or assumed equipment state, waiting reasons, active versus saved temperature adjustments, Pet Guard policy, next configured schedule point and notification submission uncertainty. Preserve existing entity IDs, resource aliases and customized dashboards.
- Add the [28-scenario production acceptance protocol](docs/PRODUCTION_VALIDATION.md), with independent AHC comparison, supervised trials and rollback.

Controlled-testing prerelease. The implementation and merged baseline passed CI on Home Assistant 2026.11 and 2026.12, but physical equipment, domestic hot water, complete scenario replay and household acceptance remain outstanding. Install in Observe initially; automatic operation requires separate installation-specific review and explicit authorization.

## 1.1.9 — Backup recovery and clearer control status

- Add fixed-panel backup following prolonged boiler unavailability and low room temperature, with configurable delay, restart reconciliation and explicit uncertainty about physical heating.
- Clarify operating modes and backup permission, refresh the dashboard resource on upgrade, and allow close seasonal targets without silently changing them.
- Preserve existing configurations and customized dashboard views. Standalone cutover and full real-world failover validation remain outstanding.

## 1.1.8 — Room frost threshold in setup

- Add an optional room frost-protection threshold to initial and quick setup. It takes priority over presence and seasonal comfort demand while retaining explicit arming, master pause, equipment ownership and changeover checks.
- Warn if the room sensor is cold, unavailable or stale. Room temperature is only a proxy and does not prove that pipes are protected; the feature cannot operate while Home Assistant or the equipment is unavailable.

## 1.1.7 — Preserve seasonal schedules when editing settings

- Allow configuration edits in monitoring and emergency-only modes when saved seasonal heating and cooling targets overlap. Active combined control retains its existing safety checks.

## 1.1.6 — Alarm-relative schedule points

- Move schedule points within one hour of the usual wake time by the wake-alarm adjustment, and show their adjusted times on the preview. Points outside that window remain unchanged.
- Offer an explicitly approved fixed heat-only backup profile that attempts a single command using reported-state equipment without a compressor delay. Reported state is not proof of actual heat output; the ordinary boiler controller remains active in emergency-only mode.
- Allow the comfort temperature helper to be cleared so the saved schedule curve can use its own comfort temperature.
- Preserve the ordinary schedule fallback when adjusted transitions still conflict. Monitoring prerelease; physical-device acceptance is outstanding.

## 1.1.5 — Seasonal backup alerts

- Suppress routine warnings for an inactive heating backup in summer. Equipment health remains visible; unknown or transitional seasons, primary faults, active backup operation and protected-temperature breaches retain their alerts.
- Monitoring prerelease; hardware operation and emergency changeover remain subject to physical-device acceptance.

## 1.1.4 — Conflicting dated alarms

- Keep the usual schedule available when a one-off alarm creates an overlapping transition, and explain the fallback in the schedule preview. A conflicting dated alarm is not applied until the schedule is adjusted.
- Preserve existing validation for invalid schedules and duplicate anchors. This remains a monitoring prerelease; physical-device acceptance is outstanding.

## 1.1.3 — Emergency-only infrared backup

- Add an explicitly armed emergency-only mode that leaves the primary boiler to its existing controller and can attempt a backup heat-pump command when the room remains too cold. It supports assumed-state IR equipment after explicit owner acceptance, without requiring a hardware transfer interlock.
- Store the attempt before sending commands, use a discrete off command and a compressor wait, and avoid blind repeats. Restore after a restart is disarmed. Optional outlet-temperature evidence is labelled suggestive, not proof.
- Check backup capability, room temperature freshness, configured safety inputs, electrical suitability confirmation and known competing controllers. Deliver climate incident notifications when configured.
- Monitoring prerelease. A service call or assumed-state entity does not prove physical operation; real-device tests, existing-controller coordination and acceptance remain necessary.

## 1.1.2 — Seasonal schedules and clearer alerts

- Allow independent seasonal heating and cooling curves to be saved for monitoring. When both modes are available at once, the existing actual-device separation check still suspends unsafe control.
- In automatic winter operation, normal demand uses heating; cooling is reserved for a configured upper protection breach. In summer, normal demand uses cooling; heating is reserved for a configured lower protection breach. Transition mode retains the configured separation.
- Show schedule validation errors beside the draft, and explain common equipment and configuration notifications in plain language.
- Monitoring prerelease; unverified infrared emergency heating is not implemented. Physical equipment and restart behavior still need acceptance.

## 1.1.1 — Experimental monitoring build

- Add an experimental, explicitly opted-in parallel heat-pump fallback path with independent activity and power evidence requirements. This feature is not validated on physical equipment and cannot use assumed infrared state or a temperature sensor as proof of cooling shutdown. Existing automations controlling the device must be excluded before arming.
- Add coverage for preserving settings and curve points across an options edit and reload.
- Observe mode remains the default; no automatic switch from an already active cooling mode is implemented. Do not rely on this build for unattended emergency heating.

## 1.1.0 — Backup room sensor

- Add an optional independent fallback room-temperature sensor. A valid primary remains preferred; the backup is used only while the primary is stale or unavailable.
- Expose the active measurement source, show a dashboard warning when the backup is used, and suspend protected control when neither reading is usable.
- Reset temperature-trend observations when the active sensor changes. Both sensor placement and fallback behavior must be checked in the actual home.

## 1.0.0 — Monitoring release

- Show date-specific alarm changes alongside the usual schedule, including daylight-saving transitions.
- Clarify household holds, backup configuration and equipment selection; add an optional, diagnostic-only outlet temperature sensor.
- Improve mobile curve editing and support two independently configured household proximity pairs.
- Intended for Observe-mode monitoring. Automatic backup heating without an interlock is not implemented; physical equipment behavior and long-term operation still require validation.

## 0.9.17 — Usual wake time

- Make the usual daily wake time available alongside the optional date-specific alarm in setup.
- Explain fallback behavior when alarm dates are old or disabled.

## 0.9.16 — Wake-up alarm setup

- Offer an optional wake-up date/time helper and smooth schedule in initial and essential setup.
- Explain how an alarm affects the schedule and that the editable preview uses default times.

## 0.9.15 — Schedule accuracy and equipment clarity

- Blend weekly heating adjustments over 30 minutes in continuous schedules, including the midnight reset.
- Include exact schedule points in preview samples, label the temperature band, and clarify how to add a separate boiler zone.
- Allow the main climate device to be replaced in monitoring mode while preserving the zone and rechecking device-specific confirmations.
- Refresh integration-managed dashboard views after device replacement and remove a deleted zone's private state without removing other zones or custom dashboards.
- Provide an allowlisted Home Assistant diagnostics report that excludes household identifiers and temperatures.

## 0.9.14 — Continuous daily curves

- Add continuous interpolation between daily points, including overnight, while preserving saved timed-ramp schedules.
- Show invalid temperature gaps on an accurate draft preview with an actionable explanation.

## 0.9.13 — Additional daily schedule points

- Add up to 12 optional daily points with heating and cooling targets and transition durations.
- Use the same points in schedule preview and runtime, with transition-overlap and temperature-gap validation.
- Keep existing schedules unchanged until new points are explicitly saved.

## 0.9.12 — Schedule save repair

- Fix schedule Preview and Save when Home Assistant assigns its own card preview property.
- Refresh the bundled dashboard resource in place.

## 0.9.11 — Clearer climate and schedule

- Accept explicit C and F helper units and identify unavailable schedule inputs without guessing device capabilities.
- Confirm schedule saves and keep the server-normalized settings for subsequent edits.
- Present combined heating and cooling equipment together, offer compact native equipment controls, and make the smooth schedule easier to discover.
- Show the primary-device temperature increment during setup and support additional heating devices in essentials.

## 0.9.8 — Daily schedule on the dashboard

- Show the interactive daily schedule on Overview with accessible keyboard controls and explicit saving in Monitoring mode.
- Upgrade the integration resource and recognized generated dashboard views in place.

## 0.9.7 — Dashboard maintenance

- Refresh recognized Climate Control views in place at Home Assistant startup. Updates preserve edited views and use the existing dashboard and URL.
- Show a single household climate card per zone, direct links to the schedule and equipment, a wider history chart, and separate alert and temperature protection groups.

## 0.9.6 — Schedule and setup test

- Preview schedule edits as they change and adjust wake and bedtime anchors on the graph; saving remains an explicit, administrator-only action in Observe mode.
- Identify equipment in the settings view, clarify automatic-control status, and add explanations throughout the configuration menus.
- Reuse a known integration dashboard resource and remove obsolete aliases after the dashboard is ready, while preserving unrelated resources and customised cards.
- This is a test prerelease. The revised interface, real equipment behaviour and complete AHC parity remain unverified; use Observe mode.

## 0.9.5 — Easier Advanced Heating Control import

- Select a UI-editable Advanced Heating Control automation instead of copying its YAML. The existing paste option remains for other configurations.
- Recognize the installed `panhans/heating_control.yaml` blueprint path; preview mappings and recheck the selected source before applying.
- Explain verification switches and control modes while preserving their existing safety gates.
- This prerelease is for Observe-mode testing; imported settings require review and do not provide full AHC parity.

## 0.9.4 — Clearer setup and thermostat step

- Put equipment first in essentials and replace technical equipment-mode names with plain language.
- Allow the user to enter a supported temperature step for the primary thermostat when the device does not report one; 0.5 °C is suggested. Device-reported steps take precedence, and no step is assumed for existing settings.
- This is an Observe-mode test prerelease; the user-entered step must match the thermostat before enabling automatic control.

## 0.9.3 — Dashboard clarity test release

- Clarify monitoring, season-helper and alert descriptions and provide expandable explanations.
- Show the appliance setpoint separately from Thermal Rhythm’s recommendation, including a reason when the device does not report its setpoint increment.
- Expand the generated configuration tab and add configured appliance cards to compatible existing dashboards without removing personal cards.
- Observe-mode test release: usability and physical equipment behaviour remain unverified.

## 0.9.2 — Simpler setup test release

- Start with a short essentials form for equipment, sensors, comfort and pet limits; advanced settings remain available under More settings.
- Preserve existing settings and safety checks; saving reloads the zone and does not arm equipment.
- Keep Advanced Heating Control import and rollback directly accessible.

## 0.9.1 — Dashboard test release

- Add one household climate card for configured heating and cooling and include the existing administrator controls as a Configuration tab.
- Preserve existing dashboard cards during the administrator-initiated update and hide the separate sidebar entry after the new configuration tab is verified.
- Display configured heating and cooling appliances in Equipment. Temperature adjustments use existing guarded requests.
- This prerelease is intended for Observe-mode testing. Full options still open in Home Assistant integration settings; physical equipment and final browser acceptance remain outstanding.

## 0.9.0 — Release-candidate development (unreleased)

- Add native guarded temporary heating/cooling target requests through existing hold policy and coordinator, with HA permissions and no direct equipment writes.
- Add individual notification preferences and opt-in same-destination grouping of related noncritical alerts and daily summaries; critical alerts bypass grouping.
- Add optional AHC-style independent indoor/outdoor activation thresholds with explicit indoor-only weather fallback and protection priority.
- Strengthen the production hygiene guard and add regression tests; preserve existing defaults, dashboard customizations and native integrations.

- Correct heating/cooling health trends for scoped primary and backup identifiers; keep confirmed physical conflicts critical even during a temperature breach.
- Prevent stale configuration instances from sending new automatic commands during reload and reject stale AHC import reviews.
- Extend simulated pause, storage and control regression tests and real HA import/rollback, permission, dashboard and persistence tests.
- Pin existing CI actions to revisions recorded in the passing v0.8 run. Preserve existing tests, integration interfaces and defaults.
- Add opt-in shared-boiler room-demand aggregation, native guarded heating demand, away shutdown, fixed window setback, startup grace and independent calibration gate.
- Remove missing-registry fail-open shortcut, replace dynamic HA reference discovery, harden incident persistence and AHC entity mapping; enforce production-hygiene checks.
- Add isolated candidate acceptance and first-install rollback checklist. No public release, catalogue submission or production installation.

## 0.8.0 — Documentation, security and release preparation (unreleased)

- Separate plain-language everyday guide, preparation, migration, troubleshooting and settings index from engineering specifications.
- Document data handling, trust boundaries, disclosure and release acceptance.
- Reject duplicate JSON keys and nonfinite constants during AHC import; add runtime curve editor rejection and permission tests.
- Preserve all existing control engines, entity identities, dashboards and safety rules.
- Add reproducible pure-engine benchmark, documentation/183-setting coverage and English-label consistency checks. Clarify household delay, seasonal and manual hold terminology.
- Actual Pi performance, additional language translations, full security and physical acceptance remain outstanding.

## 0.7.0 — Reliability and household usability (unreleased)

- Simplify household dashboard, use plain-language status, separate native equipment controls, and restrict everyday thermostat dial to verified manual-override configuration.
- Fail closed on unexpected control evaluation errors; isolate entity listeners and recheck ownership at dispatch boundaries.
- Add official pinned HA runtime fixtures and lifecycle, native switch, registry, dashboard and multiple-zone tests in CI.
- No production installation; shared-source room demand aggregation and physical-device verification remain release gates.

## 0.6.2 — Household dashboard and smart notifications (unreleased)

- Global persistent automatic-control switch, explicit zone rearm, monitoring remains active.
- Native Lovelace dashboard generation through HA dashboard APIs; no overwrite of existing dashboards.
- Unified per-zone incident lifecycle, severity, confirmation, quiet hours, deduplication, escalation, recovery, bounded history, local acknowledgement/snooze and optional daily summary.
- Explicit Companion App and native Telegram Bot destination selection, independent severity thresholds and test delivery; no remote equipment commands.
- Asynchronous delivery with persisted attempts and no blind retry; preserve native Marketplace updates.

## 0.6.1 — Smart manual override and seasons (unreleased)

- Add opt-in temporary manual setpoint recognition, six expiry policies, gradual return and optional departure cancellation.
- Preserve unconfirmed-command, ownership, HVAC-mode and safety conflict disarming; never silently rearm.
- Add persisted hold metadata, native resume button, panel status and resume action.
- Add explicit automatic/legacy seasonal gate selection and suspended strategy; heating-only remains native setpoint control.
- Coordinate accepted primary heat/cool holds with the rounded comfort deadband; no backup transfer override.

## 0.6.0 — Native UX and air circulation (unreleased)

- Add guided Observe-only setup and focused settings sections, preserving the full advanced form.
- Add local admin sidebar, zone selector, diagnostics, server-generated daily curve preview and Observe-only curve editing and visual weekly heating rules.
- Add packaged read-only Lovelace card and optional circulation fan module with separate arm switch.
- Add fan ownership, hysteresis, runtime limits, occupancy, quiet hours and simulated regression tests.

## 0.5.1 — Advanced equipment control (unreleased)

- Add bounded native and generic calibration, native valve recommendations/requests and scheduled verified device-native exercise with persistent at-most-once attempt history.
- Add protected Force Max, separate schedule/room-away offsets and read-only dependency reference audit.
- Add AHC automation-aware helper bridge and registry-verified Better Thermostat / Versatile Thermostat virtual-climate transport.
- Refresh the AHC input inventory; retain Observe-only import and local rollback.
- Native auxiliary operations require explicit verification; no raw boiler/relay control, arbitrary imported actions or generic forced-open maintenance.
- Full physical, external controller and migration validation remain release gates.

## 0.5.0 — Development milestone (unreleased)

- Add advanced schedule and occupancy inputs, guest/party/force Eco, dynamic temperatures, proximity and partial frost/responsive policies.
- Add heating-only dedicated helper compatibility mode with explicit arming.
- Add version-pinned AHC migration inventory, Observe-only JSON import preview and local options rollback.
- Full AHC parity and device-specific adapters remain open.

## 0.4.1 — Development milestone (unreleased)

- Add independent primary/backup equipment health diagnostics, power restoration grace and fault alerts.
- Add optional secondary heat/cool roles, essential targets, notify/manual/automatic policies, physical transfer proof and guarded backup selection inside the shared coordinator.
- Add expiring manual approval, verified recovery with backup shutdown and explicit rearm for failback.
- Add health, failover and restart regression tests. No portable heater automation or safety reset.

## 0.4.0 — Development milestone (unreleased)

- Add optional cooling-only, combined and reversible shared-scope control.
- Add cooling Comfort/Eco/Sleep, dynamic curves, seasonal demand, protected deadband and changeover interlock.
- Require fresh independent activity evidence, explicit space-heating shutdown confirmation, and restart disarming.
- Add native cooling device profiles and explicitly verified discrete scripts.

## 0.3.1 — Development refinement (unreleased)

- Add optional inferred ventilation using distinct indoor reports and outdoor temperature difference.
- Add outdoor smoothed seasonal preference diagnostics and conservative paired cooling-device heating-write interlock.
- Add a pure advisory HVAC selector and specify shared actuator coordination for v0.4.

## 0.3.0 — Development milestone (unreleased)

- Add smooth daily heating curves and optional dynamic wake/bedtime helpers.
- Add protected setpoint bounds with inward rounding and independent sensor monitoring.
- Add low/high/fault binary sensors and optional persistent notifications.
- Add rhythm, protection and simulated adapter tests.

## 0.2.0 — Development milestone (unreleased)

- Add heating policy, daily/external schedules, presence, window Eco, manual hold and seasonal gating.
- Add experimental opt-in heat setpoint control with non-restoring arm switch and command acknowledgement guard.
- Preserve Observe mode and existing recommendation entity identity.
- Add policy and guard regression tests.

## 0.1.0 — Development milestone (unreleased)

- Add a hardware-independent reference temperature calculation.
- Add a read-only observation sensor and native config/options flow.
- Add Marketplace/HACS metadata and validation workflows.
- Record architecture and sequential release gates.

No equipment actuation. No public install recommendation before v1.0.
