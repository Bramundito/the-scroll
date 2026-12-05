#!/usr/bin/env bash
set -euo pipefail

trial_dir="$1"
preview="$trial_dir/preview"
mkdir -p "$preview"
cp index.html styles.css app.js server.mjs "$preview/"
cp "$trial_dir/edition/news.json" "$preview/news.json"
cat > "$preview/README.txt" <<'EOF'
GitHub Actions trial preview (unpublished).
Open desktop.png or mobile.png for screenshots.
For the interactive reader, run node server.mjs from this directory and open
http://127.0.0.1:4173/ in your browser.
EOF

if ! command -v google-chrome >/dev/null; then
  echo 'Chrome is unavailable. The interactive preview is still included.'
  exit 0
fi

cd "$preview"
HOST=127.0.0.1 PORT=4173 node server.mjs > "$trial_dir/reports/preview-server.log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
curl --retry 8 --retry-delay 1 --retry-connrefused --fail --silent http://127.0.0.1:4173/ >/dev/null
for view in desktop mobile; do
  size=1280,900
  if [[ "$view" == mobile ]]; then
    size=390,844
  fi
  timeout 25s google-chrome --headless --no-sandbox --disable-dev-shm-usage \
    --window-size="$size" --virtual-time-budget=9000 --screenshot="$view.png" \
    http://127.0.0.1:4173/ >> "$trial_dir/reports/browser-preview.log" 2>&1
  test -s "$view.png"
done
