#!/usr/bin/python3 -I
"""Unprivileged private display session. A viewer disconnect never kills the app."""
import fcntl
import json
import os
import pathlib
import queue
import re
import signal
import socket
import stat
import struct
import subprocess
import sys
import threading
import time

BASE = pathlib.Path('/opt/claude-portable')
sys.path.insert(0, str(BASE))
STATE = pathlib.Path.home() / '.local/state/claude-portable/app'


def diagnostic(stage, **safe_fields):
    """Persist allowlisted, content-free startup state for the root launcher."""
    payload = {'stage': stage}
    for name in ('xpra_returncode', 'input_returncode', 'application_returncode', 'dbus_returncode'):
        value = safe_fields.get(name)
        if isinstance(value, int) or value is None:
            payload[name] = value
    target = STATE / 'diagnostic.json'
    temporary = target.with_suffix('.new')
    temporary.write_text(json.dumps(payload, separators=(',', ':')))
    temporary.replace(target)


def ticks(pid):
    try:
        return pathlib.Path('/proc', str(pid), 'stat').read_text().rsplit(')', 1)[1].split()[19]
    except (FileNotFoundError, ProcessLookupError):
        return None


def main():
    if os.getuid() != 1000 or os.readlink('/proc/self/ns/net') != os.environ['CP_NETWORK_NAMESPACE']:
        raise RuntimeError('isolated_normal_user_required')
    pid_namespace = str(pathlib.Path('/proc/self/ns/pid').stat().st_ino)
    pid_namespace_init = pathlib.Path('/proc/1/comm').read_text().strip()
    if pid_namespace == os.environ.get('CP_HOST_PIDNS') or pid_namespace_init != 'bwrap':
        raise RuntimeError('private_pid_namespace_not_verified')
    os.umask(0o077)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    (STATE / 'health.json').unlink(missing_ok=True)
    diagnostic('session_started')
    with (STATE / 'session.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        guard = {'schema': 2, 'windows_drive_visible': pathlib.Path('/mnt/c/Windows').exists(),
                 'private_pid_namespace': True, 'pid_namespace_init_is_bwrap': True,
                 'windows_interop_blocked': False,
                 'root_filesystem_read_only': os.statvfs('/').f_flag & os.ST_RDONLY != 0,
                 'home_mount_private': pathlib.Path('/home/runner').is_mount(),
                 'windows_mounts_hidden': pathlib.Path('/mnt').is_mount()}
        try:
            subprocess.run([str(BASE / 'interop-probe.exe')], capture_output=True, timeout=3, check=False)
        except OSError as error:
            guard['windows_interop_blocked'] = error.errno in (8, 13)
            guard['windows_interop_errno'] = error.errno
        except subprocess.TimeoutExpired:
            guard['windows_interop_blocked'] = False
        if (guard['windows_drive_visible'] or not guard['windows_interop_blocked'] or
                not guard['private_pid_namespace'] or not guard['root_filesystem_read_only'] or
                not guard['home_mount_private'] or not guard['windows_mounts_hidden']):
            (STATE / 'sandbox-health.json').write_text(json.dumps(guard))
            raise RuntimeError('windows_access_guard_not_verified')
        guard['sandbox_verified'] = True
        (STATE / 'sandbox-health.json').write_text(json.dumps(guard))
        diagnostic('sandbox_verified')
        record = STATE / 'processes.json'
        if record.exists():
            old = json.loads(record.read_text())
            if any(ticks(p['pid']) == p['ticks'] for p in old):
                raise RuntimeError('existing_session_preserved')
        for stale_sock in ('manager.sock', 'display.sock', 'control.sock', 'display-ended', 'input-failed'):
            (STATE / stale_sock).unlink(missing_ok=True)
        auth = STATE / 'Xauthority'
        subprocess.run(['xauth', '-f', str(auth), 'add', ':90', 'MIT-MAGIC-COOKIE-1',
                        os.urandom(16).hex()], check=True, capture_output=True)
        auth.chmod(0o600)
        runtime = STATE / 'run'
        runtime.mkdir(mode=0o700, exist_ok=True)
        conf = STATE / 'conf'
        conf.mkdir(mode=0o700, exist_ok=True)
        env = dict(os.environ, DISPLAY=':90', XAUTHORITY=str(auth), GDK_BACKEND='x11',
                   XDG_RUNTIME_DIR=str(runtime), XPRA_LOG_COLOUR='0', XPRA_USE_PROCESS_GROUP='0',
                   XPRA_SYSTEM_CONF_DIRS=str(conf), XPRA_USER_CONF_DIRS=str(conf),
                   XPRA_DEFAULT_CONF_DIRS=str(conf), XPRA_SCRIPT_BIN_DIRS=str(conf))
        for key in ('WAYLAND_DISPLAY', 'SESSION_MANAGER', 'DBUS_SESSION_BUS_ADDRESS'):
            env.pop(key, None)
        env['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=' + str(runtime / 'bus')
        ping = subprocess.run(['dbus-send', '--session', '--reply-timeout=1000', '--print-reply',
                 '--dest=org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus.ListNames'],
                 env=env, capture_output=True)
        if ping.returncode:
            bus = subprocess.run(['dbus-daemon', '--session', '--fork',
                 '--address=' + env['DBUS_SESSION_BUS_ADDRESS']], env=env, check=True,
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            diagnostic('dbus_ready', dbus_returncode=bus.returncode)
        else:
            diagnostic('dbus_ready', dbus_returncode=ping.returncode)
        options = ['--daemon=no', '--socket-dir=' + str(STATE), '--socket-dirs=' + str(STATE),
                   '--socket-permissions=600', '--bind=' + str(STATE / 'display.sock'),
                   '--xvfb=/usr/lib/xorg/Xorg -noreset -nolisten tcp +extension RANDR '
                   '-config /etc/xpra/xorg.conf -logfile ' + str(STATE / 'xorg.log') +
                   ' -auth ' + str(auth),
                   '--exit-with-children=no', '--mdns=no', '--pulseaudio=no', '--dbus-launch=',
                   '--dbus-proxy=no', '--dbus-control=no', '--notifications=no', '--webcam=no',
                   '--printing=no', '--file-transfer=no', '--open-files=no', '--open-url=no',
                   '--clipboard=no', '--mmap=no', '--speaker=off', '--microphone=off', '--html=off',
                   '--input-method=none', '--start-new-commands=no', '--remote-logging=no',
                   '--system-tray=no', '--xsettings=yes', '--sharing=yes', '--encoding=png',
                   '--encodings=png,rgb,jpeg', '--quality=90', '--speed=90', '--opengl=no',
                   '--dpi=96', '--resize-display=yes', '--keyboard-sync=no']
        # Component stderr may contain application URLs. Keep it out of diagnostic logs.
        xpra = subprocess.Popen(['python3', str(BASE / 'xpra_display_only.py'), 'start', ':90'] + options,
                env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True)
        diagnostic('display_starting')
        processes = [dict(pid=xpra.pid, ticks=ticks(xpra.pid), kind='display')]
        record.write_text(json.dumps(processes))
        for _ in range(100):
            if xpra.poll() is not None:
                diagnostic('display_process_exited', xpra_returncode=xpra.returncode)
                raise RuntimeError('display_start_failed')
            if (STATE / 'display.sock').is_socket():
                break
            time.sleep(.1)
        else:
            diagnostic('display_socket_timeout', xpra_returncode=xpra.poll())
            raise RuntimeError('display_timeout')
        diagnostic('display_ready')
        def spawn(script, arguments=()):
            return subprocess.Popen(['python3', '-I' if script == 'launch_app.py' else str(BASE / script)] +
                ([str(BASE / script)] if script == 'launch_app.py' else []) + list(arguments),
                env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True)
        for marker in ('display-ended', 'input-failed'):
            (STATE / marker).unlink(missing_ok=True)
        backend = spawn('input_backend.py', ('--state-dir', str(STATE)))
        for _ in range(30):
            if backend.poll() is not None:
                diagnostic('input_backend_exited', input_returncode=backend.returncode)
                raise RuntimeError('input_backend_start_failed')
            if (STATE / 'control.sock').is_socket():
                break
            time.sleep(.1)
        else:
            diagnostic('input_backend_exited', input_returncode=backend.poll())
            raise RuntimeError('input_backend_start_failed')
        diagnostic('input_backend_ready')
        def application_ready():
            try:
                probe = subprocess.run([sys.executable, '-I', str(BASE / 'application_ready.py')],
                                       env=env, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, timeout=3)
                return probe.returncode == 0
            except subprocess.TimeoutExpired:
                return False
        application = spawn('launch_app.py')
        diagnostic('application_start_requested')
        requests = queue.Queue(maxsize=8)
        manager = STATE / 'manager.sock'
        if manager.exists():
            info = manager.lstat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
                raise RuntimeError('unsafe_manager_socket')
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe.connect(str(manager))
                raise RuntimeError('existing_manager_preserved')
            except ConnectionRefusedError:
                manager.unlink()
            finally:
                probe.close()
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(manager)); manager.chmod(0o600); listener.listen(4)
        diagnostic('manager_ready')
        def accept():
            while True:
                connection, _ = listener.accept()
                connection.settimeout(3)
                try:
                    _, uid, _ = struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                    chunks = bytearray()
                    while b'\n' not in chunks and len(chunks) <= 64:
                        part = connection.recv(65 - len(chunks))
                        if not part:
                            break
                        chunks.extend(part)
                    command = bytes(chunks)
                    if uid != os.getuid() or command not in (b'open\n', b'status\n'):
                        connection.close(); continue
                    requests.put_nowait((command, connection))
                except (OSError, queue.Full):
                    connection.close()
        threading.Thread(target=accept, daemon=True).start()
        while True:
            try:
                command, connection = requests.get(timeout=.5)
                try:
                    if command == b'open\n' and application.poll() is not None and xpra.poll() is None:
                        application = spawn('launch_app.py')
                    connection.sendall(json.dumps({'application_running': application.poll() is None,
                        'application_ready': application.poll() is None and xpra.poll() is None and application_ready(),
                        'application_exit_code': application.poll(),
                        'display_running': xpra.poll() is None, 'input_running': backend.poll() is None}).encode() + b'\n')
                except OSError:
                    pass
                finally:
                    connection.close()
            except queue.Empty:
                pass
            if xpra.poll() is not None:
                diagnostic('display_process_exited', xpra_returncode=xpra.returncode)
                (STATE / 'display-ended').touch(exist_ok=True)
                # Keep this PID namespace alive; never explicitly kill an application for a display failure.
            elif backend.poll() is not None:
                backend = spawn('input_backend.py', ('--state-dir', str(STATE)))
                diagnostic('input_backend_restarted', input_returncode=backend.poll())


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        if STATE.is_dir() and STATE.stat().st_uid == os.getuid():
            code = str(error) if isinstance(error, RuntimeError) else ''
            if not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', code):
                code = 'unclassified_runtime_error'
            (STATE / 'health.json').write_text(json.dumps({'ready': False,
                'error_type': type(error).__name__, 'error_code': code}))
        raise
