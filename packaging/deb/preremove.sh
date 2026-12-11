#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -e

# Only on a real removal. dpkg passes "upgrade" and rpm passes 1 when this
# runs as part of an upgrade (rpm runs it AFTER the new postinstall), and
# stopping/disabling then would leave the upgraded server and guard off.
case "${1:-0}" in
    remove|deconfigure|0) ;;
    *) exit 0 ;;
esac

if command -v systemctl >/dev/null 2>&1; then
    systemctl stop pineda-web.service || true
    systemctl disable pineda-web.service || true
    systemctl disable --now pineda-web-guard.service || true
fi

if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
    firewall-cmd --quiet --remove-port=8090/tcp || true
    firewall-cmd --quiet --permanent --remove-port=8090/tcp || true
fi
