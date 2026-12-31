#!/bin/bash
# Installs the newest version from GitHub. Runs every five minutes from familywall-update.timer.
# A new version must pass its own tests as the unprivileged user before it goes live. If it then
# fails to start, the previous app and the data copied just beforehand are put back.
# This script never runs code from the repository as root.
set -euo pipefail

APP=/opt/familywall SRC=/opt/familywall-src DATA=/var/lib/familywall
FAILED=/var/lib/familywall-update.failed
BRANCH=main
[ -f /etc/familywall-update.conf ] && . /etc/familywall-update.conf

exec 9>/run/familywall-update.lock
flock -n 9 || exit 0

export GIT_TERMINAL_PROMPT=0
git -C "$SRC" fetch -q --depth 1 origin "$BRANCH"
new=$(git -C "$SRC" rev-parse FETCH_HEAD)
[ "$new" != "$(cat "$APP/COMMIT" 2>/dev/null || true)" ] || exit 0
[ "$new" != "$(cat "$FAILED" 2>/dev/null || true)" ] || exit 0

stage=$(mktemp -d /opt/familywall-new.XXXXXX)
trap 'rm -rf "$stage"' EXIT
git -C "$SRC" archive "$new" server.py test_app.py web | tar -x -C "$stage"
echo "$new" > "$stage/COMMIT"
chmod -R a+rX "$stage"

echo "Testing ${new:0:7}"
if ! runuser -u familywall -- timeout 180 python3 -B "$stage/test_app.py"; then
  echo "Skipped ${new:0:7}: its tests failed. The current version keeps running."
  echo "$new" > "$FAILED"
  exit 1
fi

healthy() {
  for _ in $(seq 20); do
    sleep 1
    python3 -c 'import urllib.request as u; u.urlopen("http://127.0.0.1:8080/api/state", timeout=3)' 2>/dev/null && return 0
  done
  return 1
}

rm -rf "$APP.previous" "$DATA.previous"
systemctl stop familywall
cp -a "$DATA" "$DATA.previous"
mv "$APP" "$APP.previous"
mv "$stage" "$APP"
systemctl start familywall || true
if healthy; then
  echo "Updated to ${new:0:7}"
  exit 0
fi

echo "${new:0:7} did not start. Going back to the previous version."
systemctl stop familywall || true
rm -rf "$APP" "$DATA"
mv "$APP.previous" "$APP"
mv "$DATA.previous" "$DATA"
echo "$new" > "$FAILED"
systemctl reset-failed familywall || true
systemctl start familywall
exit 1
