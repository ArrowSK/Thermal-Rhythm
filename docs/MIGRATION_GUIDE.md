# Moving from Advanced Heating Control

Thermal Rhythm is not yet a drop-in replacement for every AHC configuration. The import inventory is pinned to AHC 5.5.10; see the [input-by-input matrix](AHC_PARITY.md). A mapped parameter does not prove equivalent behaviour. Do not migrate production before the approved v1.0 trial.

## Before importing

Export the existing AHC automation and its blueprint inputs, save HA's backup, and record the selected climate entities, current settings and helpers. Identify other writers: automations, scripts, scenes, dashboards, voice assistants, manufacturer apps and controller integrations. The built-in dependency report is a partial reference search, not an exhaustive writer audit.

## Import without changing equipment

Create an Observe entry with the intended climate entity. In options, choose Import AHC and select the existing UI-editable automation. If it is not editable or cannot be read, paste the exported automation YAML or JSON input object instead. Review the mapped and unresolved inputs, then confirm only after checking values and units. The selected automation is read again before applying the preview; if it changed, restart the import.

The importer reads a bounded data document; it does not execute YAML or imported actions. It retains the selected climate and writes only the reviewed mapping to Thermal Rhythm options, with Observe enforced. Unspecified upstream defaults are not inferred. The original AHC automation is not disabled or edited. One prior options snapshot is retained; repeated imports replace that snapshot.

## Compare

Compare targets during home, away, sleep, ventilation, seasonal gating and manual adjustment. Review unsupported settings and arrange equivalents manually. Verify that no new device writes occur in Observe. Include unusual cases: unavailable sensor, equipment fault and power loss. Record expected vs observed results.

## Choose a transition

- **Stay in Observe:** keep AHC as the existing writer.
- **Compatibility:** keep AHC enabled, configure a dedicated input_number that it consumes correctly, and verify all modes. Thermal Rhythm's helper acknowledgement does not prove AHC applied the target. Better Thermostat and Versatile Thermostat use their registered virtual climate interfaces with explicitly reserved underlying devices.
- **Standalone:** only after approved migration, disable competing AHC and other writers for the same equipment; retain their definitions and exports. Verify native control, arm explicitly and check the actual appliance.

## Roll back

1. Turn off Thermal Rhythm automatic control. Check actual device state; pause is not physical off.
2. Stop and confirm owned circulation fans are off. For backup operation, confirm the equipment is in a safe state using verified native procedures.
3. Disarm the zone. Use Rollback previous import in options if the snapshot exists; rollback returns to Observe.
4. Restore the original controller configuration and enable its automation only once no competing writer remains. Confirm its target, mode and native equipment response.
5. Keep existing entity IDs, histories and helpers. Do not delete the original controller to tidy up before acceptance.

Full end-to-end migration and rollback with real third-party controllers are still release gates. Do not rely on the snapshot as a complete HA backup.

### Checkpoint review before switching writers

Keep AHC in control while reviewing Thermal Rhythm in Observe. A recommendation, requested mode or reported equipment setting is not physical proof. Review the existing dependency audit, unresolved imports, Pet Guard seasonal checkbox, backup authorization and hardware evidence. If restoring control after a restart is desired, explicitly review the supported clean-restart option and its limits. Confirm that the legacy controller is no longer an active competing writer before arming Standalone. On rollback, disable Thermal Rhythm permission and verify equipment state before restoring AHC. Review the Health incident summary, notification delivery uncertainty and the current hold status rather than interpreting a green schedule preview as acceptance.
