#!/bin/bash
# Fixed-version portable runtime: never let Ubuntu unattended upgrades hold the
# dpkg frontend lock during deployment or later in-place updates.
pkill -9 -f unattended-upgrade >/dev/null 2>&1 || true
systemctl disable unattended-upgrades.service apt-daily.timer apt-daily-upgrade.timer >/dev/null 2>&1 || true
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "0";
APT::Periodic::Unattended-Upgrade "0";
EOF
exit 0
