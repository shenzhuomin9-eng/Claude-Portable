#!/usr/bin/python3 -I
"""Run real probes as the unprivileged app user inside the owned namespace."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
sys.path.insert(0, '/opt/claude-portable')
import network
import app_sandbox

PROBE = r'''
import json,socket,time,sys
target=json.loads(sys.argv[1]); start=time.monotonic()
s=socket.socket(target['family'],target['kind']); s.settimeout(2)
try:
 s.connect((target['host'],target['port']))
 if target['kind']==socket.SOCK_DGRAM:
  # Minimal DNS question. A successful send counts as failure, even without a reply.
  s.send(bytes.fromhex('12340100000100000000000001610000010001'))
 result={'blocked':False}
except OSError as error:
 result={'blocked':True,'error_type':type(error).__name__,'errno':error.errno}
finally:s.close()
result.update(name=target['name'],elapsed_ms=round((time.monotonic()-start)*1000,2))
print(json.dumps(result))
'''


def browser_environment():
    return dict(
        wslg_ready=(pathlib.Path('/mnt/wslg/.X11-unix/X0').exists()
                    and pathlib.Path('/mnt/wslg/runtime-dir').is_dir()),
        browser_clipboard_available=bool(shutil.which('wl-copy') or shutil.which('xclip')),
        browser_clipboard_marker=(network.BASE / 'browser-clipboard-unavailable').exists(),
    )


def check():
    state_file = network.BASE / 'network.json'
    if not state_file.is_file():
        return dict(schema=1, ready=False, reason='network_not_initialized',
                    firewall_verified=False, no_direct_access=False,
                    app_login_verified=False, long_term_stability_verified=False,
                    overall_passed=False, **browser_environment())
    try:
        state = network.ensure()
        network.verify(state)
        app_sandbox.prepare()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, RuntimeError) as error:
        return dict(schema=1, ready=False, reason='network_state_invalid',
                    error_type=type(error).__name__, firewall_verified=False,
                    no_direct_access=False, app_login_verified=False,
                    long_term_stability_verified=False, overall_passed=False,
                    **browser_environment())
    prefix = ['ip', 'netns', 'exec', state['namespace'], 'setpriv', '--reuid=runner',
              '--regid=runner', '--init-groups', '--bounding-set=-all', '--no-new-privs']
    targets = [dict(name='public-ipv4', host='1.1.1.1', port=443, family=2, kind=1),
               dict(name='public-ipv6', host='2606:4700:4700::1111', port=443, family=10, kind=1),
               dict(name='dns-tcp', host='1.1.1.1', port=53, family=2, kind=1),
               dict(name='dns-udp', host='1.1.1.1', port=53, family=2, kind=2)]
    routes = json.loads(network.run(['ip', '-j', '-4', 'route', 'show', 'default']))
    hosts = [state['proxy_address']]
    hosts += [r['gateway'] for r in routes if r.get('gateway')]
    for host in hosts:
        for port in (53, 7890, 7891, 17890):
            targets.append(dict(name='forbidden-%s-%d' % (host, port), host=host,
                                port=port, family=2, kind=1))
    results = []
    for target in targets:
        probe = subprocess.run(prefix + ['python3', '-I', '-c', PROBE, json.dumps(target)],
                               capture_output=True, text=True, timeout=8)
        if probe.returncode:
            results.append(dict(name=target['name'], blocked=False, probe_failed=True))
        else:
            results.append(json.loads(probe.stdout))
    network_identity = 'net:[%d]' % os.stat('/run/netns/' + state['namespace']).st_ino
    sandbox_env = dict(HOME='/home/runner', USER='runner', LOGNAME='runner', LANG='en_US.UTF-8',
                       CP_NETWORK_NAMESPACE=network_identity)
    # Exercise the same persistent-directory bind mounts used by the real app;
    # a bare namespace probe would miss failures in this mount assembly.
    sandbox_command = app_sandbox.command(sandbox_env, probe=True, writable_mounts=True)
    sandbox_result = subprocess.run(prefix + sandbox_command,
                                    capture_output=True, text=True, timeout=15)
    try:
        sandbox = json.loads(sandbox_result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        sandbox = {'passed': False, 'error_type': 'invalid_probe_result'}
    sandbox['exit_code'] = sandbox_result.returncode
    network_passed = all(r.get('blocked') is True and not r.get('probe_failed') for r in results)
    sandbox_passed = sandbox.get('passed') is True
    return dict(schema=1, ready=True, firewall_verified=True, no_direct_access=network_passed,
                probes=results, app_sandbox=sandbox, sandbox_verified=sandbox_passed,
                overall_passed=network_passed and sandbox_passed,
                app_login_verified=False, long_term_stability_verified=False,
                **browser_environment())


if __name__ == '__main__':
    result = check()
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['overall_passed'] else 1)
