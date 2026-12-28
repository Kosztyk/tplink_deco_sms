#!/usr/bin/env bash
set -eu

for f in tests/test_landing_ui.py tests/test_panel.py tests/test_alert_ui.py tests/test_mailbox_ui.py; do
    echo "Running $f"
    python3 -Bu "$f" "${1:-.}"
done
