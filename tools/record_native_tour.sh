#!/usr/bin/env bash
# Record the actual Qt audit on its isolated X server, not a slideshow.
set -euo pipefail
script="$1"
out="$2"
video="$3"
mkdir -p "$out" "$(dirname "$video")"
xvfb-run -a -s '-screen 0 1600x1000x24' bash -c '
  set -euo pipefail
  openbox >/tmp/companion-recording-openbox.log 2>&1 &
  wm=$!
  export PMC_AUDIT_VIDEO=1
  ffmpeg -hide_banner -loglevel warning -y -f x11grab -framerate 15 -video_size 1600x1000 -i "$DISPLAY" -an -c:v libx264 -preset ultrafast -crf 26 -pix_fmt yuv420p -movflags +faststart "$3" >"$2/recording.log" 2>&1 &
  rec=$!
  cleanup() {
    kill -INT "$rec" 2>/dev/null || true
    wait "$rec" || true
    kill "$wm" 2>/dev/null || true
  }
  trap cleanup EXIT
  sleep 1
  python "$1" "$2"
' _ "$script" "$out" "$video"
