#!/bin/bash
# Install the clipboard clients used by the dedicated browser bridge.
# The base image may have no apt lists, so refresh them with bounded timeouts.
# A missing client only disables the text bridge; it must not fail the install.
set -u

STATE=/var/lib/claude-portable
MARKER="$STATE/browser-clipboard-unavailable"

if ! command -v wl-copy >/dev/null 2>&1 || ! command -v xclip >/dev/null 2>&1; then
  DEBIAN_FRONTEND=noninteractive apt-get     -o Acquire::http::Timeout=20     -o Acquire::https::Timeout=20     -o Acquire::Retries=2     update >/dev/null 2>&1 || true
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends     wl-clipboard xclip >/dev/null 2>&1 || true
fi

if ! command -v wl-copy >/dev/null 2>&1 && ! command -v xclip >/dev/null 2>&1; then
  mkdir -p "$STATE"
  printf '%s
' 'browser clipboard client unavailable' > "$MARKER"
  chmod 644 "$MARKER"
  echo '{"ok":false,"error":"browser_clipboard_unavailable"}'
  exit 0
fi

rm -f "$MARKER"
exit 0
