# Security and privacy

Use the latest stable release on a supported Home Assistant installation. Install only on a trusted host and network. Do not forward the Deco app port or local web interface to the internet.

## Report privately

Use **Security → Report a vulnerability** on the GitHub repository when available. If private reporting is unavailable, contact the maintainer through a published private channel or request a private contact in an issue without disclosing sensitive details. Include the affected version, required permissions, impact and a minimal example with synthetic data. Never include a real account, recipient, token, QR code, message or router export.

## Credentials and transport

- Use the owner's account only on an authorized device. Home Assistant stores the configured address, account email, password and SSH host fingerprint in the config entry. Options can include recipients, selected clients and HTTPS pins. Protect the configuration directory and use encrypted backups.
- SSH checks the saved host fingerprint before password authentication. Compare the first fingerprint with a trusted source. Investigate changed keys, address changes and replacement hardware before reconfiguring.
- Optional web access starts off. HTTPS verifies the exact confirmed certificate fingerprint for each device. The generic web username is `admin`. Authentication uses the configured owner's password. Session cookies and tokens are kept in memory. Selecting legacy HTTP removes server certificate verification and exposes the session to LAN interception. Prefer HTTPS. A satellite requires separate HTTPS confirmation.
- The integration uses local management interfaces. The carrier, firmware and Home Assistant installation can each communicate outside the LAN. Installing Python dependencies may require internet access.

## Limit access

The sidebar and mailbox are for administrators. Limit access to the Home Assistant server, scripts, dashboards, traces, event subscriptions, backups and logs. Avoid giving untrusted users access to scripts that can submit SMS or change network settings. An administrator's context can be inherited by a manually started script. Treat public webhooks and voice triggers as untrusted input.

Leave sending, incoming event content, external automation access and experimental router controls disabled until needed. Each can have independent effects. Keep fixed recipients and message text under your control. Never interpret incoming SMS as a command. An exposed sender or message may be stored in Recorder, automation traces or notifications. The router and carrier can retain their own copies.

The integration filters its diagnostics and stores alert outcomes without message bodies or recipients. Custom rules can store user-entered SMS text locally. Names, device presence, usage data, identifiers and timestamps may still be sensitive. Inspect every diagnostic file or screenshot before sharing. Publish only source files and sanitized fixtures.

If a credential may have leaked, disable sending and router controls, revoke affected access, rotate the password through TP-Link, verify the device identity and reauthenticate. Check sent messages and router settings independently. Service is dependent on powered equipment, local connectivity and carrier availability. Maintain independent alerting for life safety.
