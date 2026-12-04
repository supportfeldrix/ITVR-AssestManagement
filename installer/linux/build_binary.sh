#!/bin/bash
# Builds dist/itvr-assets (Linux binary). Run inside an old-glibc distro so it works on older systems:
#   podman run --rm -v "$PWD":/src -w /src almalinux:8 bash installer/linux/build_binary.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
if command -v dnf >/dev/null; then dnf install -y -q python3.12 binutils >/dev/null; PY=python3.12; else PY=python3; fi
$PY -m venv build/venv
build/venv/bin/pip install -q -r requirements.txt cheroot==10.0.1 pyinstaller
build/venv/bin/pyinstaller --noconfirm --distpath dist --workpath build/pyi itvr-assets.spec
