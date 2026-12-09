#!/usr/bin/env python3
"""Narrow the private Xpra instance to display and pointer packets only.

Text, PNG and editing keys use the separate schema-bound input socket.
This modifies only this process, never the installed Xpra or system services.
"""
import sys
import json
import pathlib
from PIL import Image
# Xpra 3.1 window icons use the pre-Pillow-10 name. Local process only.
if not hasattr(Image, 'ANTIALIAS'):
    Image.ANTIALIAS = Image.Resampling.LANCZOS
from xpra.platform import init, set_default_name
set_default_name('Local Claude Display')
init()
from xpra.server.server_core import ServerCore
from xpra.server.server_base import ServerBase
from xpra.net.protocol import Protocol
from xpra.os_util import bytestostr
from xpra.server.source.networkstate_mixin import NetworkStateMixin

# A paused local viewer is not an abandoned Claude session. Keep ping replies
# for latency diagnostics, but never disconnect this private display for silence.
# Expired timer entries still need to be removed to avoid accumulating them.
def retain_local_viewer_on_ping_timeout(self, now_ms, timeout):
    self.check_ping_echo_timers.pop(now_ms, None)

NetworkStateMixin.check_ping_echo_timeout = retain_local_viewer_on_ping_timeout

ALLOWED = frozenset({
    'hello', 'disconnect', 'ping', 'ping_echo', 'damage-sequence',
    'desktop_size', 'buffer-refresh', 'pointer-position', 'button-action',
    'wheel-motion', 'focus', 'configure-window', 'map-window', 'unmap-window',
    'close-window', 'suspend', 'resume',
    Protocol.CONNECTION_LOST, Protocol.GIBBERISH, Protocol.INVALID,
})

def disabled_commands(self, *args):
    return 1, 'Control commands disabled for this local display'

ServerCore.process_control_command = disabled_commands
original_packet = ServerBase.process_packet

def display_packet(self, proto, packet):
    if not packet or bytestostr(packet[0]) not in ALLOWED:
        return  # Do not log rejected payloads.
    if bytestostr(packet[0]) == 'hello':
        if len(packet) < 2 or not isinstance(packet[1], dict):
            return
        caps = {}
        for key, value in packet[1].items():
            name = bytestostr(key)
            if name in {'request', 'command_request', 'start-new-session'} or name.endswith('_request'):
                continue
            caps[key] = value
        for name in ('keyboard', 'clipboard', 'file-transfer', 'printing',
                     'open-url', 'notifications', 'system_tray',
                     'xdg-menu-update', 'setting-change', 'sound.receive', 'sound.send'):
            caps[name] = False
        packet = (packet[0], caps, *packet[2:])
    return original_packet(self, proto, packet)

ServerBase.process_packet = display_packet

# Content-free startup diagnostics. Never record window metadata or packet bodies.
initial_data = ServerBase.send_initial_data
def checked_initial_data(self, source, caps, send_ui, share_count):
    from xpra.server import server_features
    state = pathlib.Path.home() / '.local/state/claude-portable/app/protocol-health.json'
    result = {'ui_requested': bool(send_ui), 'window_count': len(getattr(self, '_id_to_window', {})),
              'window_feature': bool(server_features.windows),
              'source_windows': bool(getattr(source, 'send_windows', False))}
    try:
        return initial_data(self, source, caps, send_ui, share_count)
    except Exception as error:
        result['error_type'] = type(error).__name__
        raise
    finally:
        state.write_text(json.dumps(result))
ServerBase.send_initial_data = checked_initial_data

if __name__ == '__main__':
    from xpra.scripts.main import main
    sys.exit(main(sys.argv[0], sys.argv))
