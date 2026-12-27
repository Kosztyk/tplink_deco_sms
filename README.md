<p align="center">
  <img src="https://raw.githubusercontent.com/Kosztyk/tplink_deco_sms/main/custom_components/tplink_deco_sms/brand/icon.png" width="92" height="92" alt="Deco SMS icon">
</p>

# TP-Link Deco SMS

Send and read text messages through a compatible Deco gateway's SIM, choose which Home Assistant alerts reach your phone, and monitor the mesh from one local panel. The integration connects directly to the gateway. It works independently of `tplink_deco`.

[![Validation](https://github.com/Kosztyk/tplink_deco_sms/actions/workflows/validate.yml/badge.svg)](https://github.com/Kosztyk/tplink_deco_sms/actions/workflows/validate.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-146b68)](LICENSE)

**Unofficial community integration.** TP-Link and Deco are trademarks of their respective owners. TP-Link does not sponsor, endorse or maintain this project. Only connect to equipment you are authorized to manage.

## Compatibility

- **Home Assistant Core 2026.12.0 or later** with Python 3.14 or later. The reference test environment runs Core 2026.12.3.
- **Deco X20-4G** is the reference device, including Ethernet WAN with cellular backup. Other Deco models and firmware revisions may expose different features. A working Deco web page alone is insufficient. The local app interface must accept an owner login.
- The gateway needs a reachable private IPv4 address, its local app port (20001 or 22), and the owner's TP-Link ID email and password. Verification happens on your LAN. Home Assistant needs access to its package index during installation.
- SMS requires compatible firmware, a working SIM and a plan that allows messaging. Carrier fees may apply. Conversation-style SMS v2 and `hy_sms` mailboxes are unsupported. English and Romanian are included.

## Install

### HACS custom repository

[Open the custom repository in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=Kosztyk&repository=tplink_deco_sms&category=integration) or follow these steps.

1. In HACS, open the menu and choose **Custom repositories**.
2. Enter `https://github.com/Kosztyk/tplink_deco_sms`, choose **Integration** and select **Add**.
3. Download **TP-Link Deco SMS** and restart Home Assistant.

### Manual installation

1. Download the install ZIP from [Releases](https://github.com/Kosztyk/tplink_deco_sms/releases).
2. Copy the complete `custom_components/tplink_deco_sms` folder into your Home Assistant configuration. Check that `/config/custom_components/tplink_deco_sms/manifest.json` exists. The optional blueprints can be installed from the panel.
3. Restart Home Assistant. For updates, back up your configuration first and replace the entire integration folder. Keep your existing config entry.

## Connect and verify

1. Open **Settings → Devices & services → Add integration → TP-Link Deco SMS**. Enter the address of the main Deco containing the SIM. Start with the five-minute poll interval.
2. Verify its displayed SSH fingerprint independently before entering the owner's credentials. If the fingerprint changes, verify the device again. Keep the ports private.
3. Open **Deco SMS** in the sidebar as an administrator. Check **Overview → Polling health**, **Cellular** and **SMS**. A first poll establishes the baseline. Installation sends no test message.
4. To fill gaps in traffic or CPU and RAM, optionally enable **Local web readings** under **Configure**. Prefer HTTPS and verify the certificate. For a satellite, select it separately after the first complete mesh poll. Web logins may interrupt another administrator.
5. Under **Alerts**, set the recipient, enable sending and turn on only the rules you want. Keep external SMS automations off unless you need them. Each alert has its own switch, delay and cooldown.

## What you can monitor

| Panel | Available features on supported firmware |
| --- | --- |
| Overview | Poll health, WAN and failover, mesh status, CPU, RAM, traffic and 24-hour history |
| Clients | Connection type, band, node, rates, traffic coverage, device tracking and connection events |
| Cellular | SIM and modem state, LTE signal, band and cell data, usage, remaining allowance and billing cycle |
| SMS | Inbox, sent messages, send status, failure explanations and confirmed mailbox changes |
| Router | Firmware, Wi-Fi, guest, DHCP, security and channel diagnostics. Optional router changes require explicit permission |
| Alerts | Per-rule controls, countdowns, delivery history, custom entity rules and optional blueprints |

Some values depend on firmware support. **Cached** readings include the last valid time. They expire and do not count as new measurements. Graphs need Recorder history. Each configured gateway supports one optional satellite web reader.

## Alert timing and safety

Built-in **offline alerts wait 15 seconds** after detection. **Critical alerts have a zero-second delay**, including critical offline conditions. Custom timings and overrides remain in effect. Device detection, gateway availability and the mobile network can add latency.

For example, an enabled offline rule detects a new outage at 09:00:00. If it clears before 09:00:15, the pending alert is cancelled. If it persists, the integration can submit the SMS. A continuing outage is not replayed after a restart. A modem's sent status cannot confirm phone delivery.

A gateway accepts at most one SMS attempt every ten seconds. Simultaneous events can be skipped. There is no automatic resend. Keep another notification route for critical alarms or gateway failure.

## Upgrading from a beta

Keep the existing entry, devices, recipient, permissions and saved rules. Refresh the browser or Companion app after restarting. Earlier built-in defaults migrate automatically. Review any missing sources, especially rules tied to entities from a separate Deco integration. That integration's entities and automations do not migrate automatically.

## Documentation and support

- [Configuration, actions and troubleshooting](custom_components/tplink_deco_sms/README.md)
- [Optional alert blueprints](custom_components/tplink_deco_sms/ALERT-BLUEPRINTS.md)
- [Security and privacy](SECURITY.md) · [Changes](CHANGELOG.md) · [Testing](TESTING.md)
- [Source review](docs/PROVENANCE.md) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [MIT license](LICENSE)

[Report a problem](https://github.com/Kosztyk/tplink_deco_sms/issues) with your Home Assistant version, integration version, model, firmware, affected feature and sanitized error. Never post credentials, phone numbers, SMS contents, full logs or configuration backups.
