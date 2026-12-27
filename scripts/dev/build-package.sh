#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Build a self-contained venv and produce a .deb + .rpm with nfpm.
# Run on the target arch (or under qemu). Needs: uv, nfpm.
#
#   VERSION=0.9.0 scripts/dev/build-package.sh
set -euo pipefail

root="$(cd -- "$(dirname -- "$0")/../.." && pwd)"
cd "$root"

VERSION="${VERSION:-$(grep -m1 '^version' core/pyproject.toml | cut -d'"' -f2)}"
case "$(uname -m)" in
  x86_64)  ARCH=amd64 ;;
  aarch64) ARCH=arm64 ;;
  *)       ARCH="$(uname -m)" ;;
esac
export VERSION ARCH

# This rebuilds /opt/pineda-web from scratch: never on a host that runs it.
if systemctl is-active --quiet pineda-web.service 2>/dev/null; then
  echo "pineda-web is running here and /opt/pineda-web/venv is its install — build in a container or VM" >&2
  exit 1
fi

echo "› pineda-web $VERSION ($ARCH)"
"$root/scripts/dev/stage-web.sh"

# The interpreter ships in the package (uv-managed CPython, built against an
# old glibc) so the venv runs on any distro, whatever its own python3 is.
PY_VERSION="${PY_VERSION:-3.12}"
venv=/opt/pineda-web/venv
echo "› building python $PY_VERSION + venv under /opt/pineda-web"
sudo rm -rf "$venv" /opt/pineda-web/python
sudo env UV_PYTHON_INSTALL_DIR=/opt/pineda-web/python "$(command -v uv)" python install "$PY_VERSION"
# The real interpreter dir, not uv's cpython-X.Y-… alias: nfpm drops
# directory symlinks, which would leave the venv's python dangling.
py=$(echo /opt/pineda-web/python/cpython-"$PY_VERSION".*-linux-*/bin/python"$PY_VERSION")
sudo "$py" -m venv "$venv"
sudo "$(command -v uv)" pip install --python "$venv/bin/python" "./core"

mkdir -p dist
# nfpm's default names, which scripts/install.sh looks for in a release.
nfpm pkg -f packaging/deb/nfpm.yaml -p deb -t dist/
nfpm pkg -f packaging/deb/nfpm.yaml -p rpm -t dist/
echo "✓ dist/"
ls -la dist/
