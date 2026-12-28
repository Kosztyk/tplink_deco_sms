# Security and privacy

Use the latest stable release on a supported Home Assistant installation. Install only on a trusted host and network. Do not forward the Deco app port or local web interface to the internet.

## Report privately

Use **Security → Report a vulnerability** on the GitHub repository when available. If private reporting is unavailable, contact the maintainer through a published private channel or request a private contact in an issue without disclosing sensitive details. Include the affected version, required permissions, impact and a minimal example with synthetic data. Never include a real account, recipient, token, QR code, message or router export.

## Discovery and unit addresses

Discovery runs locally. Per-gateway storage includes selected exclusion IDs, availability observations and opaque device keys used to track reviews. Treat the storage file as private. Names, areas and network identifiers can disclose details about a household.

The alert section of a diagnostics download uses a gateway-specific reference for each rule. It omits names, raw rule and entity IDs, device and area identifiers, exclusion values, recipients, SMS text and history. References are derived with HMAC-SHA256 using a random key in the gateway’s private alert store. Someone with two reports can correlate the same rule across those reports. Alert timing, severity, source and activity can also reveal household patterns. Check reports before sharing. The administrator action `list_alerts` includes private labels and messages. Keep its response private.

Only an administrator can request Deco unit MAC addresses through the dedicated WebSocket command. It uses recent mesh readings without a separate router poll. The integration keeps these addresses out of the standard mesh snapshot, Recorder states and integration diagnostics. The panel hides them after one minute or when leaving the unit list. Screenshots and Home Assistant WebSocket debug logs can still contain the response. Redact them before sharing.

## Credentials and transport

- Use the owner's account only on an authorized device. Home Assistant stores the configured address, account email, password and SSH host fingerprint in the config entry. Options can include recipients, selected clients and HTTPS pins. Protect the configuration directory and use encrypted backups.
- SSH checks the saved host fingerprint before password authentication. Compare the first fingerprint with a trusted source. Investigate changed keys, address changes and replacement hardware before reconfiguring.
- Optional web access starts off. HTTPS verifies the exact confirmed certificate fingerprint for each device. The generic web username is `admin`. Authentication uses the configured owner's password. Session cookies and tokens are kept in memory. Selecting legacy HTTP removes server certificate verification and exposes the session to LAN interception. Prefer HTTPS. A satellite requires separate HTTPS confirmation.
- The integration uses local management interfaces. The carrier, firmware and Home Assistant installation can each communicate outside the LAN. Installing Python dependencies may require internet access.

## Limit access

The sidebar and mailbox are for administrators. Limit access to the Home Assistant server, scripts, dashboards, traces, event subscriptions, backups and logs. Avoid giving untrusted users access to scripts that can submit SMS or change network settings. An administrator's context can be inherited by a manually started script. Treat public webhooks and voice triggers as untrusted input.

Leave sending, incoming event content, external automation access and experimental router controls disabled until needed. Each can have independent effects. Keep fixed recipients and message text under your control. Never interpret incoming SMS as a command. An exposed sender or message may be stored in Recorder, automation traces or notifications. The router and carrier can retain their own copies.

The integration filters its diagnostics and stores alert outcomes without message bodies or recipients. Enabled alerts, custom rules and discovery overrides may store entity identifiers, names, thresholds and approved SMS text in private per-gateway Home Assistant storage. Inspect every diagnostic file or screenshot before sharing. Publish only source files and sanitized fixtures.

Discovery reads local entity metadata. It skips disabled, hidden, restored and integration-owned entities. Suggested messages may include a device name or entity ID. Review the exact text before enabling it, especially if a name identifies someone or reveals a room's purpose. A later name change leaves an armed rule's outgoing text intact. Review missing sources after replacing a device or changing measurement units.

The optional system alerts use fixed text. They never copy notification titles, message bodies or repair details into SMS. The integration keeps event identifiers in memory only while a group is pending. Avoid enabling a notification blueprint and the matching built-in alert together if you want one message.

If a credential may have leaked, disable sending and router controls, revoke affected access, rotate the password through TP-Link, verify the device identity and reauthenticate. Check sent messages and router settings independently. Service is dependent on powered equipment, local connectivity and carrier availability. Maintain independent alerting for life safety.
