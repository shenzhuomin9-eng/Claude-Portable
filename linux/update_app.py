#!/usr/bin/python3 -I
"""Install the Claude Desktop package bundled with this distribution."""
import json
import os
import pathlib
import subprocess
import sys
import time

STATE = pathlib.Path('/var/lib/claude-portable')
DEB = STATE / 'claude-desktop.deb'
TARGET = STATE / 'claude-version-target.txt'
VERSIONS = STATE / 'app-versions.txt'


def installed():
    result = subprocess.run(['dpkg-query', '-W', '-f=${Version}', 'claude-desktop'],
                            capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ''


def running_claude():
    """Return True when a Claude process runs in the instance network namespace."""
    namespace = None
    try:
        state = json.loads((STATE / 'network.json').read_text())
        namespace = state.get('namespace')
    except (OSError, ValueError, KeyError):
        namespace = None
    target_inode = None
    if namespace:
        try:
            target_inode = os.stat('/run/netns/' + str(namespace)).st_ino
        except OSError:
            target_inode = None
    for proc in pathlib.Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if proc.stat().st_uid != 1000:
                continue
            argv = (proc / 'cmdline').read_bytes().split(b'\0')
        except OSError:
            continue
        if not argv or argv[0] != b'/usr/lib/claude-desktop/claude-desktop':
            continue
        if target_inode is not None:
            try:
                if (proc / 'ns' / 'net').stat().st_ino != target_inode:
                    continue
            except OSError:
                continue
        return True
    return False


def main():
    if os.getuid() != 0:
        raise SystemExit('root_required')
    requested = sys.argv[2].strip() if len(sys.argv) == 3 and sys.argv[1] == '--target' else ''
    if running_claude():
        print(json.dumps({'ok': False, 'error': 'claude_running'}))
        raise SystemExit(1)
    if not DEB.is_file():
        print(json.dumps({'ok': False, 'error': 'bundled_package_missing'}))
        raise SystemExit(1)
    if requested:
        TARGET.write_text(requested + '\n')
    target = TARGET.read_text().strip() if TARGET.is_file() else ''
    current = installed()
    if target and current == target:
        print(json.dumps({'ok': True, 'unchanged': True, 'version': current}))
        return
    environment = dict(os.environ, DEBIAN_FRONTEND='noninteractive')
    result = None
    for attempt in range(4):
        result = subprocess.run(
            ['apt-get', 'install', '-y', '--no-install-recommends', str(DEB)],
            env=environment, capture_output=True, text=True)
        if result.returncode == 0:
            break
        if 'lock' not in ((result.stderr or '') + (result.stdout or '')).lower():
            break
        # Another apt process (for example a one-off background task) may hold
        # the frontend lock for a short time; wait instead of failing the update.
        subprocess.run(['pkill', '-9', '-f', 'unattended-upgrade'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(10)
    if result is not None and result.returncode != 0:
        # Dependency indexes may be stale on a long-lived image; refresh Ubuntu
        # mirrors and retry once. The Claude apt source is not needed for a local deb.
        subprocess.run(['apt-get', 'update'], env=environment,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        result = subprocess.run(
            ['apt-get', 'install', '-y', '--no-install-recommends', str(DEB)],
            env=environment, capture_output=True, text=True)
    if result is not None and result.returncode != 0:
        current = installed()
        if target and current == target:
            result = None
        else:
            print(json.dumps({'ok': False, 'error': 'package_install_failed',
                              'detail': (result.stderr or result.stdout)[-800:]}))
            raise SystemExit(1)
    current = installed()
    if target and current != target:
        print(json.dumps({'ok': False, 'error': 'version_mismatch', 'version': current}))
        raise SystemExit(1)
    lines = []
    if VERSIONS.is_file():
        lines = [line for line in VERSIONS.read_text().splitlines()
                 if line.strip() and not line.startswith('claude-desktop=')]
    lines.append('claude-desktop=' + (target or current))
    VERSIONS.write_text('\n'.join(lines) + '\n')
    print(json.dumps({'ok': True, 'version': current}))


if __name__ == '__main__':
    main()
