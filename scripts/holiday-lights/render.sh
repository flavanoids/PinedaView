#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Path trace the Photo Clock's string lights again, and cut them into the
# pictures in web/src/assets/lights. Only needed to change how they look.
#
#   scripts/holiday-lights/render.sh [samples]
#
# Needs Blender 5 (a GPU if there is one) and a Python with numpy, scipy,
# Pillow and OpenEXR (PYTHON=...). It runs niced on a few threads, and holds
# the render while the CPU is over MAX_C, so the box can keep doing its job.
set -euo pipefail

here="$(cd -- "$(dirname -- "$0")" && pwd)"
samples="${1:-320}"
max_c="${MAX_C:-75}"
work="${WORK:-$(mktemp -d)}"

cpu_c() {
  local top=0 t
  for f in /sys/class/hwmon/hwmon*/temp*_input; do
    case "$(cat "$(dirname "$f")/name")" in
      coretemp | k10temp | cpu_thermal) t=$(($(cat "$f") / 1000)); [ "$t" -gt "$top" ] && top=$t ;;
    esac
  done
  echo "$top"
}

for string in c9 fairy garland; do
  for layer in bulbs wall; do
    out="$work/${string}_${layer}.exr"
    nice -n 19 blender -b -t 4 -P "$here/lights.py" -- "$string" "$layer" "$out" "$samples" >"$out.log" 2>&1 &
    pid=$!
    held=""
    while kill -0 "$pid" 2>/dev/null; do
      t="$(cpu_c)"
      if [ -z "$held" ] && [ "$t" -gt "$max_c" ]; then
        kill -STOP "$pid"
        held=1
      elif [ -n "$held" ] && [ "$t" -lt $((max_c - 12)) ]; then
        kill -CONT "$pid"
        held=""
      fi
      sleep 1
    done
    wait "$pid" || true
    [ -s "$out" ] || { echo "$string $layer didn't render; see $out.log" >&2; exit 1; }
    echo "rendered $string $layer"
  done
done
"${PYTHON:-python3}" "$here/strips.py" "$work" "$here/../../web/src/assets/lights"
