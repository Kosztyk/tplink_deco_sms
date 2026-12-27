# Changelog

## 0.1.0 · First stable release

TP-Link Deco SMS connects Home Assistant directly to a compatible Deco cellular gateway. The reference model is the X20-4G. Capabilities depend on firmware, network mode, SIM and permissions.

### Included

- Local SMS inbox, sent items, composition, read status, delivery diagnostics and optional automation blueprints.
- An administrator panel in English and Romanian with per-rule alerts, a live countdown, history and cancellation when the condition clears.
- Local client discovery, monitored device trackers, connection events, per-band totals and bidirectional traffic where reported.
- Mesh, CPU, RAM, LTE, data allowance, failover, Wi-Fi, DHCP, guest, security and firmware diagnostics. Router changes are opt-in.
- Sequential web reads for the main Deco and one selected satellite. A failed CPU/RAM request does not discard independent traffic data. Last valid readings are marked and expire.

### Fixed since 0.1.0b16

- Expired or replaced client references cannot authorize a queued router change. The integration checks the current administrator again when the gateway becomes available.
- Router changes and the SMS sending permission switch require an active administrator context with no parent. The separate opt-in for outgoing SMS automations still applies.
- A stale status request can no longer replace a confirmed SMS result or change its timestamp.
- CPU and RAM averages reset when telemetry expires, a poll becomes stale or the main Deco changes.
- The Home Assistant mailbox action now displays its message ID and pagination selectors correctly.

### Upgrading

Back up Home Assistant, install the complete component folder and restart. Keep your existing config entry. Refresh the browser or Companion app. Built-in offline alerts default to 15 seconds and critical alerts to zero seconds. Timing overrides and current permissions are preserved. Active incidents must clear and recur to trigger another notification.

The standalone install ZIP includes optional blueprint files. HACS users can install the same templates in **Deco SMS → Alerts**. See the [operator guide](https://github.com/Kosztyk/tplink_deco_sms/blob/v0.1.0/custom_components/tplink_deco_sms/README.md) for requirements and limitations.
