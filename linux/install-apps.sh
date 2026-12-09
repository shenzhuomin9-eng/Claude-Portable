#!/bin/bash
# Build step: signed repositories only. Never import a user's application profile.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
test "$(id -u)" = 0
install -d -m 755 /etc/apt/keyrings /var/lib/claude-portable
verify_key() {
 local url="$1" destination="$2" expected="$3" tmp fingerprint
 tmp=$(mktemp)
 if [ -f "/var/cache/claude-portable/keys/$(basename "$destination")" ]; then
  cp "/var/cache/claude-portable/keys/$(basename "$destination")" "$tmp"
 else
  curl --fail --silent --show-error --location --retry 3 --retry-all-errors --connect-timeout 15 --max-time 120 "$url" -o "$tmp"
 fi
 fingerprint=$(gpg --batch --show-keys --with-colons "$tmp" | awk -F: '$1=="fpr"{print $10;exit}')
 if [ "$fingerprint" != "$expected" ]; then rm -f "$tmp"; echo 'Repository key fingerprint mismatch' >&2; exit 1; fi
 install -m 644 "$tmp" "$destination"
 rm -f "$tmp"
}
verify_key https://downloads.claude.ai/claude-desktop/key.asc /usr/share/keyrings/claude-desktop-archive-keyring.asc 31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE
verify_key https://packages.mozilla.org/apt/repo-signing-key.gpg /etc/apt/keyrings/packages.mozilla.org.asc 35BAA0B33E9EB396F59CA838C0BA5CE6DC6315A3
printf '%s\n' 'deb [arch=amd64 signed-by=/usr/share/keyrings/claude-desktop-archive-keyring.asc] https://downloads.claude.ai/claude-desktop/apt/stable stable main' >/etc/apt/sources.list.d/claude-desktop.list
printf '%s\n' 'deb [arch=amd64 signed-by=/etc/apt/keyrings/packages.mozilla.org.asc] https://packages.mozilla.org/apt mozilla main' >/etc/apt/sources.list.d/mozilla.list
cat >/etc/apt/preferences.d/claude-portable-mozilla <<'EOF'
Package: firefox
Pin: origin packages.mozilla.org
Pin-Priority: 1001

Package: firefox
Pin: release o=Ubuntu
Pin-Priority: -1
EOF
proxy="${https_proxy:-DIRECT}"
apt-get -o Acquire::http::Proxy=DIRECT -o Acquire::https::Proxy="$proxy" -o Acquire::Retries=3 -o Acquire::https::Timeout=20 -o APT::Update::Error-Mode=any update
# Release versions are pinned; never resolve a newer candidate on someone else's PC.
lock=/var/lib/claude-portable/app-versions.txt
if [ ! -f "$lock" ]; then
 printf '%s\n' 'claude-desktop=4.4212.0' 'firefox=159.0~build1' >"$lock.new"
 mv "$lock.new" "$lock"
fi
mapfile -t packages <"$lock"
apt-get -o Acquire::http::Proxy=DIRECT -o Acquire::https::Proxy="$proxy" -o Acquire::Retries=3 -o Acquire::https::Timeout=30 install -y --no-install-recommends "${packages[@]}"
dpkg-query -W -f='${Package}\t${Version}\n' >/var/lib/claude-portable/packages.tsv
desktop=/home/runner/.local/share/applications/claude-portable-firefox.desktop
config=/home/runner/.config/claude-portable/mimeapps.list
install -d -m 700 -o runner -g runner /home/runner/.local/share/applications /home/runner/.config/claude-portable
tmp=$(mktemp)
cat >"$tmp" <<'EOF'
[Desktop Entry]
# Claude Portable managed HTTPS login browser handler v1
Type=Application
Name=Claude Portable Login Browser
Exec=/opt/claude-portable/browser.py %u
NoDisplay=true
Terminal=false
MimeType=x-scheme-handler/http;x-scheme-handler/https;text/html;
EOF
if [ -e "$desktop" ]; then
 cmp -s "$tmp" "$desktop" || { rm -f "$tmp"; echo 'Refusing to overwrite another browser handler' >&2; exit 1; }
 rm -f "$tmp"
else
 chown runner:runner "$tmp";chmod 644 "$tmp";mv "$tmp" "$desktop"
fi
tmp=$(mktemp)
cat >"$tmp" <<'EOF'
[Default Applications]
x-scheme-handler/http=claude-portable-firefox.desktop
x-scheme-handler/https=claude-portable-firefox.desktop
text/html=claude-portable-firefox.desktop
EOF
if [ -e "$config" ]; then
 cmp -s "$tmp" "$config" || { rm -f "$tmp"; echo 'Refusing to overwrite another MIME preference file' >&2; exit 1; }
 rm -f "$tmp"
else
 chown runner:runner "$tmp";chmod 600 "$tmp";mv "$tmp" "$config"
fi
printf '%s\n' 'Signed application installation complete; applications were not launched.'
