# Testing TP-Link Deco SMS

Run the commands below from the repository root. They use synthetic Deco responses and a temporary Home Assistant configuration. No router credentials, SIM or existing Home Assistant installation are required.

## Python and Home Assistant

Use CPython 3.14 and Bash. The following versions reproduce the v0.1.0 development environment.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install homeassistant==2026.12.3 home-assistant-frontend==20261125.7 paramiko==4.0.0 tplink-deco-api==2.2.0 ruff==0.17.8
HASS_PYTHON=.venv/bin/python bash runtests.sh
.venv/bin/ruff check --isolated --target-version py313 custom_components tests
.venv/bin/ruff format --isolated --target-version py313 --check custom_components tests
```

The runner uses `python3` unless `HASS_PYTHON` selects another interpreter. It runs unit tests and then starts isolated Home Assistant Core with network connections blocked. Checks cover permissions, alerts and cancellation, mailbox actions, network monitoring, failover detection, cached readings, session recovery, blueprint validation and reload. The custom integration warning is expected.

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

The Node check verifies the panel registration, versioned script URL and embedded blueprints. Browser tests exercise the English and Romanian panel at 320, 390 and 1280 pixels with a simulated Home Assistant connection. Set `CHROMIUM_BIN` to an existing Chromium executable to use that browser instead.

To verify a manual release, pass the extracted directory containing both `custom_components/` and `blueprints/` as the first argument to each runner and to `node verify_blueprints.cjs`. These tests never submit a real SMS. They cannot establish firmware support or carrier delivery.

## Release checks

In a Git checkout, run `python3 scripts/package.py` to build the install ZIP from the tracked component and optional blueprints. Check the digest with `(cd dist && sha256sum -c SHA256SUMS)`. The package step excludes development files. The browser check and isolated Home Assistant runner can both run on an extracted ZIP.

The [validation workflow](.github/workflows/validate.yml) runs HACS with the integration category and no ignored checks, Hassfest, Gitleaks, static checks, panel tests and the Home Assistant suite. It has read-only repository access. The [release workflow](.github/workflows/release.yml) only publishes a successful validation of a push to this repository's main branch when the commit subject is exactly `Release vX.Y.Z`, the manifest agrees and the commit is still current. Pull requests cannot trigger publishing.
