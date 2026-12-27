#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Runs ON a follower (standby server, kiosk), fed over ssh by
# pineda-push-followers.sh:  bash -s -- DIR VENV COMMIT SERVICES < this file
#
# DIR holds the primary's pinedaview wheel, base.txt / depth.txt (uv export of
# core/uv.lock) and lock-floors.py. Installs them into VENV, restarts SERVICES
# (comma-separated), checks they came up, and puts everything back if not.
set -euo pipefail

dir="$1" venv="$2" commit="$3" services="${4//,/ }"
py="$venv/bin/python"
sudo=""
[ "$(id -u)" = 0 ] || sudo="sudo -n"

log() { echo "[$(hostname)] $*"; }

uv="$(command -v uv 2>/dev/null || true)"
[ -n "$uv" ] || for c in /usr/local/bin/uv "$HOME/.local/bin/uv"; do [ -x "$c" ] && uv="$c" && break; done
if "$py" -m pip --version >/dev/null 2>&1; then
  inst() { "$py" -m pip install --quiet --disable-pip-version-check "$@"; }
  inst_wheel() { inst --no-deps --force-reinstall "$@"; }
  freeze() { "$py" -m pip freeze --disable-pip-version-check; }
elif [ -n "$uv" ]; then
  inst() { "$uv" pip install --quiet --python "$py" "$@"; }
  inst_wheel() { inst --no-deps --reinstall "$@"; }
  freeze() { "$uv" pip freeze --python "$py"; }
else
  log "no pip or uv for $venv"
  exit 1
fi

site="$("$py" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"

# Backup: the packages as they are (minus our own, a file: wheel) and the
# installed package itself, under either name (pineda_web before the rename).
freeze | grep -viE '^(pineda[-_]web|pinedaview)([ =@]|$)' > "$dir/before.txt"
mapfile -t ours < <(cd "$site" && ls -d pinedaview pinedaview-*.dist-info pineda_web pineda_web-*.dist-info 2>/dev/null)
(cd "$site" && tar -czf "$dir/pkg-before.tgz" "${ours[@]}")
bin_before="$dir/bin-before.tgz"
(cd "$venv/bin" && tar -czf "$bin_before" pineda-web pineda-airplay-bridge 2>/dev/null) || bin_before=""

units_moved=()
restore() {
  log "restoring the previous install"
  inst -r "$dir/before.txt" || log "WARNING: could not restore every package"
  (cd "$site" && rm -rf pinedaview pinedaview-*.dist-info pineda_web pineda_web-*.dist-info \
    && tar -xzf "$dir/pkg-before.tgz")
  [ -z "$bin_before" ] || (cd "$venv/bin" && tar -xzf "$bin_before")
  for u in "${units_moved[@]}"; do $sudo mv -f "$u.pre-rename" "$u" || true; done
  [ ${#units_moved[@]} -eq 0 ] || $sudo systemctl daemon-reload || true
  for u in "${units_moved[@]}"; do $sudo systemctl try-restart "$(basename "$u")" || true; done
  # shellcheck disable=SC2086
  $sudo systemctl restart $services || true
}

req="$dir/base.txt"
"$py" -c 'import importlib.metadata as m; m.version("rembg")' >/dev/null 2>&1 && req="$dir/depth.txt"
(cd / && "$py" -I "$dir/lock-floors.py" "$req")

# The first update after the rename: drop the old distribution before the new
# wheel goes in (uninstalling it later would delete the pineda-web script the
# new wheel also provides).
# Units that run `python -m pineda_web.<module>` (pad sleep, video mirror) move
# to the new name too; restore() puts them back.
if [ -d "$site/pineda_web" ]; then
  log "replacing pineda-web with pinedaview"
  rm -rf "$site/pineda_web" "$site"/pineda_web-*.dist-info
  for u in /etc/systemd/system/pineda-*.service; do
    [ -f "$u" ] && grep -q -- '-m pineda_web\.' "$u" || continue
    $sudo cp -p "$u" "$u.pre-rename" && $sudo sed -i 's/-m pineda_web\./-m pinedaview./' "$u" && units_moved+=("$u")
  done
  if [ ${#units_moved[@]} -gt 0 ]; then
    log "units now on pinedaview: ${units_moved[*]}"
    $sudo systemctl daemon-reload
  fi
fi

if ! inst -r "$req" || ! inst_wheel "$dir"/pinedaview-*.whl; then
  log "install failed"
  restore
  exit 1
fi
# Moved units still have the old package loaded: restart them on the new one
# (the health check below covers SERVICES; these may not be among them).
for u in "${units_moved[@]}"; do $sudo systemctl try-restart "$(basename "$u")" || true; done

# Healthy = every service active (and pineda-web answering) for 5 checks in a
# row, which also catches one that starts and then crashes.
ok=0
# shellcheck disable=SC2086
if $sudo systemctl restart $services; then
  streak=0
  for _ in $(seq 1 30); do
    up=1
    for s in $services; do
      systemctl is-active --quiet "$s" || up=0
    done
    case " $services " in
      *" pineda-web "*) curl -sf -m 2 http://127.0.0.1:8090/api/health >/dev/null || up=0 ;;
    esac
    if [ "$up" = 1 ]; then streak=$((streak + 1)); else streak=0; fi
    [ "$streak" -ge 5 ] && { ok=1; break; }
    sleep 1
  done
fi
if [ "$ok" != 1 ]; then
  log "services not healthy after the update: $services"
  restore
  exit 1
fi

echo "$commit" > "$venv/.pineda-commit"
rm -rf "$dir"
log "updated to $commit ($services restarted)"
