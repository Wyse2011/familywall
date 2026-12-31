#!/bin/sh
# Installs or updates Family Wall on Ubuntu or Debian. Safe to run again: your data is kept.
# Usage: sudo ./install.sh        (time zone: sudo TIMEZONE=America/Chicago ./install.sh)
set -eu

if [ "$(id -u)" -ne 0 ]; then
  echo "Please run this with sudo:  sudo ./install.sh"
  exit 1
fi
export DEBIAN_FRONTEND=noninteractive
if ! command -v python3 >/dev/null || [ ! -e /usr/share/zoneinfo/America/Denver ]; then
  apt-get update && apt-get install -y python3 tzdata
fi

cd "$(dirname "$0")"

# A fresh server is often set to UTC, which would put chores on the wrong day.
# Setting the files directly also works inside containers, where timedatectl can fail.
current_zone() { readlink -f /etc/localtime 2>/dev/null | sed 's|^.*/zoneinfo/||'; }
zone="${TIMEZONE:-}"
if [ -z "$zone" ]; then
  case "$(current_zone)" in
    UTC|Etc/UTC|Etc/UCT|UCT|Universal|Zulu|Etc/*|""|/etc/localtime) zone=America/Denver ;;
  esac
fi
if [ -n "$zone" ]; then
  [ -f "/usr/share/zoneinfo/$zone" ] || { echo "Unknown time zone: $zone"; exit 1; }
  ln -sfn "/usr/share/zoneinfo/$zone" /etc/localtime
  echo "$zone" > /etc/timezone
fi

id familywall >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin familywall
mkdir -p /opt/familywall
rm -rf /opt/familywall/web
cp -r server.py test_app.py web /opt/familywall/
rm -f /opt/familywall/COMMIT
chown -R root:root /opt/familywall
chmod -R a+rX /opt/familywall
install -m 755 update.sh /usr/local/sbin/familywall-update

cat > /etc/systemd/system/familywall.service <<'EOF'
[Unit]
Description=Family Wall
After=network.target time-sync.target

[Service]
User=familywall
StateDirectory=familywall
StateDirectoryMode=0700
ExecStart=/usr/bin/python3 /opt/familywall/server.py --port 8080 --data /var/lib/familywall
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable familywall >/dev/null 2>&1
systemctl restart familywall
sleep 2
if ! systemctl is-active --quiet familywall && systemd-detect-virt --container --quiet; then
  # Some containers don't allow this extra sandboxing. The container itself still isolates the app.
  sed -i '/^ProtectSystem=/d;/^ProtectHome=/d;/^PrivateTmp=/d' /etc/systemd/system/familywall.service
  systemctl daemon-reload
  systemctl reset-failed familywall || true
  systemctl restart familywall
  sleep 2
fi
if ! systemctl is-active --quiet familywall; then
  echo "It didn't start. Here is why:"
  journalctl -u familywall -n 20 --no-pager
  exit 1
fi

# Installed from a GitHub clone? Then check that repository for updates every five minutes.
updates="off (installed by hand)"
if command -v git >/dev/null && origin=$(git remote get-url origin 2>/dev/null); then
  branch=$(git symbolic-ref --short HEAD)
  rm -rf /opt/familywall-src
  git init -q --bare /opt/familywall-src
  git -C /opt/familywall-src remote add origin "$origin"
  printf 'BRANCH=%s\n' "$branch" > /etc/familywall-update.conf
  git rev-parse HEAD > /opt/familywall/COMMIT
  cat > /etc/systemd/system/familywall-update.service <<'EOF'
[Unit]
Description=Family Wall update check
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
Environment=HOME=/root
ExecStart=/usr/local/sbin/familywall-update
EOF
  cat > /etc/systemd/system/familywall-update.timer <<'EOF'
[Unit]
Description=Check for Family Wall updates

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload
  systemctl enable --now familywall-update.timer >/dev/null 2>&1
  systemctl restart familywall
  updates="on, from $origin ($branch)"
fi

ip=$(hostname -I | awk '{print $1}')
echo
echo "Family Wall is running. Time zone: $(current_zone)"
echo "  Wall screen:  http://$ip:8080"
echo "  Admin page:   http://$ip:8080/admin  (phone or computer)"
echo "  Kids tablets: http://$ip:8080/kids"
echo "  Updates:      $updates"
