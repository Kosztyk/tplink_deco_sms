# TP-Link Deco SMS · Operator guide for v0.1.8

This unofficial Home Assistant integration runs locally and independently of `tplink_deco`. TP-Link and Deco are trademarks of their respective owners. TP-Link does not sponsor or endorse this project. Use only on networks you are authorized to administer.

[Installation and compatibility](https://github.com/Kosztyk/tplink_deco_sms#install) · [Security](https://github.com/Kosztyk/tplink_deco_sms/blob/main/SECURITY.md) · [Blueprints](ALERT-BLUEPRINTS.md)

## Connect the main Deco

Home Assistant Core 2026.12 or later and Python 3.14 are the supported baseline for this release. Copy the full integration directory into `/config/custom_components/tplink_deco_sms` or install it through HACS. Confirm the local port and owner credentials in a trusted environment. Do not expose router management ports over the internet.

Install the integration folder as above, restart Core and use **Settings → Devices & services → Add integration → TP-Link Deco SMS**. Home Assistant installs Paramiko and, on supported installations, the web API library when first required. Allow access to the package index during installation. Supply the SIM gateway’s private IPv4 address, its local app port (22 or 20001) and a 60–3600 second refresh interval. Verify the displayed SSH fingerprint before submitting owner credentials. Keep management ports private. If setup fails, check the selected address, port and LAN access from Home Assistant. Close competing Deco app sessions. Verify a changed key independently. Repeated failed sign-ins can lock the account.

## Upgrade to v0.1.8

**Check existing alerts before relying on SMS.** Version 0.1.8 watches Home Assistant entities. It has no dependency on another custom integration. If you have older selections, [check the migration rules](#entity-alerts). Maintain a separate notification route for critical alarms until you verify coverage.

1. Back up your Home Assistant configuration and storage. For a manual update, replace only `/config/custom_components/tplink_deco_sms/` with the matching folder in the install ZIP. Check that `manifest.json` is directly inside it and shows `0.1.8`. The top-level `blueprints` folder is optional. Leave dashboard files and unrelated integrations in place.
2. Keep the existing SMS integration entry, owner login, SSH key, host and working port. TCP 22 is fine for a working X20-4G with wired internet and LTE backup. The separate TP-Link Deco entry can stay disabled. Existing automations that use entities belonging to that other integration still need their own migration.
3. Restart Home Assistant Core. Refresh your browser or reopen the Companion app. Sign in as an administrator and open **Deco SMS** in the sidebar or append `/tplink-deco-sms` to the Home Assistant base URL. No dashboard YAML or extra frontend registration is needed.
4. On **Deco units**, choose **Open overview** for a unit. Check the standalone source and the times of the last successful node and client polls. Compare the node and client counts with the Deco app. Check **Cellular**, **SMS → Inbox** and **Sent**. Installation sends no test SMS. A missing reading can reflect firmware, permission or connectivity limits.
5. Check **Alerts** and **Settings → System → Repairs** for suspended rules and disabled drafts. Check that the enabled count under **Entity alerts** matches your previous settings and no selected sources are missing. Your existing independent custom and discovery rules, discovery filters, reviewed devices, history, sending permissions and recipient carry over. New [discovered alerts](#automatic-alert-discovery) start off. Disable obsolete beta rules tied to other node IDs and select replacements.
6. To pause independent mesh and router reads, use **Settings → Devices & services → TP-Link Deco SMS → Configure → Pause local mesh and router monitoring**. Cellular and SMS checks continue. To roll back, first disable new rules, switches and automations, then restore your backup. A backup cannot undo a router command or SMS.

## Using the panel

Open **Deco SMS** in the Home Assistant sidebar. On **Deco units**, find the main Deco or a satellite and choose **Open overview**. The selected unit appears first in Overview. The six tabs still belong to its gateway. Selecting a satellite keeps the same SIM, recipient and alert settings. Use **Deco units** to return to the cards.

If mesh monitoring is paused or no units are reported, open the gateway card instead. Administrators can use **Show MAC addresses** to distinguish similar units when the router reports their addresses. After setup, you may need to wait for the next successful mesh poll. The panel hides them after one minute and never saves the display preference. Hide the addresses before sharing screenshots.

The paths below start after you open a unit.

| Tab | What it shows |
| --- | --- |
| Overview | SMS readiness and shortcut, mesh source, health of both local polls, client counts and CPU, memory and traffic history. |
| SMS | Inbox, Sent, paging, reply, composition, read acknowledgement, deletion and status checks. |
| Clients | Search, connection filters, monitored devices, last seen, recent events, network and band totals, graphs and individual device history. |
| Cellular | SIM and PIN protection, operator, signal, data, roaming, backup, active path, SMS status and radio and usage history. |
| Router | Supported settings, Wi-Fi advice, diagnostics and incident-count history. **Read router details** requests current settings for the administrator. |
| Alerts | [New devices and discovery filters](#review-new-devices), device and category views, optional sources, severity groups, individual switches, enabled and active counts, custom rules, pending SMS, history and automation permissions. |

The panel uses 24 hours of Home Assistant history. Graphs appear when the related entity and its Recorder history are available. For optional entities, check **Settings → Devices & services → Entities** and filter for disabled entities belonging to TP-Link Deco SMS. Enable only what you need. Firmware-dependent fields appear when a valid reading is first available.

**Mesh and polling.** The primary local session reads SMS and cellular data before mesh and router diagnostics. Optional web readings run afterward. Node and client polls have separate status, duration, last success, last error and timeout counters. The panel labels retained values with their last successful check. CPU and memory are available per reporting node, with smoothed values for the main node. Throughput uses kB/s. Negotiated link rates use Mbit/s. A satellite with no confirmed measurement shows a dash.

**Client counts.** The original seven aggregate sensor IDs are retained. Tracked clients now count entries from the complete local client list, independently of your monitored subset. Reported totals require a complete set of independent per-node counts. The coverage difference compares these with the connected list from the same refresh. Individual node cards can show a discovered count calculated by grouping clients by their current node. Wi-Fi band and Ethernet counts describe the link. Main, guest and IoT describe the network. A wired client may be on the main network. A discrepancy cannot identify a particular missing client.

**Cellular and failover.** Where supported, see radio band, primary cell, PCI, EARFCN, RSRP, RSRQ, RSSI, SNR, transmit power, network and carrier selection, PIN protection and attempts remaining. Percent signal is never converted to dBm. The active path uses explicit WAN or main node information. Where the main node omits its connection type, an Ethernet result requires a connected main node explicitly reporting a healthy primary link, a plugged WAN cable and an online IP family. Contradictory or insufficient data leaves it unknown. LTE signal and an enabled backup alone cannot prove use of the backup. Switch times and duration on cellular reflect observed polls. No command forces a failover.

**Data and SMS.** The configured limit and counters come from the Deco. Carrier billing may differ. Remaining usage is clamped at zero, while percent used can exceed 100. Cycle information and native warning methods require firmware support. Mobile speeds use kbit/s. The last inbox check, last send result, time, known failure reasons and validated mailbox totals are exposed as available. Open a folder to read its total. Counts can become unavailable until the next folder read after a change. The modem may return busy, SIM lock, memory, timeout or service errors. Always verify ambiguous submissions in Sent.

**Router diagnostics.** Reads run at most once per five minutes on the normal refresh cycle, subject to available features. They cover band channel and width, automatic selection, advice, fast roaming, beamforming, Wi-Fi schedules, guest expiry and isolation, bandwidth limits, DHCP reservation and lease counts, pool use, WAN port and speed, LED night settings, QoS, protection flags and blocked count. Diagnostics also cover the last reported speed test, installed and available firmware, auto-update windows and scheduled reboot. Security history is limited to reported counts and last event time. No individual threats, browsing history or Wi-Fi keys are requested for display. Routine polling starts no channel scans, optimization, speed tests, firmware installs or reboots. DHCP, main Wi-Fi settings, update schedules and security settings are read-only.

**Experimental router controls** are off by default. To use them, enable **Allow experimental router changes from the admin panel** in **Configure**, then refresh the Router tab and request the details. Supported operations include toggling existing guest Wi-Fi bands, changing the LED state, scanning channel quality and applying a recommended optimization. Turning on a guest band requires recognized protection and a configured name. LED changes require a recognized configuration. Channel optimization can briefly interrupt Wi-Fi.

**Load manageable clients** requests a fresh list for an explicit change. The panel supports blocking eligible wireless clients, unblocking a listed device and setting or removing one hour of priority where QoS is already configured. Verify the client name and hardware address suffix. Blocking the device you are using can disconnect you. Client selections expire after two minutes and are scoped to one administrator and gateway. Reload the list after an attempt. Controls require an administrator, opt-in and confirmation. A submitted operation may still be in progress. Check the current state before retrying anything uncertain. There are no controls for main network credentials, WPS, WAN priority, PINs or subscriptions.

**Internet access switches.** For a monitored wireless device, enable both experimental router controls and **Allow admin internet access switches for monitored clients** in Configure. An eligible device can expose an access switch. OFF requests a block. ON requests removal from the blocked list. This switch reflects the block list, which cannot verify general internet reachability. Treat it as a direct administrative action. Using it can interrupt connectivity immediately. Switches require a direct administrator context, a fresh check and a read-back. If a result is uncertain, check the router before acting again. Leaving this option off keeps normal monitoring and SMS alerts available.

## Set a default recipient

1. Open **Alerts → Set recipient** as an administrator. The **Set up alerts** button on Overview leads to the same tab.
2. Enter one international mobile number and select **Save recipient**. For a Romanian mobile, replace the initial 0 with +40. Saving sends no SMS. An existing number stays hidden in this panel.
3. Check that the button now says **Change recipient**. Under **SMS settings**, confirm that **Default recipient** says **Configured**. Choose **Change recipient → Remove recipient** to pause alert delivery while keeping selected rules.
4. To change the inbox interval, separate automation permission or optional router controls, open **Settings → Devices & services → TP-Link Deco SMS** and click the gear beside the gateway. The sidebar panel remains available separately.

**Saved settings.** The recipient applies to all enabled rules on the selected gateway and to the notification entity when enabled. Changing it cancels pending alerts. Keep **External SMS automations** off for selected rules only. Manual panel messages remain available with sending permission. Carrier charges may apply.

## Send an SMS

1. Open **Alerts**. If sending is off, choose **Enable sending** and confirm. This changes the **Allow sending SMS** switch for this gateway. Carrier charges may apply.
2. Choose **New message** in Overview, SMS or Alerts. Enter a single number, preferably with its country code, and a short message. Choose **Review SMS**, verify the recipient and text, then choose **Send SMS**. A default recipient is optional for manual messages.
3. The modem may report `sending`, `sent`, `failed` or `unknown`. **Sent** means the modem reported success. Only the recipient can confirm delivery. If uncertain, use **Check status** when a message ID is available and inspect **Sent** before considering another attempt. The integration never automatically resends.

All send paths share the gateway’s permission and a 10-second cooldown between attempts. Each request accepts one recipient with 3–15 digits and an optional leading plus sign. A single segment allows up to 160 GSM septets or 70 UTF-16 code units. Some characters use two units. No multipart messages are sent.

## Choose alerts

1. [Set the default recipient](#set-a-default-recipient) in the panel or open **Settings → Devices & services → TP-Link Deco SMS → Configure** and enter **Default recipient with country code**. Use one mobile number, for example a Romanian number starting with +40 and omitting the local leading zero. Leave **External SMS automations** off to use only the selected rules for automatic sending.
2. Open **Alerts**. Check **Allow sending SMS** and the delivery status. Expand **Critical**, **Warning**, **Offline** or **Information** to see individual switches. Search by label or entity, or filter by active, enabled, disabled, missing or source. Review the SMS text before confirming each switch. Selecting a severity heading only expands the group.
3. For an additional condition, choose **Add alert**. Select a Home Assistant entity, an exact raw state or a numeric comparison, severity, minimum duration, cooldown and a fixed SMS text. Choose **Save alert**, then enable it. Editing custom content switches the rule off until you confirm it again. The separate timing editor keeps the switch unchanged. You can delete custom rules. Up to 200 are supported per gateway.
4. Triggering a rule requires a new match. Startup, enabling a rule, changing the recipient or enabling sending does not replay existing alerts. An active condition must clear and recur. Clearing a condition, disabling a rule or revoking permission cancels pending messages before submission. A submitted message cannot be recalled.
5. Check **SMS history** for the last 100 results, cancellations and skipped occurrences, with timestamps, source and rule or known automation name. Recipients and text bodies are omitted from this history. A modem result cannot guarantee delivery.

**Example** For a Wi-Fi client going offline, select its device tracker and use the exact state `not_home`, a 15-second delay, a 30-minute cooldown and a short fixed message. For a connectivity binary sensor use `off`. For an unavailable entity use `unavailable`. Thresholds use strict greater than or less than in the entity's current unit. The hold can be 0–86,400 seconds and the cooldown 1–1,440 minutes. Test with a helper first if needed. Enabling a real alert may incur SMS charges.

## Automatic alert discovery

Open **Alerts → View discovered** (**Alerte → Vezi alertele**). Each installation builds suggestions from its own Home Assistant entities, device classes, units and registry. Discovery does not read dashboards or copy another household’s devices, rules or recipient. It works without a floor plan, dashboard YAML, blueprints or external SMS automations. **Every new suggestion starts disabled.**

Use **Filter alerts** to choose a category, or search by device name, integration or entity ID. Categories and source filters appear only when they have rules. **Show more devices** loads another 30 groups. **Show more** expands long groups in batches of 120 rules. Search covers all results, including those outside the first batch. Discovered suggestions do not count toward the 200 custom rules.

| Category | Suggested conditions |
| --- | --- |
| Fire and gas | Smoke, gas or carbon monoxide detected. |
| Water leaks | A moisture sensor reports water. |
| Security | Open doors, gates or windows, unlocked or jammed locks, tampering, glass breakage or a triggered alarm panel. |
| Batteries | A low-battery signal or a battery reading below 20%. |
| Appliances | A problem sensor turns on, a vacuum reports an error, or a supported appliance reports a fault state. |
| Climate | Humidity below 30% or above 70%. Temperature below 5 °C or above 35 °C, with equivalent thresholds of 41 and 95 °F or 278.15 and 308.15 K. |
| Availability | A connectivity sensor turns off or a representative entity becomes `unavailable`. Check the listed entity to see which reading is watched. |
| Home Assistant system | Separate switches for new active, visible Repairs issues and new persistent notifications from other sources. |

Discovery skips hidden, disabled and restored entities and this integration’s own entities. Use **Deco network** for the gateway and mesh. Where several eligible entities share a device, discovery selects one for its `unavailable` check. For an unsupported entity or a different comparison, use **Add alert**.

A discovered entity needs a valid previous reading. A missing entity, an initial reading or a return from `unknown` or `unavailable` straight into an alarm cannot trigger an SMS. Numeric rules also need a previous number in the same unit.

### Review new devices

The **Discovered in Home Assistant** summary shows the number of visible rules, device groups, new groups and hidden suggestions. It also distinguishes enabled discovery rules from active availability conditions. A device can be offline with its SMS alert disabled. One device can have several rules. System events have no device. The first discovery list for each gateway establishes a baseline so existing devices do not all appear as new.

1. Select **View new devices** to see groups detected since the baseline or last review. The summary previews up to three names. Search covers the full list.
2. Select **View discovered** for all groups or **Filter alerts → Linked devices** for groups with multiple visible integrations. Each source retains its own switch, message, delay and cooldown. If two integrations report the same incident, enable just one rule to avoid duplicate SMS.
3. To clear the new labels, return to **View new devices**, clear the search and confirm **Mark all reviewed**. This covers all currently visible new groups, including those beyond the first page. It leaves hidden groups alone and sends no SMS.

Discovery groups entities on the same Home Assistant device. Separate registry entries can link through a shared composite device, a matching network MAC address or a matching manufacturer and serial number. Names, areas and IP addresses alone are insufficient. A second integration joining a known device does not make that device new. Records without reliable identifiers can remain separate. An entity without a registered device can form its own group.

### Filter discovery suggestions

Open **Alerts → Discovery filters** (**Alerte → Filtre de descoperire**). These settings apply to the selected gateway. **Enabled rules and rules with saved edits or timing overrides stay visible.** Filters leave custom rules and pending SMS unchanged. To stop an existing alert, turn off its switch.

| Setting | Default | Effect |
| --- | --- | --- |
| Filter media players | On | Hides `media_player` suggestions in `unknown` or `unavailable` immediately. Also hides likely AirPlay, RAOP, virtual and group players identified by integration, entity ID or name. The state `off` alone does not hide a player. |
| Hide unavailable sources after | Off, 7 days | Hides suggestions for a source after 1–365 consecutive days in `unavailable`. Recovery clears the outage. `unknown` does not count. Home Assistant state timestamps and saved observations estimate the duration across restarts. |
| Exclude by | Empty | Match any selected integration, device, entity or area. Device exclusions apply to individual registry entries within a group. An entity’s own area takes precedence over its device’s area. |

For example, to keep a real AirPlay speaker but hide a retired one, clear **Filter media players**, choose **Entities** and search for the retired entity ID. Check that entity, then choose **Save filters**. This can reveal other players too. Search checks all choices, even when only the first 50 are shown. Use **Excluded only** to review or remove selections in each category. **Reset** prepares the defaults and clears exclusions. Choose **Save filters** to apply or **Cancel** to discard changes.

The dialog reports the saved counts. A suggestion matching several filters counts once, first under explicit exclusions, then media, then prolonged unavailability. The protected count shows matching rules kept visible because they are enabled or edited. If all suggestions are hidden, **Discovery filters** remains available. See [discovery actions](#manage-discovery-with-actions) for programmatic changes.

### Editing while devices change

Automatic refreshes update the source list and counts while keeping your draft, search, day limit and selected exclusions in the open dialog. You can save if an unrelated device changes state or joins the network. Drafts remain in this dialog only. Cancel, leaving the panel or reloading the browser discards unsaved work.

| What changed | What to do |
| --- | --- |
| Another session saved filters | Select **Review changes**. The panel loads the latest settings and keeps your local changes. Check the combined selections, especially the day limit, and select **Save filters**. |
| A source you just selected disappeared | Select **Show missing source**. Uncheck it or wait for it to return. You can still remove a previously saved exclusion for a missing source. |
| The new device list changed while confirming a review | Check the refreshed list and confirm **Mark all reviewed** again. The rejected attempt marks nothing. |
| Home Assistant could not confirm a save | Check the saved settings using **Review changes** before trying again. A lost response can occur after a successful write. |

### Verify alerts with diagnostics

1. Under **Settings → Devices & services → TP-Link Deco SMS**, open the menu for the gateway and select **Download diagnostics**.
2. Open the JSON file and find `data.alerts`. Downloading it never establishes a baseline, reviews devices, changes switches or sends a message.
3. In **Deco SMS → Open overview → Alerts**, select the delay and cooldown button for a rule to see its **Diagnostic reference**. Search `data.alerts.rules` for that reference. You can also paste a reference into the panel search under **All rules**. The administrator action `list_alerts` includes `diagnostic_ref` for each rule.

| Section under `data.alerts` | How to read it |
| --- | --- |
| `entity_alerts` | Check the number of available rules, native alerts, monitored binary sensors, selected rules and missing selections. |
| `summary` | Compare `review_required` (draft count), `enabled_alerts` and counts by severity. `active_alerts`, `pending_alerts` and `missing_alerts` concern enabled rules. |
| `discovery` | Compare visible, enabled, hidden and protected rules, device groups, new devices, linked devices and exclusion counts. `active_availability` counts visible matching availability conditions, including disabled ones. `hidden.media` counts suggestions hidden by the media filter. |
| `rules` | Includes entity alerts, all custom rules and drafts plus enabled or edited rules from other sources. A row with `review_required: true` cannot send SMS. Each row has a reference, source, severity, delay in seconds, cooldown in minutes and status flags. Unedited, disabled suggestions contribute to the discovery counts. |

For a rule, `missing` means the panel cannot find a source or definition. An enabled rule also has `source_missing`, which uses the same checks as the missing-source sensor and can indicate a temporarily unusable reading. An unavailable state can itself match an offline rule. `pending` means a send is waiting or in progress. `definition_changed` means the live definition differs in severity or timing from what was enabled. The report shows the settings currently used for delivery.

References remain stable for the same rule and gateway across restarts. The report omits private labels, entity IDs, exclusion values, recipients, messages and alert history. Review it before sharing because timing, counts and activity may still be sensitive. If the alert section reports `status: unavailable`, check that the integration has loaded and retry the download.

### Example for a battery sensor

1. Select **Batteries** and find the sensor by entity ID. Check that the rule compares a percentage. A binary low-battery signal has a fixed state and no editable threshold.
2. Choose **Edit**. Set **Below (%)** to `25`, **Delay (seconds)** to `60` and **Cooldown (minutes)** to `30`. Choose a severity and a short fixed SMS such as `Replace the kitchen sensor battery`. Select **Save alert**.
3. Switch on that rule. Check the recipient, condition, timing and SMS text before confirming. A change from 25% to 24% starts the timer. A return to 25% during the delay cancels it. If the battery is already below 25% when enabled, it must first recover and then drop below 25% again.

Numeric comparisons use the displayed unit and exclude equality. Percentage thresholds accept 0 through 100. New critical suggestions start with no delay and a five-minute cooldown. Availability suggestions start with a 15-second delay. All other suggestions start with no delay. The default cooldown for noncritical suggestions is 15 minutes. When changing severity, check the timing fields as well.

**Edit → Save alert** and **Edit → Restore defaults** both switch the rule off until you review and enable it again. To change only the timing while keeping the switch as it is, use the separate [timing editor](#alert-timing). An enabled rule keeps its approved SMS text when a friendly name changes. If an entity ID, device identity or measurement unit changes, check **Source missing**, turn off the obsolete rule and review any replacement.

### Entity alerts

Open **Deco SMS → Open overview → Alerts → Entity alerts**. Each new switch starts off. Select a rule, review the SMS and choose a delay and cooldown. Check for automations that already send an SMS for the same condition.

- **Native alerts.** An existing [Home Assistant Alert](https://www.home-assistant.io/integrations/alert/) entity appears automatically. A change from `idle` to `on` can start a countdown. In this domain `off` means acknowledged. It cancels pending delivery. Turning that occurrence back on does not send a second message. The alert must first return to `idle`. Native repeat intervals do not cause repeated Deco messages.
- **Ordinary binary sensors.** Supported device classes appear under **View discovered**. For other sensors create a custom rule for the desired state. No special attributes or separate software are required.
- **Monitored problem sensors.** Registered binary sensors can opt in to a more detailed alert lifecycle using the public state attributes below. These appear under **Entity alerts**. Their default visibility on automatically generated dashboards does not affect the alert switch.

A first observation, startup, reconnection or restored state never starts a countdown. Acknowledgement, recovery or a missing source cancels delivery before submission. A direct offline monitor also cancels when its source entity recovers. Once the gateway accepts a message it cannot be recalled.

The panel displays the latest sensor description. Updating it during a countdown or while waiting for the modem keeps the original deadline, approved text and cooldown. A change to the recipient, the configured timing or the source identity still cancels the pending SMS.

#### Existing selections

| Starting point | Behaviour |
| --- | --- |
| v0.1.7 including panel repair 1 | Existing approvals, timing and cooldown history carry over. Keep the integrations that supply selected sensors installed. Check the missing count after restart. |
| Saved rule from v0.1.4 or the local v0.1.6 build | The saved selection binds only when one registered problem sensor has the matching settings key, opaque alert ID and original source entity. The original message, severity, delay, cooldown and previous send time stay in place. A matching rule keeps its diagnostic reference. |
| No matching entity, conflict or invalid data | The original selection stays saved and paused. See **Settings → System → Repairs** and the missing count. Restore the original entity or disable the old selection and explicitly review a replacement. No matching by name. |
| v0.1.5 already started | That version discarded the original condition when creating disabled drafts. Review each draft and select an equivalent entity alert or save a direct custom condition, then enable it separately. A same-entity suggestion may have a different trigger. Delete redundant drafts only after verification. |

The administrator action `list_alerts` reports `entity_alerts` counts for `rules`, `native`, `binary`, `enabled` and `missing`. The first three count valid available candidates. Enabled includes suspended selections. Rows marked `review_required` only accept `save` with an explicit condition or `delete` via `set_alert`. Use a separate `toggle` to enable a reviewed rule.

#### Optional public problem sensor attributes

Any integration may publish these state attributes on a registered `binary_sensor` of device class `problem`. No provider-specific service, domain, imports or files are used. Use a unique and persistent registry identity. The SMS integration never derives a provider's rule ID from a rule or label.

| Field | Contract |
| --- | --- |
| `alert_monitor` | Boolean `true` opts the sensor into entity alerts. |
| `source_entity_id`, `alert_id` | Original monitored entity ID and a stable opaque condition ID. |
| `acknowledged`, `occurrence_id` | Active is `on`, false and a nonempty occurrence string. Acknowledged is `off`, true and the same string. Cleared is `off`, false and null. Reopening retains the same occurrence. A new incident gets a new ID. |
| `severity`, `alert_name`, `description` | Optional presentation. Severity is `critical`, `warning` (default), `unavailable` or `info`. |
| `offline` | Optional boolean. Use true only when the original entity going offline is the trigger. |
| `matches` | Optional list of exact-state overlap hints such as `[{"condition":"equals","value":"on"}]`. Use only equivalent triggers. |

The sensor should report unavailable before it has evaluated its source. For migration only, a registered unique ID identical to an old SMS setting key can claim that setting subject to the identity checks above. After binding, the Home Assistant registry entry identifies the approved sensor across entity renames. A recreated registry entry cannot inherit that approval automatically. Conflicting claims suspend the selection.

Equivalent discovery suggestions are suppressed using exact overlap hints. Previously configured suggestions remain visible and pause while their verified equivalent is enabled. Custom rules, user automations and other notification channels remain independent. Check for overlap after changing a source.

### System events and privacy

System rules listen for new events only while enabled. Existing notices and issues, updates and dismissals do not trigger SMS. The integration excludes its own Repairs issues and notification IDs beginning with `deco_sms_`, `deco_bulk_` or `tplink_deco_sms`, including bundled preview notices. Multiple events for one pending rule share a single SMS. If all clear before submission, the pending alert is cancelled.

The SMS uses the reviewed fixed text. Notification bodies and repair details stay in Home Assistant. Suggested entity messages can include a friendly name or entity ID, so replace private labels before enabling a rule. The system notification switch covers all eligible new persistent notifications. For one specific notification ID, use the [selected notification blueprint](ALERT-BLUEPRINTS.md#selected-home-assistant-notification) and leave the broad switch off.

## Alert timing

Open **Alerts**. Expand a group or search for the device. Select **Delay … · Cooldown …** beneath an alert to edit its timing. In Romanian, open **Alerte → Întârziere … · Pauză …**. The switch keeps its current setting. You can set timing before enabling an alert. **Restore defaults** removes a built-in rule’s override.

| Alert type | Initial delay | When the timer starts |
| --- | ---: | --- |
| Offline or unavailable | 15 seconds | When the enabled rule detects the condition |
| Critical, including critical offline rules | 0 seconds | As soon as the source confirms the alarm |
| Other built-in rules | Existing rule default | When the rule triggers |
| Existing custom rules | Previously saved value | On the next matching transition |

Previously enabled built-in rules receive these defaults unless you saved a timing override. A critical classification takes precedence when both categories apply. Existing custom settings, recipient, permissions, alert switches, prior attempts and cooldowns are retained. The upgrade never enables an alert or repeats an already active condition.

- **Delay** accepts 0–86,400 whole seconds. A zero delay skips the countdown. Home Assistant still needs to detect the event. Gateway access, the shared ten-second spacing between SMS submissions and carrier delivery can add time. Changing this delay does not affect the time it takes a vacuum or a monitored Wi-Fi client to be detected as offline.
- **Cooldown** accepts 1–1,440 whole minutes per rule. It starts when an attempt enters the gateway submission path. A repeat within that interval is recorded as skipped. An alert that stays active does not generate periodic reminders. An occurrence cancelled before submission does not start a cooldown.
- **Pending SMS** shows the remaining seconds, then the queue or submission status. The countdown runs in Home Assistant and continues if you close the panel. Clearing the condition, disabling the rule, changing its timing or changing the recipient cancels the unsent occurrence. After submission starts, an SMS cannot be recalled.
- **SMS history** shows the trigger time, submission time and timestamped outcome when available. Submission time records the handoff after the gateway lock and final checks. Cancelled or skipped alerts have no submission time. Earlier records keep their original timestamps. The modem's **Sent** result does not confirm delivery to a phone. Pending timers are never replayed after a restart.

For example, if an offline popup appears at 09:00:00, the default countdown ends at 09:00:15. Reconnecting after 10 seconds cancels that attempt. If the device remains offline, the alert can proceed to the gateway. Saving timing settings while the countdown is running cancels the pending attempt and applies the new timing to the next trigger.

### Network alerts

Under **Alerts**, filter by **Deco network**, expand the severity and switch on the individual rules you want. New rules are off by default. You can enable a conditional rule ahead of its first reading. A missing or unreadable value alone cannot trigger it. Each network rule starts with a 15-minute cooldown that you can change independently.

| Severity | Individual choices |
| --- | --- |
| Critical | Wired internet lost, 4G backup failed, SIM missing or locked, 95% of data used, monitored client offline. |
| Warning | Switched to mobile backup, 80% of data used, new device observed, CPU or RAM at least 90% for 120 seconds, unprotected guest Wi-Fi, node offline for 15 seconds by default, satellite backhaul changed from Ethernet to Wi-Fi. |
| Information | Wired internet restored, monitored client reconnected, monitored client moved to another Deco, firmware update available. |

- Status transitions require reliable observations. A wired outage and a switch to mobile backup are separate events. Enabling both can generate two messages. Check for overlap with the original Ethernet and cellular WAN rules, the router’s own allowance SMS and any existing automations.
- A locked or missing SIM cannot send its own warning. Home Assistant posts a persistent notification for detected gateway and SIM failures when sending or alerts are in use. A failed or unconfirmed submission also creates a local notice. There is no automatic resend. Keep another notification channel for critical incidents.
- The allowance warnings need a positive, applicable limit and a known crossing. They remember each threshold across restarts. A later billing period with the same billing day and a lower usage counter clears the warnings. For an unreported or manual reset, use **Rearm data warnings** on the gateway in HA after usage drops below the threshold. This clears only local alert memory. It sends nothing and leaves the Deco counter unchanged.

### Monitor individual devices

1. In **Clients**, find a connected device, expand **Details** and choose **Monitor device**. This creates a presence tracker, last-seen sensor and supported client sensors. Use the same device’s **Stop monitoring** button to disarm its three built-in alerts. Previously collected Home Assistant history remains. Monitor it again to select fresh rules.
2. In **Alerts**, enable offline, reconnected or changed-node messages separately for that device. A disconnection requires at least two complete polls and the configured delay after the first absence (180 seconds by default). At a 300-second refresh, this can take another five minutes after the first miss. Consider normal sleep behavior before monitoring a phone.
3. The first valid list establishes a baseline. Lost, partial and suspiciously large drops in client lists suspend presence decisions. On recovery a fresh baseline prevents a burst of messages. One alert can cover several new clients in one poll. The list remembers up to 4,096 opaque IDs. A randomized MAC can appear as a new device. A first observation alone says nothing about authorization.
4. Where returned, client readings include upload and download, network, connection type, node, link rates, signal in dBm, isolation, steering, preferred node and band, bandwidth limits and remaining priority. Individual Home Assistant entities are created for monitored devices to keep the registry manageable.

### Sources and limits

- **Deco network** also offers signal below 25% after 120 seconds, unread count above zero, SIM ready, Ethernet WAN offline and cellular WAN enabled where the relevant entities exist. An unread count alert fires on the change from zero to positive. Use incoming events for each new message.
- **TrueNAS** watches available severity counters on compatible alert sensors. A counter rising from zero to positive can trigger once. An increase while already positive does not retrigger. **Information** also supports custom rules.
- **Reminders** lists automations whose name or entity ID contains a recognized notification or alert term, including “Notificare”. These optional Information rules send the name when the selected automation starts its actions while enabled. Manual runs also count. Merely switching on the automation does not send anything. It continues to use its original notification channels. The SMS signals the start of the automation and cannot confirm the outcome of its actions. Review the automation before enabling this option.
- **Custom** monitors state changes. Saved rules, fixed texts, selected switches, cooldowns and history are local to the gateway. Missing internal sources do not send. Disable orphaned rules and select replacements if a source changes identity. Review the selection after upstream changes. No SMS is sent just for saving.
- The gateway serializes submissions and spaces pending alerts at least ten seconds apart. A stale queued alert expires after five minutes of waiting. There is no automatic resend. The SIM, Home Assistant and the main Deco must be operational and reachable. Retain the original app and local alarms for urgent events.
- For separate outgoing automations, allow **External SMS automations**. Only enable this if you want scripts, blueprints or `notify.send_message` to send independently of the switches. Broad notification targets may then send SMS. See [ALERT-BLUEPRINTS.md](ALERT-BLUEPRINTS.md). No blueprint or dashboard YAML is required for the built-in alerts. The optional device-state blueprint defaults to a 15-second delay for new offline automations. It has no severity field. Choose zero for immediate alerts in that blueprint. The panel leaves existing blueprint installations and external automations alone.

## Manage SMS

Open **SMS → Inbox** and open an individual unread message to request a read acknowledgement on the Deco. Background polls and list views leave it unread. **Mark all as read** requires confirmation and checks the unread total, with a limit of 128 unread messages within 32 pages of eight. **Delete SMS** permanently removes a single selected inbox or sent item after confirmation. The integration checks the ID and timestamp, changes the item once and reads it back. If the gateway cannot confirm the result, refresh the mailbox before trying again. These changes require explicit unlocked SMS v1 support.

For incoming events, enable **Check inbox and emit incoming SMS events** in **Reconfigure**. In **Configure**, use **Separate inbox interval** to set 60–3600 seconds, or use 0 to keep the mobile poll interval. A shorter interval increases router requests. The first successful poll establishes a baseline. Later polls check up to 32 recent messages. Long outages, restarts or large bursts can cause missed events. The optional incoming blueprint creates a local notification.

## Local web telemetry

New installations start with both web readers off. On upgrade, keep the existing gateway and satellite settings. Reconfirm a changed certificate only after independently checking the target.

### Optional local web readings

The main local connection remains independent of the separate `tplink_deco` integration. Web readings start **off**. If the primary protocol cannot read CPU or RAM, or some clients lack traffic figures, the integration can try the same Deco's local web interface. Firmware support varies. The option uses the existing owner's password with the Deco web login. Signing in may disconnect another web administrator.

1. Go to **Settings → Devices & services → TP-Link Deco SMS → Configure**. Choose **Local web readings for CPU, RAM and client traffic**. Leave the existing app connection and SSH port unchanged. Router control permission is unnecessary.
2. Prefer **HTTPS with certificate pinning** on port 443. Check the displayed SHA-256 certificate fingerprint against the gateway certificate from a trusted connection before accepting. A certificate change stops requests before credentials are sent. There is no automatic switch to HTTP.
3. If an older Deco exposes only HTTP, the **Legacy HTTP** option requires a separate confirmation. This mode uses the Deco login protocol on port 80. HTTP cannot verify the server's identity. Use it only on a trusted private network. Neither mode follows redirects or uses a proxy.
4. Save, wait for a normal poll and check **Overview → Network activity** and **Router → Diagnostic checks**. Compare CPU and RAM with the main Deco’s web page. The fallback can fill missing main-node values. For a satellite, use the separate HTTPS option above. Client traffic is filled only for matching devices currently online in both lists. Unrecognized or incomplete responses never create clients.
5. If credentials are rejected or the certificate changes, verify the router and account before trying again. Save **Off**, then re-enable to confirm the connection again. An authentication failure suspends web login for that reader session. Pausing mesh monitoring also stops these reads. Web failures leave native polling, cellular readings and SMS handling available.

Home Assistant installs the standalone Python library [tplink-deco-api 2.2.0](https://github.com/roquerodrigo/tplink-deco-api) on Python 3.14 and above. The integration uses a dedicated direct transport and limits logged-in requests to reading performance and the client list. Session cookies and tokens stay in memory. Web status, check times and traffic counts are available in diagnostics. The web option adds no router commands, additional password fields or SMS permissions.

### Optional satellite CPU and RAM

1. Allow one complete mesh poll after restarting. Open **Settings → Devices & services → TP-Link Deco SMS → Configure**.
2. Under **CPU and RAM for a Deco satellite**, choose **Select and verify a satellite over HTTPS**. Select the intended online satellite. The addresses come from the gateway's current authenticated list. The integration performs no LAN scan. If no eligible address is reported, leave the option off.
3. Independently verify the satellite IP and the SHA-256 fingerprint of its HTTPS certificate on port 443, for example through a trusted browser connection to that device. Cancel if you cannot verify the device. Only confirmation enables use of the saved owner password on this satellite. A web login may interrupt another administrator.
4. Check **Router → Diagnostic checks** and the satellite's own card on Overview after the next successful read. The first valid measurements register CPU and memory sensors under that satellite's Home Assistant device. The satellite never inherits the main Deco’s measurements. No client list is requested from the satellite.
5. Choose **Off** in the satellite setting to revoke access. If the satellite IP, certificate or gateway identity changes, verify the device again before selecting it. Pausing mesh monitoring also stops these requests.

This release supports one explicitly selected satellite. It must report a unique private IPv4 address and an online satellite role and must provide its own compatible HTTPS web interface. The satellite session is independent of the main web session and never falls back to HTTP. An unsupported satellite does not prevent gateway monitoring or SMS polling. Live support on a specific satellite firmware and the number of traffic measurements remain unverified.

### Polling order and session recovery

1. The main Deco finishes its local web requests before the selected satellite starts. Each unit keeps its own session, address and certificate pin. The satellite only supplies its own CPU and RAM.
2. Each CPU/RAM request has a 10-second limit. If this read times out, disconnects or returns an unsupported result, the gateway still tries the client table when native speeds are missing. The optional web client table has a separate 25-second budget per attempt. Connecting and sending each allow up to 15 seconds. Waiting for response headers or the next chunk of data allows up to 22 seconds. Each step uses at most the remaining budget. Login and CPU/RAM have their own limits.
3. If a reused session returns Deco API error `-1` during either read, that unit signs in again once and retries only the failed read. A second `-1` or a `-1` on a newly established session retires that session for the next eligible poll. The integration does not retry credential or certificate rejection, replay successful reads, resend SMS or repeat router commands during recovery.

Open **Router → Diagnostic checks**. Compare the next two or three automatic refreshes. The panel reports the last check for each unit, per-request timing, recovery following `−1` and the outcome of each read. A partial gateway result can contain current client rates even when CPU and RAM time out. Recovery time is included in the affected read's duration. In downloaded diagnostics, look for `web.performance_timeout_seconds`, `web.performance`, `web.traffic` and `web.satellite_performance`. After a renewal, `recovery_phase`, `recovery_trigger_code`, `recovery` and `recovery_ms` describe the retry. Satellite recovery fields have the `satellite_` prefix.

#### Checking a slow client table

In **Router → Diagnostic checks**, compare the web traffic duration with the number of clients reporting both upload and download. A response that takes 20 seconds can now fill missing rates. The gateway still has to return data for those clients. When the primary protocol already covers every client, the web traffic read is skipped.

A timeout discards the incomplete table. Current native rates remain available. The integration waits for the next eligible poll before asking again. As with other gateway operations, a queued SMS can wait for an in-progress read to finish. Alert delay and cooldown settings are unchanged.

Downloaded diagnostics include the following fields under `web`.

| Field | What to check |
| --- | --- |
| `traffic` and `traffic_ms` | Outcome and elapsed milliseconds, including any session renewal |
| `traffic_connect_timeout_seconds` | Maximum wait for connection or request transmission |
| `traffic_timeout_seconds` and `traffic_limit_seconds` | Maximum wait per read and budget per attempt |
| `traffic_timeout_stage` | Only present on a traffic timeout. `headers` means the gateway did not finish sending the response headers in time. `body` means the data did not finish arriving. Other stages are `prepare`, `connect`, `send`, `decode` and session renewal (`login`). |

Check `mesh_details.traffic_coverage.both` against `mesh_details.traffic_coverage.clients` for current coverage. Values marked **Cached** do not count as fresh readings. A separate `performance` timeout concerns CPU and RAM.

### Last valid readings

- **Overview** and **Clients** label each retained value **Cached** or **Memorat** and show the time of its last successful poll. CPU, RAM, their gateway averages, download and upload expire independently after two configured poll intervals plus 120 seconds. With the default five-minute interval the maximum age is **12 minutes**. An unsuccessful read cannot extend it. A fresh zero immediately replaces an earlier value.
- In Home Assistant, retained sensors expose `cached: true`, `last_valid` and `cached_until` in UTC. Fresh readings have `cached: false`. Use the `cached` attribute in your own automations to require live data. Recorder can store the numeric state and its attributes. The integration's charts leave gaps for cached readings. Built-in SMS rules and smoothing use current readings only.
- **Clients** counts only current rates in the coverage bars and source totals. The separate cached count includes clients with at least one held direction. For example, 33 clients measured in both directions and 59 clients with cached speeds still means 33 of 92 currently measured. Earlier rates never complete a live total. A previous total can be shown with its timestamp only while its membership stays the same.
- Only clients confirmed in a complete current list can show retained speeds. Departed clients, offline satellites, identity changes and untrusted endpoints lose their corresponding fallback values. A stale gateway, pause, reload or web permission change clears the memory cache. It never restores presence, changes a switch or creates an event.
- In diagnostics, compare `mesh_details.traffic_coverage` with `telemetry_cache`. The latter reports counts, gateway field names and the next expiration without client identities. In `get_overview`, `mesh.cached` and each affected node or client’s `cached` map contain Unix timestamps keyed by field. A dash means no valid reading is available.

| Web result | Meaning |
| --- | --- |
| `reused` | An existing web session was used. |
| `skipped` | No request was made for this step. Readings may already be complete, or a preceding failure prevented the step. |
| `timeout` | The request exceeded a time limit. |
| `connection_error` | The connection failed or the HTTP response was interrupted. |
| `http_error` or `router_error` | The HTTP server or Deco API returned an error. Check the code for this step. |
| `incomplete`, `invalid_response` or `no_data` | The result was incomplete, unsafe to interpret, or contained no additional measurements. |
| `certificate_changed`, `address_changed` or `auth_failed` | Check the selected device and its credentials before confirming a new connection. |

## Interpreting mesh and firmware readings

**Router and firmware.** Check **Router → Diagnostic checks** over two or three normal polls. If a scheduled poll starts just before the five-minute deadline, it can now refresh up to two seconds early. A long client read crossing the deadline no longer discards the previous readings. The panel marks retained fields as cached and shows the latest router check and the last confirmed firmware check separately.

- Router values can survive an interrupted read for the longer of five minutes or one configured poll interval, plus 60 seconds. Each field expires separately. An unsuccessful block-list refresh cannot authorize a client switch.
- Firmware availability keeps its last confirmed yes or no for up to twice that base interval plus 60 seconds. At the default settings the limits are six minutes for normal fields and eleven minutes for firmware, evaluated when a poll completes. A cached result cannot trigger a new firmware alert.
- A locked or removed firmware capability, a changed gateway, paused monitoring or a lost gateway session invalidates earlier readings. A clock rollback starts a new alert baseline. A firmware version can remain unknown when different models report different versions. The integration never installs firmware.

**Client traffic.** Open **Clients** to compare the number of online devices, matching speed-table rows and measured download and upload rates. **Details** identifies the source for each direction. A real zero is retained. A current network total for a direction requires complete coverage and consistent client counts. See the cache rules above for labeled historical values. A partial speed table has no effect on presence or offline events.

## Polling and recovery

| Area | Behavior to check |
| --- | --- |
| Client polling | A large client list has up to 15 seconds per wait and 18 seconds total, within a 40-second session limit. Other primary protocol requests use 8-second waits. The optional web reader has separate limits. |
| X20 CPU and memory | For eligible X20 and X20-4G gateways on device API v5, a filtered local resource read can recover missing main-node values. A second read can supply missing measurements from reported idle CPU and free memory. Only matching node IDs qualify. |
| Wired internet and 4G backup | On supported router-mode profiles the next refresh after discovery checks the regular WAN link and IP status when dual-WAN state is absent. The active path also needs evidence from the main Deco. |
| Firmware | Component v4 uses the firmware list read used by v3. A list can contain separate versions for different models. Version and update availability stay unknown when the reply is inconclusive. The integration does not install firmware. |
| Client counts | The main total comes from the current connected-device list. A separate node total is shown only when every node provides its own count. The traffic table is matched independently by device. |

**Check the count used in existing automations.** On firmware without independent node totals, some older versions could populate both total sensors from the same list. Use **Discovered clients online** for the current number of devices. **Reported clients** and **Client count difference** may be unavailable on this firmware. Their entity identities are unchanged. The Clients tab shows the source of the total and how many discovered clients also have traffic records. Idle devices may lack records. Optional traffic record counts can be enabled in the entity registry.

**Timeout recovery.** At the default 300-second refresh, the first client-list timeout schedules a fresh, read-only poll after 30 seconds. A manual or scheduled poll supersedes it. A continued failure waits for normal polling until a successful client list resets the retry. With refresh intervals below 120 seconds the regular schedule already provides recovery. The integration never resubmits an SMS or router operation. Enabled alerts and inbox monitoring follow their normal rules during each poll.

During a primary client-list timeout, the panel labels the last complete count with its time for up to two intervals plus one minute. This display is held in memory only. Unconfirmed presence and traffic entities are unavailable. The first complete list establishes a fresh baseline without emitting a burst of disconnect or reconnect events.

**Validate after restarting.** Leave the existing separate Deco integration disabled if desired. Check **Overview → Polling health** after two normal refreshes. Compare **Clients** against the app. In **Cellular**, look for the active path and its source. Active LTE requires explicit evidence. A cable connection, signal percentage or configured backup alone cannot prove which path is in use. Keep an independent alert channel until real failover has been observed. There is no need to change your router configuration or force a failover during installation.

**Diagnostics.** The configuration entry diagnostics include `client_recovery`, `mesh_details`, `resource_rejections`, `supplemental_wan`, `master_link`, `firmware` and router read errors. A rejected CPU or supplementary WAN query is suppressed until the integration reloads. A temporary transport timeout leaves the read eligible for a later poll. Unsupported measurements remain unknown. No private WAN addresses, subscriber numbers or client lists are included in these sections.

## Troubleshooting

For an unavailable **New message** button, check sending permission, gateway connectivity, SIM status and SMS interface. The integration supports an unlocked v1 mailbox or a compatible ID-only backup profile with a validated Sent read. A working unread count does not establish sending capability. Conversation-style SMS v2 and hy_sms are unsupported. For a missing sidebar panel, check administrator access and restart Core after replacing the folder. Check integration diagnostics for `panel_registered` and the last read outcomes. For missing graphs, verify that history is enabled for the relevant sensors.

## Actions, events and privacy

Open **Developer Tools → Actions** as an administrator. The eleven integration actions use the `tplink_deco_sms.` prefix. Select an entry when using multiple SIM gateways.

| Action | Purpose |
| --- | --- |
| `list_gateways` | Read loaded gateway IDs, permission and capability information. |
| `get_overview` | Read the current mobile, entity and local mesh snapshot. |
| `get_sms` | Request `inbox` or `outbox`, 1–8 rows. Use the last ID as `from_id` for older messages. |
| `send_sms` | Submit a single `message` to `to`. Automations require sending permission and external automation opt-in. |
| `list_alerts` | Read available rules, discovery groups and filters, settings, pending stages, due times, server time and recent history for the selected gateway. |
| `set_alert` | Save or delete a custom rule, toggle a switch, change timing, [configure a discovered alert](#configure-a-discovered-alert) or [manage discovery](#manage-discovery-with-actions). |
| `mailbox_action` | Mark read, mark all read or delete one confirmed SMS as administrator. |
| `send_status` | Check an existing `message_id` without submitting a new SMS. |
| `router_info` | Read supported router details on demand. |
| `client_controls` | Request short-lived client choices for the administrator panel. |
| `router_command` | Submit a single confirmed router operation. Use the panel to select the target and see warnings. |

- `tplink_deco_sms_client_event` carries `entry_id`, opaque `client_id`, `timestamp` in Unix seconds and `event`. The event is `first_seen` for newly observed clients or `connected`, `disconnected` or `roamed` for monitored clients. A roam also carries `previous_node` and `node`. These events do not need SMS permission. Polling can miss brief changes.
- Monitored device labels, state history and notification text can be visible in Home Assistant and its backups. The network monitor stores opaque IDs, last-seen timestamps, allowance state and SMS status metadata. No message bodies or phone numbers are stored by the network monitor.
- `tplink_deco_sms_received` includes `entry_id`, `message_id`, `timestamp` in Unix seconds and `unread`. **Include sender and text in HA events** adds `sender` and `content`. Keep this off unless needed.
- `tplink_deco_sms_send_result` includes `entry_id`, `id`, `status`, `state_code`, `reason_code` and `saved` on a returned send result or status check.
- Mailbox bodies and numbers stay out of entity states and the integration diagnostics download. Home Assistant configuration and backups contain credentials and saved recipients. Service responses, traces and event listeners can expose sensitive text, numbers, network names and client details. Review diagnostics before sharing. Avoid using message contents as commands.

### Manage discovery with actions

As a signed-in administrator, run `tplink_deco_sms.list_gateways` to find the gateway’s `entry_id`. Pass it to `tplink_deco_sms.list_alerts`. Review the returned `discovery` object before changing anything.

- `settings` contains the complete filter configuration. `choices` lists the available ID and name pairs for each exclusion type. Use each selected `id` once in its corresponding list. Previously excluded sources remain removable even when missing.
- `devices` lists visible groups with `id`, `name`, `integrations` and `new`. Match a discovered rule’s `device_key` to this group ID. Use `choices.devices` for device exclusions, since those IDs refer to individual registry entries. The rule’s `integration` identifies its source when available.
- `hidden` reports counts by `excluded`, `media` and `unavailable`. `protected` counts matching suggestions that stayed visible. `filters_revision` tracks saved settings and `review_revision` tracks new device groups. Use the complete opaque `revision` for actions.

To hide unavailable suggestions after 14 days, copy the current `discovery.settings` into `rule` and edit the two availability fields. The example assumes no existing exclusions. **Saving replaces all filter settings.** Keep any IDs you still want excluded. Use `rule: {}` only to reset all filters.

```yaml
action: tplink_deco_sms.set_alert
data:
  entry_id: "YOUR_GATEWAY_ENTRY_ID"
  operation: filters
  preview: "CURRENT_DISCOVERY_REVISION"
  rule:
    filter_media: true
    hide_unavailable: true
    unavailable_days: 14
    integrations: []
    devices: []
    entities: []
    areas: []
```

For **Mark all reviewed**, send only `entry_id`, `operation: review` and `preview`. Both operations require `discovery.revision` in `preview` and reject extra fields such as `id` or `enabled`. Filter saves check the saved settings and validate selected IDs against current choices. Reviews check the new groups and their linked identities. After a conflict or an upgrade, run `list_alerts` again and review the affected changes before retrying. Neither operation changes rule switches, resets a pending delay or sends SMS.

Discovery stores filter selections, opaque device identifiers and outage timestamps locally per gateway. Each exclusion list accepts up to 16,384 IDs. The lists of known sources and ongoing outages also retain up to 16,384 entries each. On very large installations, an older device can reappear as new. Registry names and entity IDs can identify household devices. Check action responses and traces before sharing.

### Configure a discovered alert

Use **Developer Tools → Actions** directly as a signed-in administrator. Run `tplink_deco_sms.list_gateways` to find the gateway’s `entry_id`, then `tplink_deco_sms.list_alerts` with that ID. In `rules`, choose a row with `source: discovery`. Check its `category`, `entity_id`, `condition`, `value` and any `unit`. Use the returned rule `id` for changes.

For the [battery example](#example-for-a-battery-sensor), choose a `below` rule with unit `%` and replace both placeholders in the Actions YAML editor. This saves the settings and turns the rule off. It sends no SMS.

```yaml
action: tplink_deco_sms.set_alert
data:
  entry_id: "YOUR_GATEWAY_ENTRY_ID"
  id: "YOUR_DISCOVERED_RULE_ID"
  operation: configure
  rule:
    severity: warning
    message: "Replace the kitchen sensor battery"
    value: "25"
    hold_seconds: 60
    cooldown_minutes: 30
```

- **Configure** requires all four fields `severity`, `message`, `hold_seconds` and `cooldown_minutes`. For `above` and `below` only, also supply `value` as a numeric string without a unit. The severity choices are `critical`, `warning`, `unavailable` and `info`. The source and comparison stay fixed. Send `rule: {}` with `operation: configure` to restore all defaults and switch the rule off.
- **Timing** uses the same `entry_id` and `id` with `operation: timing`. Include only `hold_seconds` and `cooldown_minutes` in `rule`, or use `rule: {}` to reset a built-in rule’s timing. This leaves its switch and message unchanged.
- **Enable** the reviewed rule from the panel. For `operation: toggle` with `enabled: true`, you can copy the latest `preview` from the reviewed row into `data` alongside `id`. The panel includes it automatically so a change to the suggestion stops confirmation until you refresh and review it again.

## Credits and licensing

Original project code is provided under the [MIT license](LICENSE). The local transport adapts [mthsg/pydeco](https://github.com/mthsg/pydeco) under its [own MIT notice](LICENSE.pydeco). SMS and cellular interoperability work included studying TP-Link Deco for Android 3.8.145 (994). See the [technical provenance review](https://github.com/Kosztyk/tplink_deco_sms/blob/main/docs/PROVENANCE.md) and [third-party notices](https://github.com/Kosztyk/tplink_deco_sms/blob/main/THIRD_PARTY_NOTICES.md) for the review scope, dependencies and software references.

[TP-Link SMS guide](https://www.tp-link.com/ro/support/faq/3081/) · [Release history](https://github.com/Kosztyk/tplink_deco_sms/releases) · [Test instructions](https://github.com/Kosztyk/tplink_deco_sms/blob/main/TESTING.md)
