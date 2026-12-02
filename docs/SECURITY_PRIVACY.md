# Security and privacy — v0.8 review

Review scope: v0.7 baseline f5570eab76c994e5943fd7867a265cbb5f7c6c90, with targeted v0.8 changes. This is a source review and automated regression effort, not an independent penetration test, exhaustive security audit or electrical safety assessment.

## Trust boundaries and controls

| Boundary | Existing safeguard | Residual risk / acceptance |
|---|---|---|
| Home Assistant users | Administrator-only WebSocket configuration, dashboard generation, notification test and admin resume endpoints | Native household entities use HA permissions. Validate ordinary-user and read-only service permissions separately. |
| Curve editor | Server allowlist, type/range/rule/deadband validation, Observe-only save, original curve comparison | Test concurrent config changes and reload lifecycle; current original comparison is not a general transaction lock. |
| AHC input | 100,000-character limit, safe YAML loader, rejects YAML tags/anchors/aliases and duplicate keys; v0.8 rejects duplicate JSON keys and nonfinite constants | Admin input only; import semantics still need review, bounded parsing is not a formal denial-of-service guarantee. |
| Frontend | Packaged local JavaScript, textContent for displayed dynamic text, fixed same-origin API/routes; no CDN | Browser testing and security review of future changes required. |
| Equipment dispatch | Explicit arm, master gate, capability and ownership checks, acknowledgement and verified interlock rules | HA trusts device/sensor reports and user verification. Spoofed or faulty evidence or external writers can defeat software assumptions. |
| Notifications | Explicit selected HA services and registry-verified Telegram entities, separate bounded worker, no push-triggered equipment actions | Provider receives household status; message receipt, confidentiality outside HA and availability are not controlled by this integration. |
| Storage | Native HA storage, no raw storage manipulation, persisted master/hold/incident/maintenance metadata | Host/disk compromise can expose or alter data. Backup and access control are HA operator responsibilities. |
| Dependencies | HA integration requirements, no separate updater; CI read-only contents permission | Third-party code/actions and HA dependency vulnerabilities need a release-time review. v0.9 pins direct CI action references to the passing v0.8 revisions. Review upstream changes before updating; transitive actions, container tags, Python dependencies and runner images remain separate supply-chain risks. |

## Data inventory

Thermal Rhythm uses existing HA climate, sensor, schedule, presence, power and fault states. Optional presence and proximity data may imply when the home is occupied. These are processed locally. Configuration entries retain entity references, targets, thresholds and selected notification destination identifiers. HA storage retains master permission, manual hold metadata, notification attempts and recent resolved incidents, and native maintenance-attempt timing when enabled. The migration snapshot retains previous options. HA Recorder may retain entity states and attributes according to its own configuration.

The integration does not create an account, collect analytics, store new bot tokens, or implement an independent cloud service. Existing HA integrations may themselves use cloud services. If notifications are enabled, messages can contain zone names, indoor temperature, protection bounds, equipment faults, power status and backup phase. Companion App or Telegram infrastructure may process them according to their own policies. Choose recipients deliberately; do not expose presence or fault information to public groups.

The admin frontend reads diagnostics through authenticated HA WebSockets. The optional card consumes HA state. The household dashboard is not an access-control mechanism; hiding a view or card is not a permission boundary. Configure HA user privileges appropriately.

## Practical precautions

Keep HA and manufacturer integrations updated, use unique passwords and MFA where supported, restrict administrator access, avoid exposing HA directly without a reviewed secure remote-access configuration, and protect backups. Do not paste credentials or unredacted household diagnostics into public issues. Only test on equipment you own and have permission to control.

## Review results and open risks

- Reviewed admin WebSocket handlers, curve validation, import parser, frontend rendering, notification destination routing, global permission and integration lifecycle. The JSON duplicate-key inconsistency was corrected with a focused parser change and regression tests.
- The review did not establish the absence of all vulnerabilities. Complete native service permission tests, concurrent edits, persistence/reload failures, compromised sensor assumptions, dependency vulnerability assessment and isolated browser testing before release.
- Do not use software as sole protection against frost, overheating, compressor cycling, unsafe electrical load or boiler lockout. Network and HA failure can leave equipment at its last setting and prevent notifications. A successful command is not physical confirmation.
- For disclosure, see [SECURITY.md](../SECURITY.md).

## v0.9 regression review

The candidate rechecks loaded configuration at authorization and dispatch boundaries, rejects stale import review, and rejects curve writes while a loaded configuration is obsolete. It retains the explicit fan-off cleanup exception and cannot recall already submitted commands. Direct CI action revisions are pinned from run 46912363393; this is not a vulnerability scan or a complete dependency lockfile. Native service permission tests supplement administrator endpoint tests. Review remaining dependency advisories and physical trust boundaries before publication.
