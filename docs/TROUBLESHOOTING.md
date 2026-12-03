# Troubleshooting

## Diagnostics

Use the zone's integration menu to download Home Assistant diagnostics. The report contains a limited set of technical status and configuration flags; it does not include entity IDs, device names, occupancy information or temperature values. Inspect any file before sharing it publicly. Home Assistant logs and other attachments may still contain private information.

Start with Climate Control → Health and the administrator panel. Record the current temperature, recommendation, control status and equipment state before changing anything. Do not repeatedly rearm an unexplained fault.

| Symptom | What to check and do |
|---|---|
| Temperature control missing or unavailable | Simple heating uses the native dial. Verified coordinated single-device-per-role scopes use temporary heating/cooling target controls. Check master and room permission, pending commands and protection. Unsupported configurations use Equipment. |
| Master ON, nothing changes | ON permits control; it does not arm zones. Check the zone's switch, safety inputs and ownership. |
| Temperature changed but returned immediately | Manual override may be disabled, unsupported, or rejected by a pending command/protection. Check its status and verify wall thermostat feedback. |
| Thermostat changed but control disarmed | External changes can indicate competing control, not a human adjustment. Check existing automations and command acknowledgement. |
| Winter Mode or activation threshold blocks heating | Review the legacy season gate and optional indoor/outdoor activation thresholds. Automatic gate ignores Winter Mode only when selected. Simple setpoint-only heating does not physically switch modes. |
| Room is cold despite a warm target | Confirm measured temperature and native device operation. Check power, faults, windows, valves and boiler lockout. A target is not heat output. |
| Sensor unavailable or stale | Check battery, network and actual report interval. Do not increase maximum age merely to conceal a failed sensor. |
| Boiler or AC unavailable | Check actual equipment and power. Unavailable does not mean off. Do not force a backup through an unverified interlock. Arrange local assistance if needed. |
| Heating and cooling conflict | Pause automatic control, verify both appliances and independent feedback. Resolve the cause before rearming. |
| Fan still running after pause | Confirm its actual state and use native off control if required. Software cannot guarantee off after network failure. |
| Too many alerts | Review channel and individual recipient preferences. Optionally combine related noncritical alerts across rooms. Acknowledge a known incident; do not suppress unresolved critical conditions. |
| No alerts | Confirm selected notification destinations, severity threshold, quiet hours, delivery/storage status, and HA connectivity. A submitted message is not a receipt. |
| Dashboard did not generate | Check administrator permissions and HA dashboard settings. A conflicting path is not overwritten; review an incomplete dashboard before explicitly removing or recreating it. |
| Options edit failed | Check related sections; the full form can show cross-field conflicts. Existing unrelated settings should remain. |
| After restart, control is inactive | Expected: explicit rearming is required. Review safety and actual equipment state first. |

## If you need support

Report the integration/HA versions, operating mode, relevant equipment and sensor capabilities, exact error, and what you expected. Include a short redacted log and reproduction steps. Remove names, home addresses, entity names that identify people, presence patterns, credentials, tokens, notification destinations and private configuration before posting publicly.

For suspected security issues, follow [SECURITY.md](../SECURITY.md). For immediate physical danger, use the appliance's safe native procedures and seek qualified local help. A GitHub issue is not an emergency service.
