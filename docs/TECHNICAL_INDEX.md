# Technical reference

Use the everyday guides for basic operation. These documents describe implementation details, some from earlier milestones. Historical limitations (for example v0.3 not yet supporting cooling) describe that milestone, not the current feature set. Where a later feature supersedes an earlier limitation, follow the later specification and actual code. No document implies physical compatibility or release acceptance.

| Topic | Reference |
|---|---|
| Policy and temperature targets | [Heating](HEATING.md), [Rhythm](RHYTHM.md) |
| Outdoor temperature and ventilation | [Environment](ENVIRONMENT.md) |
| Heating/cooling arbitration | [Coordination](COORDINATION.md) |
| Failure detection and backup | [Resilience](RESILIENCE.md) |
| External controllers and migration | [Compatibility](COMPATIBILITY.md), [AHC input matrix](AHC_PARITY.md) |
| Native radiator operations | [TRV control](TRV_CONTROL.md) |
| Configuration and fans | [UI and circulation](UI_CIRCULATION.md) |
| Manual holds and seasons | [Manual override](MANUAL_OVERRIDE.md) |
| Dashboard and incident routing | [Dashboard and notifications](DASHBOARD_NOTIFICATIONS.md) |
| Lifecycle and usability | [Reliability](RELIABILITY.md) |
| Engineering rules | [Architecture](ARCHITECTURE.md), [AGENTS.md](../AGENTS.md) |
| Security and release gates | [Security and privacy](SECURITY_PRIVACY.md), [Release acceptance](RELEASE_ACCEPTANCE.md) |

For the v0.9 follow-up, see [Shared heating and demand](SHARED_HEATING.md) and [Code review](CODE_REVIEW.md).

## Optional activation thresholds (v0.9)

In Climate settings select normal demand (default), outdoor threshold, room threshold, or both. This is separate from the smoothed seasonal preference. For heating, temperature must be below the threshold; cooling requires above. Active demand has the configured tolerance as hysteresis. Thresholds restrict existing demand only and do not initiate an appliance. Protected/frost demand takes precedence over known ordinary restrictions. Missing room evidence or required outdoor evidence invalidates control. Explicit indoor-only weather fallback is available only in Heating, Cooling or Year-round strategy, with valid independent room data; automatic weather-based seasons cannot use this fallback. Shared-boiler scopes cannot use a single reference room as an independent activation threshold. Existing ordinary setpoint-only heating and Compatibility do not support this mode. See [AHC inventory](AHC_PARITY.md).
