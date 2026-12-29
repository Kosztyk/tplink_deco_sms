#!/usr/bin/env bash
set -eu

# Optionally point at an extracted install archive instead of this checkout.
base=$(cd "${1:-.}" && pwd -P)
python=${HASS_PYTHON:-python3}
if [[ "$python" == */* ]]; then
    python="$(cd "$(dirname "$python")" && pwd -P)/$(basename "$python")"
fi
if [[ ! -f "$base/custom_components/tplink_deco_sms/manifest.json" ]]; then
    echo "Missing integration in $base" >&2
    exit 1
fi

export PYTHONDONTWRITEBYTECODE=1
"$python" scripts/test_package_timestamp.py
tests=()
for f in tests/test_*.py; do
    case "$f" in
        *_ui.py|*/test_core.py|*/test_panel.py) continue ;;
    esac
    name=${f##*/}
    tests+=("${name%.py}")
done
# Do not allow the checkout to shadow an extracted release.
PYTHONPATH="$base:$PWD/tests" "$python" -PBu -m unittest -v "${tests[@]}"
# Core discovers its custom component inside a temporary config directory.
PYTHONPATH= "$python" -PBu tests/test_core.py "$base"
