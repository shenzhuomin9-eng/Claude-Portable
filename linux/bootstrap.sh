#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
test "$(id -u)" = 0
test "$(. /etc/os-release; printf '%s' "$VERSION_ID")" = 24.04
python3 - <<'PY'
from pathlib import Path
for source in Path('/etc/apt/sources.list.d').glob('ubuntu.sources'):
    text = source.read_text()
    source.write_text(text.replace('http://archive.ubuntu.com/', 'https://archive.ubuntu.com/').replace('http://security.ubuntu.com/', 'https://security.ubuntu.com/'))
PY
apt-get -o Acquire::Retries=3 -o Acquire::https::Timeout=30 -o APT::Update::Error-Mode=any update
apt-get install -y --no-install-recommends ca-certificates curl gnupg python3 python3-gi python3-yaml python3-pil python3-xlib python3-nftables iproute2 nftables bubblewrap dbus-x11 gnome-keyring libsecret-tools locales tzdata fonts-noto-cjk fcitx5 fcitx5-chinese-addons xauth xserver-xorg-video-dummy xvfb xpra xterm xdg-utils openssl
locale-gen en_US.UTF-8
update-locale LANG=en_US.UTF-8
id runner >/dev/null 2>&1 || useradd -m -s /bin/bash runner
passwd -l runner
install -d -m 700 -o runner -g runner /home/runner/.local /home/runner/.local/state /home/runner/.local/share /home/runner/.config /home/runner/Transfers
install -d -m 700 -o runner -g runner /home/runner/.local/state/claude-portable /home/runner/Transfers/inbox /home/runner/Transfers/outbox
install -d -m 755 /opt/claude-portable /var/lib/claude-portable
cat >/etc/wsl.conf <<'EOF'
[boot]
systemd=true
[user]
default=runner
[automount]
enabled=false
mountFsTab=false
[interop]
enabled=false
appendWindowsPath=false
[time]
useWindowsTimezone=false
EOF
dpkg-query -W -f='${Package}\t${Version}\n' >/var/lib/claude-portable/packages.tsv
printf '%s\n' 'Bootstrap complete; proxy and application configuration still required.'
