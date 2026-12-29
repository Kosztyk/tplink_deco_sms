# Testing TP-Link Deco SMS

Run the commands below from the repository root. They use synthetic Deco responses and a temporary Home Assistant configuration. No router credentials, SIM or existing Home Assistant installation are required.

## Python and Home Assistant

Run `python3 scripts/test_package_timestamp.py` to check a same-size panel upgrade with an existing Python cache. Run `node verify_blueprints.cjs` to check the panel registration, compatibility with old panel names and blueprint contents.

Use CPython 3.14 and Bash. The following versions reproduce the v0.1.8 development environment.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install homeassistant==2026.12.3 home-assistant-frontend==20261125.7 paramiko==4.0.0 tplink-deco-api==2.2.0 ruff==0.17.8
HASS_PYTHON=.venv/bin/python bash runtests.sh
.venv/bin/ruff check --isolated --target-version py313 custom_components tests
.venv/bin/ruff format --isolated --target-version py313 --check custom_components tests
```

The runner uses `python3` unless `HASS_PYTHON` selects another interpreter. It runs unit tests and then starts isolated Home Assistant Core with network connections blocked. Checks cover permissions, alerts and cancellation, mailbox actions, network monitoring, failover detection, cached readings, session recovery, blueprint validation and reload. The custom integration warning is expected.

Discovery tests use synthetic entities and a simulated modem. They check identity and unit changes, missing or hidden sources, activation after a valid reading, and exclusion of sensitive content. The Core test uses direct entity states for custom and discovered alerts. It also checks event dismissal, grouped repairs, private history, admin permissions and saved settings across reload.

The discovery suite checks stale players, filtering, device grouping, outage recovery and review persistence. A simulated upgrade reconnects six saved selections among 50 registered sources. The Core suite tests native Alert actions and problem sensors, conflicting identities, acknowledgement, reconnection, offline recovery, duplicate suppression, timing, Repairs and privacy. Disabled v0.1.5 drafts require explicit review.

The v0.1.8 regression test changes a problem sensor's description ten seconds into a fifteen-second countdown and again as the simulated modem becomes available. The approved text must be submitted exactly once at the original deadline. Acknowledgement during the same wait must cancel the submission without starting a cooldown.

The 0.1.3 regression tests change a media player’s availability while a camera exclusion is being edited. They also cover concurrent saves, missing selections, stale reviews and a newly linked source. Diagnostics tests verify that downloads leave the discovery baseline, review state and pending timers alone. They check reference stability after reload, separation across gateways, effective timing and exclusion of private content.

The 0.1.4 tests simulate a 97-client mesh with 64 native rates and 33 missing pairs. Both a new and a reused web session must fill the gaps with responses taking 20 and 22 seconds. Tests also cover a stalled connection, send, response headers, body and the shared 25-second request deadline. On timeout, check that only current native rates count toward coverage and that the next successful poll restores the rest. No live SMS or router is used.

## JavaScript and browser

Use Node.js 24 and a separate Playwright environment.

```sh
node --check custom_components/tplink_deco_sms/panel.js
node verify_blueprints.cjs
python3 -m venv .ui
.ui/bin/python -m pip install playwright==1.62.0
.ui/bin/python -m playwright install chromium
PATH="$PWD/.ui/bin:$PATH" bash testui.sh
```

The Node check verifies the panel registration, versioned script URL and embedded blueprints. Browser tests exercise the English and Romanian panel at 320, 390 and 1280 pixels with a simulated Home Assistant connection. Landing page tests also cover 768 and 1440 pixels, returning from Overview, address visibility and the gateway fallback. Set `CHROMIUM_BIN` to an existing Chromium executable to use that browser instead.

Browser tests also exercise a filter draft during background refreshes, explicit conflict resolution, missing sources and searches by diagnostic reference. The alert panel tests include a new home with all suggestions off, disabled drafts with a bilingual review prompt, a large catalog, source filtering, editing and restoring thresholds, and confirmation before activation.

To verify a manual release, pass the extracted directory containing both `custom_components/` and `blueprints/` as the first argument to each runner and to `node verify_blueprints.cjs`. These tests never submit a real SMS. They cannot establish firmware support or carrier delivery.

## Release checks

In a Git checkout, run `python3 scripts/package.py` to build the install ZIP from the tracked component and optional blueprints. Check the digest with `(cd dist && sha256sum -c SHA256SUMS)`. The package step excludes development files. The browser check and isolated Home Assistant runner can both run on an extracted ZIP.

The [validation workflow](.github/workflows/validate.yml) runs HACS with the integration category and no ignored checks, Hassfest, Gitleaks, static checks, panel tests and the Home Assistant suite. It has read-only repository access. The [release workflow](.github/workflows/release.yml) only publishes a successful validation of a push to this repository's main branch when the commit subject is exactly `Release vX.Y.Z`, the manifest agrees and the commit is still current. Pull requests cannot trigger publishing.
