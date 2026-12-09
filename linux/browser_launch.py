#!/usr/bin/python3 -I
"""Launch the dedicated browser window on the shared Windows desktop (WSLg).

The browser runs inside the instance network namespace, so every request uses the
fixed-egress relay; the profile pins the same proxy in Firefox preferences.
"""
import json
import os
import pathlib
import pwd
import shutil
import subprocess
import sys
import time

BASE = pathlib.Path('/opt/claude-portable')
STATE = pathlib.Path('/var/lib/claude-portable')
HOME = pathlib.Path('/home/runner')
PROFILE = HOME / '.mozilla/claude-portable-browser'
LOG = HOME / '.local/run/claude-portable/browser.log'


def fail(code):
    print(json.dumps({'ok': False, 'error': code}))
    raise SystemExit(1)


def owner(name):
    entry = pwd.getpwnam(name)
    return entry.pw_uid, entry.pw_gid


def main():
    if os.getuid() != 0:
        fail('root_required')
    if not (pathlib.Path('/mnt/wslg/.X11-unix/X0').exists()
            and pathlib.Path('/mnt/wslg/runtime-dir').is_dir()):
        fail('windows_display_not_ready')
    firefox = shutil.which('firefox') or '/usr/bin/firefox'
    if not pathlib.Path(firefox).exists():
        fail('browser_not_installed')
    uid, gid = owner('runner')
    try:
        state = json.loads((STATE / 'network.json').read_text())
        namespace = str(state['namespace'])
        address = str(state['proxy_address'])
        port = int(state['proxy_port'])
    except (OSError, ValueError, KeyError, TypeError):
        fail('network_channel_not_ready')
    sys.path.insert(0, str(BASE))
    import wait_proxy
    try:
        ready = wait_proxy.ready(state)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
        ready = False
    if not ready:
        fail('network_channel_not_ready')
    PROFILE.mkdir(mode=0o700, parents=True, exist_ok=True)
    LOG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    for path in (PROFILE, LOG.parent):
        os.chown(path, uid, gid)
        path.chmod(0o700)
    preferences = [
        'user_pref("network.proxy.type", 1);',
        'user_pref("network.proxy.http", "%s");' % address,
        'user_pref("network.proxy.http_port", %d);' % port,
        'user_pref("network.proxy.ssl", "%s");' % address,
        'user_pref("network.proxy.ssl_port", %d);' % port,
        'user_pref("network.proxy.share_proxy_settings", true);',
        'user_pref("network.proxy.no_proxies_on", "localhost,127.0.0.1,::1");',
        'user_pref("network.trr.mode", 5);',
        'user_pref("network.dns.disablePrefetch", true);',
        'user_pref("network.prefetch-next", false);',
        'user_pref("network.http.http3.enable", false);',
        'user_pref("security.sandbox.content.level", 0);',
        'user_pref("browser.shell.checkDefaultBrowser", false);',
        'user_pref("browser.aboutwelcome.enabled", false);',
        'user_pref("datareporting.policy.dataSubmissionEnabled", false);',
        'user_pref("toolkit.telemetry.enabled", false);',
    ]
    user_js = PROFILE / 'user.js'
    user_js.write_text('\n'.join(preferences) + '\n')
    os.chown(user_js, uid, gid)
    user_js.chmod(0o600)
    environment = {
        'HOME': str(HOME), 'USER': 'runner', 'LOGNAME': 'runner',
        'PATH': '/usr/local/bin:/usr/bin:/bin',
        'DISPLAY': ':0', 'XAUTHORITY': '/mnt/wslg/.Xauthority',
        'XDG_RUNTIME_DIR': '/mnt/wslg/runtime-dir', 'GDK_BACKEND': 'x11',
        'MOZ_ENABLE_WAYLAND': '0', 'MOZ_CRASHREPORTER_DISABLE': '1',
        'MOZ_DISABLE_CONTENT_SANDBOX': '1', 'MOZ_DISABLE_GMP_SANDBOX': '1',
        'MOZ_DISABLE_RDD_SANDBOX': '1', 'MOZ_DISABLE_SOCKET_PROCESS_SANDBOX': '1',
    }
    prefix = ['ip', 'netns', 'exec', namespace, 'setpriv',
              '--reuid=runner', '--regid=runner', '--init-groups',
              '--bounding-set=-all', '--no-new-privs', 'env']
    prefix += ['%s=%s' % (key, value) for key, value in environment.items()]

    def running():
        for proc in pathlib.Path('/proc').iterdir():
            if not proc.name.isdigit():
                continue
            try:
                command = (proc / 'cmdline').read_bytes().split(b'\0')
            except OSError:
                continue
            if str(PROFILE).encode() in command and any(part.endswith(b'firefox') for part in command[:2]):
                return True
        return False

    if running():
        # Firefox cannot reliably accept a remote command for this dedicated
        # profile (the second invocation waits on the profile lock). Treat a
        # running browser as an idempotent success instead of spawning a
        # duplicate process that can corrupt the profile.
        print(json.dumps({'ok': True, 'reused': True}))
        return
    with LOG.open('ab') as output:
        subprocess.Popen(prefix + [firefox, '--profile', str(PROFILE),
                                   '--new-window', 'https://claude.ai/'],
                         stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                         start_new_session=True)
    for _ in range(80):
        if running():
            print(json.dumps({'ok': True, 'reused': False}))
            return
        time.sleep(0.25)
    fail('browser_start_failed')


if __name__ == '__main__':
    main()
