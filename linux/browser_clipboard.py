#!/usr/bin/python3 -I
"""Copy text into the shared Windows clipboard through the WSLg session."""
import os
import shutil
import subprocess
import sys

LIMIT = 1024 * 1024


def main():
    data = sys.stdin.buffer.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise SystemExit('clipboard_too_large')
    if os.getuid() == 0:
        prefix = ['setpriv', '--reuid=runner', '--regid=runner', '--init-groups', 'env']
    else:
        prefix = ['env']
    if shutil.which('wl-copy'):
        environment = ['XDG_RUNTIME_DIR=/mnt/wslg/runtime-dir', 'WAYLAND_DISPLAY=wayland-0']
        result = subprocess.run(prefix + environment + ['wl-copy', '--type', 'text/plain'],
                                input=data, timeout=15)
        if result.returncode == 0:
            return
    xclip = shutil.which('xclip')
    if xclip:
        environment = ['DISPLAY=:0', 'XAUTHORITY=/mnt/wslg/.Xauthority']
        result = subprocess.run(prefix + environment + [xclip, '-selection', 'clipboard'],
                                input=data, timeout=15)
        if result.returncode == 0:
            return
    raise SystemExit('clipboard_unavailable')


if __name__ == '__main__':
    main()
