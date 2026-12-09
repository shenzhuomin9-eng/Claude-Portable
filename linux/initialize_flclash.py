#!/usr/bin/python3 -I
"""One-time empty-profile initialization, after the user accepts FlClash's notice."""
import json
import os
import pathlib
import signal
import sys
import time
sys.path.insert(0, '/opt/claude-portable')
import entry
import network

if os.getuid() != 0 or sys.argv[1:] != ['--user-accepted-disclaimer']:
    raise SystemExit('explicit_disclaimer_acceptance_required')
if (entry.STATE / 'instance.json').exists():
    raise SystemExit('already_configured_instance_preserved')
state = network.ensure()
preferences = pathlib.Path('/home/runner/.local/share/com.follow.clash/shared_preferences.json')
result = entry.launch_owned('control', ['python3', '-I', '/opt/claude-portable/control_session.py'],
                            extra={'FLCLASH_ACCEPT_DISCLAIMER': '1'})
record = json.loads((entry.STATE / 'control-process.json').read_text())
try:
    for _ in range(200):
        if preferences.exists():
            data = json.loads(preferences.read_text())
            config = json.loads(data.get('flutter.config', '{}'))
            if config.get('appSettingProps', {}).get('acceptedDisclaimerVersion', 0) >= 1:
                break
        time.sleep(.1)
    else:
        raise RuntimeError('empty_flclash_initialization_timeout')
finally:
    proc = pathlib.Path('/proc', str(record['pid']))
    try:
        if proc.stat().st_uid == 1000 and proc.joinpath('stat').read_text().rsplit(')', 1)[1].split()[19] == record['ticks']:
            os.killpg(record['pid'], signal.SIGTERM)
    except (FileNotFoundError, ProcessLookupError):
        pass
time.sleep(1)
print(json.dumps({'empty_flclash_initialized': True, 'credentials_imported': False}))
