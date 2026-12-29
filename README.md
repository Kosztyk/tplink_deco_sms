<p align="center">
  <img src="https://raw.githubusercontent.com/Kosztyk/tplink_deco_sms/main/custom_components/tplink_deco_sms/brand/icon.png" width="92" height="92" alt="Deco SMS icon">
</p>

# TP-Link Deco SMS

**Local mesh monitoring, device tracking, router controls and LTE diagnostics for Home Assistant.**

See which Deco each device uses, how much traffic it generates, and whether your internet connection has switched from Ethernet to mobile backup. Track CPU and memory on individual nodes, compare Wi-Fi bands, manage guest access and use the gateway’s SIM to send and receive SMS.

Home Assistant talks directly to your Deco on the local network. **You can leave SMS sending off** and still use network sensors, presence tracking, connection events, history and router diagnostics.

**Automatic alert discovery** finds supported devices in your own Home Assistant installation. Open [Alerts](#automatic-alert-discovery) to set up a leak warning, a low battery reminder or a device offline message. No dashboard setup is required.

> [!IMPORTANT]
> **Upgrading with existing SMS rules?** Check **Alerts → Entity alerts** and **Settings → System → Repairs**. Matching selections keep their original approvals and timing. Missing selections remain paused. Review any disabled drafts left by v0.1.5. [Read the migration guide](custom_components/tplink_deco_sms/README.md#entity-alerts).

[![Validation](https://github.com/Kosztyk/tplink_deco_sms/actions/workflows/validate.yml/badge.svg)](https://github.com/Kosztyk/tplink_deco_sms/actions/workflows/validate.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-146b68)](LICENSE)

[Compatibility](#compatibility) · [Install](#install) · [All sensors in English and Romanian](docs/ENTITIES.md) · [Router controls](#router-controls) · [Automations](#home-assistant-automations) · [Alerts](#alerts-and-sms) · [Operator guide](custom_components/tplink_deco_sms/README.md)

## Explore your network

Open **Deco SMS** in the Home Assistant sidebar as an administrator. The built-in panel supports English and Romanian and needs no dashboard YAML. If you have several gateways, select the one you want to inspect.

On **Deco units**, choose **Open overview** on the main Deco or a satellite. Overview puts that unit first. All six tabs still use the same gateway, SIM and alert settings. Choose **Deco units** to return. If mesh monitoring is paused or no units have been reported, open the gateway card to reach the same controls.

**Show MAC addresses** is off by default. When available, unit addresses are shown for up to one minute. They disappear when you leave the page. Hide them before sharing a screenshot.

| Panel | What you can do |
| --- | --- |
| **Overview** | Check online nodes, total traffic, CPU and RAM. Compare the last successful node and client polls, response times, errors and timeouts. |
| **Clients** | Search connected devices, filter by network or band, inspect traffic coverage and see when monitored devices joined, disconnected or moved between Decos. |
| **Router** | Check channel recommendations, guest access, DHCP usage, WAN link speed, security incidents and firmware updates. Manage supported settings after opting in. |
| **Cellular** | Identify the active internet connection, investigate a failover, compare LTE signal readings and track the remaining data allowance. |
| **Alerts** | Discover local sensors, choose individual rules, edit messages and thresholds, follow countdowns and review the last 100 outcomes. |
| **SMS** | Browse Inbox and Sent, compose and reply, mark messages as read, delete messages and check send results or failure reasons. |

**24-hour graphs** use Home Assistant Recorder history. Compare traffic with CPU and RAM, inspect a client’s upload, download and signal, or review mobile usage and security incident counts. Enable the relevant entities and include them in Recorder to collect history.

## Home Assistant sensors and devices

Use the entities in your own dashboards and automations. The [complete entity reference](docs/ENTITIES.md) lists the English and Romanian names, native units and default settings for every sensor and binary sensor.

| Scope | Sensors | Binary sensors | Other entities |
| --- | ---: | ---: | --- |
| [Gateway](docs/ENTITIES.md#mesh-and-traffic) | 150 | 48 | Refresh and rearm buttons, sending permission switch, SMS notification entity |
| [Each Deco node](docs/ENTITIES.md#each-deco-node) | 20 | 3 | A device for each discovered node |
| [Each monitored client](docs/ENTITIES.md#each-monitored-client) | 14 | 5 | Presence tracker and optional internet access switch |

These numbers count the definitions across supported models, including optional diagnostics and alternative radio layouts. **Your entity count depends on the hardware, firmware, network mode and enabled features.** To find optional readings, open **Settings → Devices & services → Entities**, filter by **TP-Link Deco SMS** and include disabled entities.

### Mesh, traffic and presence

- **Each Deco** reports supported CPU and RAM readings, uptime, firmware, hardware version, parent node, wired or wireless backhaul, internet status, client counts and traffic. The integration also calculates smoothed CPU and RAM readings for the main Deco.
- **Network totals** group clients by main, guest and IoT network and by Ethernet, 2.4, 5 and 6 GHz connection. The traffic counters show how many discovered clients have a current speed reading. A missing reading does not mean zero traffic.
- **Individual devices** appear in the client list automatically. Choose **Clients → Details → Monitor device** to add a `device_tracker`, online status, last seen and supported measurements. These include the connected Deco, network, signal, link type, preferred band and node, isolation, mesh steering, bandwidth limits and remaining priority time.
- **Traffic and link speed** answer different questions. Upload and download in kB/s measure current activity. Transmit and receive rates in Mbit/s describe the negotiated link.

If a node lacks CPU or memory readings, or some clients lack traffic data, [optional local web readings](custom_components/tplink_deco_sms/README.md#optional-local-web-readings) can fill gaps. The main gateway and one selected satellite are read in sequence. A failed CPU or RAM request still allows a separate traffic read. A large web client table can take up to 22 seconds per read within a 25-second request budget. If it times out, the integration keeps native rates and shows [where the request stalled](custom_components/tplink_deco_sms/README.md#checking-a-slow-client-table) under **Router → Diagnostic checks**. Temporarily retained readings show **Cached** and their last valid time. They expire and do not trigger resource alerts.

### Wi-Fi, router and security diagnostics

| Area | Available readings on supported firmware |
| --- | --- |
| [Wi-Fi radios](docs/ENTITIES.md#wi-fi-radios) | Channel, width, automatic selection and advice per radio, fast roaming, beamforming and schedules |
| [Guest and IoT networks](docs/ENTITIES.md#wi-fi-and-guest-network) | Enabled state, guest password protection, isolation, remaining time and bandwidth limits |
| [DHCP and WAN](docs/ENTITIES.md#router-and-internet) | Reservation and lease counts, address pool size and usage, WAN port and link speed, last speed test, latency and jitter |
| [Security and maintenance](docs/ENTITIES.md#security-and-maintenance) | Web, intrusion and IoT protection, blocked devices, incident count and last incident time, available firmware, automatic update window and scheduled reboot |
| [Router settings](docs/ENTITIES.md#router-and-internet) | LED mode and night hours, QoS status and limits, last successful router reading and read errors |

### LTE, failover and data allowance

- **Which connection is carrying traffic?** Check **Active uplink**, the evidence for that reading, last change and observed time on mobile data. An enabled backup or strong LTE signal alone cannot establish that the router has switched. Insufficient evidence leaves the path unknown.
- **Why is mobile service slow?** Compare the operator, network mode, LTE bands, cell ID, EARFCN, signal percentage, RSRP, RSRQ, RSSI, SNR, transmit power and mobile upload and download rates. Check SIM status, PIN protection, attempts remaining and roaming separately.
- **How much data is left?** View usage, allowance, remaining data, percentage used, billing day and estimated reset date. The router’s counters can differ from carrier billing. The **Rearm data warnings** button resets local warning memory and leaves the router’s counters intact.

## Router controls

Router changes are **off by default**. An administrator can enable **Allow experimental router changes from the admin panel** under **Configure**. Supported devices then offer these operations in **Router**.

- Toggle existing guest Wi-Fi bands and Deco LEDs.
- Scan channel quality and apply a recommended optimization. This can briefly interrupt Wi-Fi.
- Block an eligible wireless client, unblock a listed device or set or remove one-hour priority when QoS is configured.
- Under **Configure**, opt in separately to **Internet access** switches for eligible monitored wireless devices. The switch reflects the block list. Switching it off can disconnect the device immediately.

Main Wi-Fi settings, DHCP reservations, WAN priority, security settings and maintenance schedules are read-only. Routine monitoring never starts an optimization, speed test, firmware installation, reboot or forced failover.

## Home Assistant automations

The integration exposes **11 actions** under `tplink_deco_sms` and **three event types**. See the [action and event reference](custom_components/tplink_deco_sms/README.md#actions-events-and-privacy) for parameters, data and permissions.

| Use | Actions |
| --- | --- |
| Gateway and network | `list_gateways`, `get_overview`, `router_info` |
| Admin controls | `client_controls`, `router_command` |
| Alert rules | `list_alerts`, `set_alert` |
| Messaging | `get_sms`, `mailbox_action`, `send_sms`, `send_status` |

For example, this automation creates a **local Home Assistant notification** when a previously unseen device appears after the initial client scan. It works with SMS sending disabled.

```yaml
alias: Deco - New network device
triggers:
  - trigger: event
    event_type: tplink_deco_sms_client_event
    event_data:
      event: first_seen
actions:
  - action: persistent_notification.create
    data:
      title: New device on the Deco network
      message: Open Deco SMS → Open overview → Clients to review the new device.
```

The same event reports `connected`, `disconnected` and `roamed` for monitored clients. A randomized MAC address can make a familiar device appear new. The other events, `tplink_deco_sms_received` and `tplink_deco_sms_send_result`, cover incoming messages and modem results.

## Alerts and SMS

### Automatic alert discovery

Open **Deco SMS → Open overview → Alerts → View discovered**. The panel groups suggestions by the devices and events available in your home. **Every new suggestion starts off.** Each gateway keeps its own choices. Opening the list sends nothing.

The first visit establishes a baseline. Later, **View new devices** shows newly discovered groups. Review the list and choose **Mark all reviewed** to clear the visible new labels. This leaves every switch unchanged. Discovery links sources using the Home Assistant device registry or matching hardware identifiers. Each source keeps its own switch. Enable a single source for the same incident to avoid duplicate SMS.

Use **Alerts → Discovery filters** to narrow the list.

- **Filter media players** is on by default. It hides unavailable or unknown players and likely virtual, group, AirPlay and RAOP sources. Turn it off to include a real AirPlay speaker. An ordinary player being powered off does not by itself hide it.
- **Hide unavailable sources after** is optional. Set a period of 1–365 days, initially seven. A recovered source can appear again.
- Exclude any combination of integrations, devices, entities and areas. Save the filters for the selected gateway.

If a speaker goes offline while you’re choosing a camera to exclude, you can still save the camera exclusion. Automatic updates keep your selections and search in the open dialog. If another administrator changes the saved filters, choose **Review changes**, check the combined selections and save.

**Verify individual alerts** from **Settings → Devices & services → TP-Link Deco SMS → ⋮ → Download diagnostics** on the gateway entry. Find `data.alerts` for draft, enabled and discovery counts and individual rule settings. To match a rule, open its delay and cooldown in **Alerts**, then look up its diagnostic reference in the download. [Interpreting alert diagnostics](custom_components/tplink_deco_sms/README.md#verify-alerts-with-diagnostics) explains the fields and privacy limits.

Enabled suggestions and rules with saved edits or timing overrides stay visible. Filters leave network and custom rules alone. [Review new devices and filter suggestions](custom_components/tplink_deco_sms/README.md#review-new-devices) for details.

| Group | Examples |
| --- | --- |
| Safety and water | Smoke, gas, carbon monoxide and water leak detectors |
| Security | Doors, windows, locks, tamper sensors, glass break detectors and triggered alarms |
| Batteries and climate | Low battery flags, batteries below 20%, high or low temperature and humidity |
| Appliances and availability | Vacuum errors, supported appliance faults, disconnected or unavailable devices |
| Home Assistant | New repair issues and persistent notifications, using a fixed message that omits their contents |

For example, find a leak detector by name, review the SMS and enable that rule. A new dry-to-wet transition can then send an alert. If the detector was already wet, enabling it sends nothing. A clear reading followed by another leak can trigger a new alert after the cooldown. The [operator guide](custom_components/tplink_deco_sms/README.md#automatic-alert-discovery) covers thresholds, recognition limits and system events.

Use **Edit** to change the severity, fixed SMS text, delay, cooldown or numeric threshold. Review and re-enable the rule after saving its content. A timing-only change keeps its switch position. If a device exposes an unusual state, create a custom rule for it.

### Home Assistant entity alerts

Open **Alerts → Entity alerts** to choose a [built-in Home Assistant Alert](https://www.home-assistant.io/integrations/alert/) or a registered problem sensor that publishes the [documented alert attributes](custom_components/tplink_deco_sms/README.md#optional-public-problem-sensor-attributes). Deco SMS watches Home Assistant state changes and checks the entity registry. You can use discovery, custom rules and native alerts without installing a separate alert manager.

Each new selection starts off. If a sensor updates its description during a countdown, the panel shows the new description and keeps the original deadline and approved SMS text. Acknowledging the alert or clearing the condition still cancels delivery before submission.

### Network and custom rules

Choose rules individually in **Alerts**. Each has its own switch, delay and cooldown. Built-in rules can warn about a lost or restored wired connection, LTE failover, SIM problems, 80% or 95% data usage, sustained high CPU or RAM, an offline node, a satellite switching to wireless backhaul, an open guest network, a firmware update or a client connection change.

Add up to **200 custom rules per gateway** for Home Assistant entity states or numeric thresholds. Other sources include compatible TrueNAS counters and selected automation runs. Avoid configuring the same incident in multiple rules or external automations. The [three optional blueprints](custom_components/tplink_deco_sms/ALERT-BLUEPRINTS.md) cover entity changes, persistent notifications and incoming SMS.

**Detection and delivery are separate.** Built-in offline alerts default to 15 seconds after detection. Critical alerts, including the built-in critical monitored-client offline rule, default to zero. A monitored client must first be absent for at least two complete polls and the configured grace period (180 seconds by default). A condition that clears during the countdown cancels the pending message.

For outgoing messages, enable sending and set a default recipient for alerts. The `notify` entity also needs **External SMS automations**. The [mailbox sensors](docs/ENTITIES.md#sms-and-mailbox) expose folder counts, unread messages, the last inbox check and reported send failures. Each attempt supports one recipient and one SMS segment. Submissions are spaced at least ten seconds apart. The integration never automatically resends. A modem’s sent status cannot confirm phone delivery. Keep a second alert channel for gateway or SIM failures.

## Compatibility

- **Home Assistant Core 2026.12.0 or later** with Python 3.14 or later. The reference test environment runs Core 2026.12.3.
- **Deco X20-4G** is the reference device, including Ethernet WAN with cellular backup. Other Deco models and firmware revisions may expose different features. A working Deco web page alone is insufficient. The local app interface must accept an owner login.
- The gateway needs a reachable private IPv4 address, its local app port (20001 or 22), and the owner's TP-Link ID email and password. Verification happens on your LAN. Home Assistant needs access to its package index during installation.
- SMS requires compatible firmware, a working SIM and a plan that allows messaging. Carrier fees may apply. Conversation-style SMS v2 and `hy_sms` mailboxes are unsupported. English and Romanian are included.

## Install

### Install with HACS (recommended)

1. Open **HACS** in the Home Assistant sidebar and search for **TP-Link Deco SMS**.
2. Select **TP-Link Deco SMS** and choose **Download**.
3. Restart Home Assistant, then [connect your Deco and verify the setup](#connect-and-verify).

<details>
<summary>Can't find TP-Link Deco SMS in HACS?</summary>

[Open TP-Link Deco SMS in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=Kosztyk&repository=tplink_deco_sms&category=integration) or add the repository manually.

1. Open the HACS menu and choose **Custom repositories**.
2. Enter `https://github.com/Kosztyk/tplink_deco_sms`, choose **Integration** and select **Add**.
3. Download **TP-Link Deco SMS**, restart Home Assistant and [continue with setup](#connect-and-verify).

</details>

### Manual installation

1. Download the install ZIP from [Releases](https://github.com/Kosztyk/tplink_deco_sms/releases).
2. Copy the complete `custom_components/tplink_deco_sms` folder into your Home Assistant configuration. Check that `/config/custom_components/tplink_deco_sms/manifest.json` exists. The optional blueprints can be installed from the panel.
3. Restart Home Assistant. For updates, back up your configuration first and replace the entire integration folder. Keep your existing config entry.

## Connect and verify

1. Open **Settings → Devices & services → Add integration → TP-Link Deco SMS**. Enter the address of the main Deco containing the SIM. Start with the five-minute poll interval.
2. Verify its displayed SSH fingerprint independently before entering the owner's credentials. If the fingerprint changes, verify the device again. Keep the ports private.
3. Open **Deco SMS** in the sidebar as an administrator. Choose **Open overview** and check **Overview → Polling health**, **Cellular** and **SMS**. A first poll establishes the baseline. Installation sends no test message.
4. To fill gaps in traffic or CPU and RAM, optionally enable **Local web readings** under **Configure**. Prefer HTTPS and verify the certificate. For a satellite, select it separately after the first complete mesh poll. Web logins may interrupt another administrator.
5. For optional SMS alerts, set the recipient under **Configure**, enable sending and choose your rules in **Alerts**. Keep external SMS automations off unless you need them.

## Upgrading to v0.1.8

Make a backup, keep your config entry and replace only the integration folder. Restart Home Assistant Core and refresh the browser or Companion app. Your saved exclusions, reviewed devices, independent custom rules and history stay in place. Reopen any filter dialog left open during the upgrade. Pending countdowns are cancelled on restart.

Check **Alerts → Entity alerts** and **Settings → System → Repairs**. If an older selection has no unique matching source, delivery pauses until you restore it or choose a replacement. Keep any integration that supplies your selected sensors running. [Review the migration rules](custom_components/tplink_deco_sms/README.md#existing-selections) before relying on alerts.

**Upgrading from v0.1.5?** Disabled drafts stay disabled. Review the intended condition and enable either a matching entity alert or a custom rule. Check for duplicate automations before enabling SMS.

The existing devices, recipient, permissions and saved rules stay with your entry. Earlier built-in defaults migrate automatically. Review any missing sources, especially rules tied to entities from a separate Deco integration. That integration's entities and automations do not migrate automatically.

## Documentation and support

- [Configuration, actions and troubleshooting](custom_components/tplink_deco_sms/README.md)
- [Optional alert blueprints](custom_components/tplink_deco_sms/ALERT-BLUEPRINTS.md)
- [Security and privacy](SECURITY.md) · [Changes](CHANGELOG.md) · [Testing](TESTING.md)
- [Source review](docs/PROVENANCE.md) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [MIT license](LICENSE)

[Report a problem](https://github.com/Kosztyk/tplink_deco_sms/issues) with your Home Assistant version, integration version, model, firmware, affected feature and sanitized error. Never post credentials, phone numbers, SMS contents, full logs or configuration backups.

**Unofficial community integration.** TP-Link and Deco are trademarks of their respective owners. TP-Link does not sponsor, endorse or maintain this project. Only connect to equipment you are authorized to manage.

## License

Copyright © 2026 Kosztyk. Distributed under the [MIT License](LICENSE). See the [third-party notices](THIRD_PARTY_NOTICES.md) for the bundled pydeco transport and separately installed dependencies.
