#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Runs inside cage, ahead of Chromium: sets the screen mode, turns it to its saved
# direction (written by pineda-control-wrapper.sh's pineda-rotate), then
# starts the browser with the arguments it was given. cage resets the
# output to "normal" every time it starts, so this is what makes a turn
# stick through kiosk restarts and reboots.
#
#   sudo install -m 755 packaging/kiosk/pineda-kiosk-launch.sh \
#     /usr/local/bin/pineda-kiosk-launch
#
# and in pineda-kiosk.service:
#
#   ExecStart=/usr/bin/cage -- /usr/local/bin/pineda-kiosk-launch \
#     /usr/lib/chromium/chromium --kiosk ...
#
# It also drives the 2560x1600 panel at 2048x1280 (same 16:10, 36% fewer
# pixels to composite; Pi perf 2026-09-22). The panel advertises no such
# mode, so it is set as a custom one. Doing it here, inside cage, is what
# reaches the kiosk's output: a separate unit can't know which wayland
# socket cage got (wayland-0 is the desktop when that starts first).
# Write "native" to ~/.config/pineda/mode to keep the panel's own mode.
turn=$(cat "$HOME/.config/pineda/rotation" 2>/dev/null)
mode=$(cat "$HOME/.config/pineda/mode" 2>/dev/null)
mode=${mode:-2048x1280@60Hz}
case "$turn" in 90 | 180 | 270) ;; *) turn= ;; esac
# The output can take a moment to show up after cage starts.
for _ in 1 2 3 4 5 6 7 8 9 10; do
  out=$(wlr-randr 2>/dev/null | awk 'NR == 1 { print $1 }')
  if [ -n "$out" ]; then
    [ "$mode" = native ] || wlr-randr --output "$out" --custom-mode "$mode"
    [ -z "$turn" ] || wlr-randr --output "$out" --transform "$turn"
    break
  fi
  sleep 0.2
done
exec "$@"
