#!/usr/bin/python3 -I
"""Check listener ownership before trusting the local fixed-egress port."""
import json
import os
import pathlib
import re
import subprocess
import sys
import time
sys.path.insert(0, '/opt/claude-portable')
import network


def _port_owned_by_control(port, control_pid):
    result = subprocess.run(['ss', '-H', '-lntp', 'sport = :%d' % int(port)],
                            capture_output=True, text=True, check=True).stdout
    for candidate in re.findall(r'pid=(\d+)', result):
        proc = pathlib.Path('/proc', candidate)
        try:
            if proc.stat().st_uid != 1000 or os.readlink(proc / 'exe') != '/opt/FlClash/FlClashCore':
                continue
            pid = int(candidate)
            for _ in range(32):
                if pid == control_pid:
                    return True
                if pid <= 1:
                    break
                pid = int(pathlib.Path('/proc', str(pid), 'stat').read_text().rsplit(')', 1)[1].split()[1])
            # Core processes that reparent within the controller's original
            # session still have provable instance ownership.
            core_session = proc.joinpath('stat').read_text().rsplit(')', 1)[1].split()[3]
            control_session = pathlib.Path('/proc', str(control_pid), 'stat').read_text().rsplit(')', 1)[1].split()[3]
            if core_session == control_session == str(control_pid):
                return True
        except (OSError, ValueError, IndexError):
            continue
    return False


def active_port(state, controller=None):
    """Return the owned FlClashCore port (fixed_port preferred, then explicitly configured instance ports)."""
    if controller is None:
        record_file = network.BASE / 'control-process.json'
        if not record_file.is_file():
            return None
        controller = json.loads(record_file.read_text())
    record = controller
    try:
        parent = pathlib.Path('/proc', str(record['pid']))
        if parent.joinpath('stat').read_text().rsplit(')', 1)[1].split()[19] != record['ticks']:
            return None
    except (OSError, ValueError, KeyError, IndexError):
        # The controller can exit while a start is being verified; report not-ready
        # instead of aborting the whole start with an opaque file error.
        return None
    candidates = []
    for key in ('fixed_port', 'core_port', 'proxy_port'):
        val = state.get(key)
        if isinstance(val, int) and val not in candidates:
            candidates.append(val)
    for port in candidates:
        if _port_owned_by_control(port, record['pid']):
            return port
    return None


def ready(state):
    return active_port(state) is not None


if __name__ == '__main__':
    state = network.ensure()
    for _ in range(600):
        try:
            port = active_port(state)
            if port is not None:
                print(json.dumps({'owned_fixed_listener_ready': True, 'fixed_port': port}))
                raise SystemExit(0)
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(.1)
    print(json.dumps({'owned_fixed_listener_ready': False}))
    raise SystemExit(1)
