#!/usr/bin/python3 -I
"""Report only whether the fixed app isolation boundaries are active."""
import json
import os
import pathlib
import subprocess

BASE = pathlib.Path('/opt/claude-portable')


def main():
    pid_namespace = pathlib.Path('/proc/self/ns/pid').stat().st_ino
    pid_namespace_init = pathlib.Path('/proc/1/comm').read_text().strip()
    network_namespace = os.readlink('/proc/self/ns/net')
    guard = {
        'uid': os.getuid(),
        'private_pid_namespace': str(pid_namespace) != os.environ.get('CP_HOST_PIDNS'),
        'pid_namespace_init_is_bwrap': pid_namespace_init == 'bwrap',
        'private_network_namespace': network_namespace == os.environ.get('CP_NETWORK_NAMESPACE'),
        'root_read_only': bool(os.statvfs('/').f_flag & os.ST_RDONLY),
        'home_is_private_mount': pathlib.Path('/home/runner').is_mount(),
        'windows_mounts_hidden': pathlib.Path('/mnt').is_mount() and not pathlib.Path('/mnt/c/Windows').exists(),
        'windows_interop_blocked': False,
    }
    try:
        result = subprocess.run([str(BASE / 'interop-probe.exe')], capture_output=True, timeout=3,
                                check=False)
        guard['windows_interop_blocked'] = False
        guard['windows_interop_probe_returncode'] = result.returncode
    except OSError as error:
        guard['windows_interop_blocked'] = error.errno in (8, 13)
        guard['windows_interop_errno'] = error.errno
    except subprocess.TimeoutExpired:
        guard['windows_interop_blocked'] = False
        guard['windows_interop_timeout'] = True
    guard['passed'] = (guard['uid'] == 1000 and guard['private_pid_namespace'] and
                       guard['pid_namespace_init_is_bwrap'] and
                       guard['private_network_namespace'] and guard['root_read_only'] and
                       guard['home_is_private_mount'] and guard['windows_mounts_hidden'] and
                       guard['windows_interop_blocked'])
    print(json.dumps(guard, sort_keys=True))
    return 0 if guard['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
