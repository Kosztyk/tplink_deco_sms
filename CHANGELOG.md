# Changelog

## 0.1.8 · Home Assistant entity alerts and reliable SMS countdowns

**After upgrading**, check **Deco SMS → Open overview → Alerts → Entity alerts** and **Settings → System → Repairs**. Disabled drafts from v0.1.5 still need your review and explicit approval. [Read the upgrade guide](https://github.com/Kosztyk/tplink_deco_sms/blob/v0.1.8/custom_components/tplink_deco_sms/README.md#existing-selections).

- Select native Home Assistant alerts or registered problem sensors that publish the [documented attributes](https://github.com/Kosztyk/tplink_deco_sms/blob/v0.1.8/custom_components/tplink_deco_sms/README.md#optional-public-problem-sensor-attributes). No separate alert manager is required.
- Preserve approved messages, timing and cooldowns for matching selections. Pause missing or conflicting sources and report them in Repairs. Never replay existing incidents on startup.
- Keep the original SMS deadline when a sensor updates its description during the delay or while waiting for the modem. Acknowledgement, recovery, loss of the source and actual changes to delivery settings still cancel pending messages.
- Fix a blank Deco SMS page after some manual upgrades. Older panel names remain supported, and changed Python files receive new archive timestamps to avoid stale cached registrations.

## 0.1.7 · Panel repair 1 (local build)

- Fix an empty Deco SMS page after a manual upgrade. The previous ZIP format reused one timestamp for every file. Python could keep an older panel registration when the source size stayed the same.
- Give the repaired JavaScript a fresh resource URL. Support earlier panel names from 0.1.2 through 0.1.6 without overriding any existing custom elements.
- Generate reproducible ZIP timestamps from file contents and test replacement of equal-size Python modules. The integration version remains 0.1.7. No configuration or alert migration is needed for this repair.

## 0.1.7 · Home Assistant entity alerts (local build)

- Monitor native Alert entities and registered problem sensors through public Home Assistant state changes.
- Preserve exactly matched legacy SMS selections, timing, messages and history. Keep v0.1.5 drafts disabled until reviewed.
- Show a Repairs issue and pause unmatched selections. Reconnect without replaying older incidents.
- Recheck acknowledgement and recovery before sending and suppress overlapping discovery rules.
- Add English and Romanian panel guidance and pseudonymous diagnostics.

## 0.1.5 · Review previous Floor Plan alerts before relying on SMS

> [!WARNING]
> **Breaking change for Floor Plan SMS users.** Arrange another notification method for important alerts before upgrading. Previously enabled Floor Plan alerts will stop sending SMS until you review and enable replacements.

- Remove the Floor Plan alert source. The integration no longer reads another integration’s private data, recreates rule identifiers or depends on its readiness or acknowledgement behavior.
- Keep previously enabled selections as disabled custom drafts. Preserve their entity, name, message, severity, timing and cooldown history. Leave the condition blank. Previously disabled manager definitions are no longer listed.
- Open **Deco SMS → Open overview → Alerts → Review drafts**. Edit each draft, enter the direct entity condition, save and explicitly enable the rule. Alternatively, use an equivalent discovered alert and delete the draft. [Upgrade instructions](https://github.com/Kosztyk/tplink_deco_sms/blob/v0.1.5/custom_components/tplink_deco_sms/README.md#review-previous-floor-plan-alerts)
- Show a warning in Home Assistant Repairs and the alert panel, with English and Romanian guidance. Add a private draft count to diagnostics.
- Independent custom, network and discovery rules continue to work. Review overlapping rules to avoid duplicate SMS.

## 0.1.4 · Slow web client traffic responses

- Allow 22 seconds per response read within a 25-second request budget for the optional web client list. The previous limits were 15 and 18 seconds. Connecting and sending still allow up to 15 seconds each.
- Show the timeout stage in **Router → Diagnostic checks** and downloaded diagnostics. A slow table can still time out. Native readings remain current and incomplete tables are discarded until the next eligible poll.
- Keep the 10-second CPU/RAM limit, primary client polling, sequential node reads and SMS alert settings unchanged. There are no new router requests or configuration steps.
- Test slow 97-client responses, partial results and recovery on the next poll.

## 0.1.3 · Discovery editing and alert diagnostics

- Save exclusions while unrelated devices appear, disappear or change availability. A change to the devices under review still requires a fresh confirmation.
- Keep unsaved selections, search text and day limits in the open dialog during automatic refreshes. Review concurrent filter changes explicitly before saving.
- Explain missing sources, conflicting edits, outdated requests and invalid filters in English and Romanian.
- Show enabled discovery rules and active availability conditions separately. Verify Floor Plan selections, delays, cooldowns, pending alerts and filtered suggestions in downloaded diagnostics.
- Search for a rule by its gateway-specific diagnostic reference. Downloads leave the discovery baseline and review status unchanged.

## 0.1.2 · Deco units and alert discovery

- Open the existing six tabs from a main Deco or satellite card. Overview puts the selected unit first. Administrators can briefly display reported MAC addresses.
- Filter unavailable and virtual media players by default. Optionally hide long outages and exclude integrations, devices, entities or areas per gateway.
- Group matching devices across integrations while keeping separate rules. Show newly detected devices after the initial scan and let administrators mark them reviewed.
- Keep enabled or edited suggestions visible. Preserve Floor Plan rules, custom rules, alert timings and history. No new suggestion enables SMS automatically.
- Add English and Romanian controls, mobile layouts and tests for upgrades, permissions and privacy.

## 0.1.1 · Automatic alert discovery

- Discover local safety, water, security, battery, climate, appliance, availability and Home Assistant system alerts without a dashboard. New suggestions are disabled by default.
- Search and filter the English or Romanian panel. Edit a suggested rule's severity, message, timing and supported thresholds. Restore defaults or adjust timing alone. The administrator action `set_alert` now supports `configure`.
- Preserve existing Floor Plan rule IDs, switches, delays, cooldowns and history. Give an enabled manager rule priority over an equivalent discovery condition.
- Check the reviewed settings when enabling a suggestion from the panel. Skip stale readings, replacement entities, changed measurement units and reconnects to an existing alarm. Cancel pending messages on recovery, dismissal, edits or shutdown.
- Group pending notifications or repairs by event type. Send only the approved text and exclude the integration's own notices and repairs.

Back up Home Assistant, replace the integration directory, restart and refresh the browser. Keep the existing entry. See the [operator guide](custom_components/tplink_deco_sms/README.md#automatic-alert-discovery).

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
