#!/usr/bin/python3 -I
"""Fixed administrative actions only. No browser data or user commands accepted."""
import fcntl
import grp
import ipaddress
import json
import os
import ntpath
import pathlib
import re
import signal
import subprocess
import sys
import time
import zoneinfo
sys.path.insert(0, '/opt/claude-portable')
import network
import app_sandbox
import wait_proxy

BASE = pathlib.Path('/opt/claude-portable')
STATE = pathlib.Path('/var/lib/claude-portable')


def validate_workspace(path, install_directory=None):
    if not isinstance(path, str) or not path.strip():
        raise ValueError('workspace_path_required')
    clean = ntpath.normpath(path.strip().replace('/', '\\'))
    drive, tail = ntpath.splitdrive(clean)
    if not re.fullmatch(r'[A-Za-z]:', drive) or tail in ('', '\\') or not tail.startswith('\\'):
        raise ValueError('workspace_drive_root_forbidden')
    lowered = clean.casefold()
    forbidden = [drive + '\\Windows', drive + '\\Program Files',
                 drive + '\\Program Files (x86)', drive + '\\ProgramData']
    if any(lowered == value.casefold() or lowered.startswith(value.casefold() + '\\')
           for value in forbidden):
        raise ValueError('workspace_system_directory_forbidden')
    if re.fullmatch(r'[a-z]:\\users\\[^\\]+', lowered):
        raise ValueError('workspace_user_root_forbidden')
    if install_directory:
        install = ntpath.normpath(install_directory).casefold()
        app = ntpath.join(install, 'app')
        if lowered == install or install.startswith(lowered + '\\') or lowered == app or lowered.startswith(app + '\\'):
            raise ValueError('workspace_install_directory_forbidden')
    return clean


def setup_workspace(workspace_win_path, install_directory=None):
    clean_path = validate_workspace(workspace_win_path, install_directory)
    staging = pathlib.Path('/run/claude-portable-workspace')
    marker = pathlib.Path('/run/claude-portable-workspace.source')
    staging.mkdir(parents=True, exist_ok=True)
    mounted = subprocess.run(['mountpoint', '-q', str(staging)], check=False).returncode == 0
    if mounted:
        if not marker.is_file() or marker.read_text().casefold() != clean_path.casefold():
            raise RuntimeError('workspace_mount_changed_restart_required')
    else:
        result = subprocess.run(['mount', '-t', 'drvfs', clean_path, str(staging),
                                 '-o', 'uid=1000,gid=1000,umask=077'],
                                capture_output=True, text=True, check=False)
        if result.returncode:
            raise RuntimeError('workspace_mount_failed')
        marker.write_text(clean_path)
        marker.chmod(0o600)
    return str(staging)


def teardown_workspace():
    staging = pathlib.Path('/run/claude-portable-workspace')
    if subprocess.run(['mountpoint', '-q', str(staging)], check=False).returncode == 0:
        result = subprocess.run(['umount', str(staging)], check=False)
        if result.returncode:
            raise RuntimeError('workspace_unmount_failed')
    pathlib.Path('/run/claude-portable-workspace.source').unlink(missing_ok=True)


def safe_session_diagnostics():
    """Return only content-free startup fields, never paths, process args or app data."""
    app_state = pathlib.Path('/home/runner/.local/state/claude-portable/app')
    result = {}
    for filename, field_names in (
        ('health.json', ('error_type', 'error_code')),
        ('diagnostic.json', ('stage', 'xpra_returncode', 'input_returncode',
                             'application_returncode', 'dbus_returncode')),
    ):
        try:
            data = json.loads((app_state / filename).read_text())
            for name in field_names:
                value = data.get(name)
                if name.endswith('returncode') and (not isinstance(value, int) and value is not None):
                    continue
                if name in ('stage', 'error_type', 'error_code') and isinstance(value, str) and re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]{0,63}', value):
                    result[name] = value
                elif name.endswith('returncode') and (isinstance(value, int) or value is None):
                    result[name] = value
        except (OSError, ValueError, TypeError):
            pass
    try:
        record = json.loads((STATE / 'session-process.json').read_text())
        root_pid = str(record['pid'])
        stat_line = pathlib.Path('/proc', root_pid, 'stat').read_text()
        result['session_alive'] = stat_line.rsplit(')', 1)[1].split()[19] == record['ticks']
        tree = []
        pending = [(root_pid, 0)]
        seen = set()
        while pending and len(tree) < 8:
            pid, depth = pending.pop(0)
            if pid in seen or depth > 4:
                continue
            seen.add(pid)
            try:
                proc = pathlib.Path('/proc', pid)
                comm = proc.joinpath('comm').read_text().strip()
                wchan = proc.joinpath('wchan').read_text().strip()
                children = proc.joinpath('task', pid, 'children').read_text().split()
                tree.append({'process': comm, 'wait': wchan[:48]})
                pending.extend((child, depth + 1) for child in children)
            except (OSError, ValueError):
                pass
        result['session_process_tree'] = tree
    except (OSError, ValueError, KeyError, IndexError):
        result['session_alive'] = False
    return result


def user_command(argv, namespace=None, extra=None, proxy_group=False):
    prefix = ['ip', 'netns', 'exec', namespace] if namespace else []
    if proxy_group:
        try:
            grp.getgrnam('cp-proxy')
            prefix += ['setpriv', '--reuid=runner', '--regid=cp-proxy', '--groups=runner,cp-proxy',
                       '--bounding-set=-all', '--no-new-privs']
        except KeyError:
            prefix += ['setpriv', '--reuid=runner', '--regid=runner', '--init-groups',
                       '--bounding-set=-all', '--no-new-privs']
    else:
        prefix += ['setpriv', '--reuid=runner', '--regid=runner', '--init-groups',
                   '--bounding-set=-all', '--no-new-privs']
    env = dict(HOME='/home/runner', USER='runner', LOGNAME='runner',
               PATH='/usr/local/bin:/usr/bin:/bin', LANG='en_US.UTF-8')
    env.update(extra or {})
    return prefix + argv, env


def launch_owned(kind, argv, namespace=None, extra=None, proxy_group=False):
    record = STATE / (kind + '-process.json')
    if record.exists():
        old = json.loads(record.read_text())
        try:
            proc = pathlib.Path('/proc', str(old['pid']))
            ticks = proc.joinpath('stat').read_text().rsplit(')', 1)[1].split()[19]
            if ticks == old['ticks']:
                return {'reused': True, 'pid': old['pid']}
        except (FileNotFoundError, ProcessLookupError):
            pass
    command, env = user_command(argv, namespace, extra, proxy_group=proxy_group)
    process = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    ticks = None
    for _ in range(40):
        try:
            ticks = pathlib.Path('/proc', str(process.pid), 'stat').read_text().rsplit(')', 1)[1].split()[19]
            break
        except OSError:
            time.sleep(0.05)
    if ticks is None:
        raise RuntimeError('owned_' + kind + '_start_failed')
    record.write_text(json.dumps(dict(pid=process.pid, ticks=ticks)))
    record.chmod(0o600)
    return {'reused': False, 'pid': process.pid}


def publish_relay_state(state):
    controller = json.loads((STATE / 'control-process.json').read_text())
    public = pathlib.Path('/etc/claude-portable')
    public.mkdir(mode=0o755, exist_ok=True)
    target = public / 'relay.json'
    temporary = public / 'relay.new'
    temporary.write_text(json.dumps(dict(state, controller=controller)))
    temporary.chmod(0o644)
    temporary.replace(target)


def stop_session_namespace():
    state_file = STATE / 'network.json'
    if not state_file.is_file():
        return False
    state = json.loads(state_file.read_text())
    namespace = pathlib.Path('/run/netns', state['namespace'])
    if not namespace.exists():
        return False
    network.verify(state)
    owned_network = namespace.stat().st_ino
    host_pid_namespace = pathlib.Path('/proc/self/ns/pid').stat().st_ino
    victims = {}
    for proc in pathlib.Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if (proc.stat().st_uid == 1000 and proc.joinpath('ns/net').stat().st_ino == owned_network
                    and proc.joinpath('ns/pid').stat().st_ino != host_pid_namespace):
                victims[int(proc.name)] = proc.joinpath('stat').read_text().rsplit(')', 1)[1].split()[19]
        except (OSError, ValueError, IndexError):
            continue
    def signal_owned(signum):
        for pid, expected in victims.items():
            proc = pathlib.Path('/proc', str(pid))
            try:
                current = proc.joinpath('stat').read_text().rsplit(')', 1)[1].split()[19]
                if current == expected and proc.joinpath('ns/net').stat().st_ino == owned_network:
                    os.kill(pid, signum)
            except (OSError, ValueError, IndexError):
                pass
    signal_owned(signal.SIGTERM)
    if victims:
        time.sleep(.5)
        signal_owned(signal.SIGKILL)
    return bool(victims)


def stop_owned(kind):
    namespace_stopped = stop_session_namespace() if kind == 'session' else False
    record = STATE / (kind + '-process.json')
    if not record.exists():
        return namespace_stopped
    try:
        old = json.loads(record.read_text())
        pid = int(old['pid'])
        proc = pathlib.Path('/proc', str(pid))
        ticks = proc.joinpath('stat').read_text().rsplit(')', 1)[1].split()[19]
        if ticks == old['ticks']:
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            for _ in range(30):
                if not proc.exists():
                    break
                time.sleep(0.1)
            if proc.exists():
                try:
                    os.killpg(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
    except (OSError, ValueError, KeyError, IndexError):
        pass
    record.unlink(missing_ok=True)
    return True


def wait_application_ready(state):
    deadline = time.monotonic() + 120
    while True:
        command, environment = user_command(
            ['/usr/bin/python3', '-I', str(BASE / 'session_client.py'), 'status'],
            state['namespace'])
        response = subprocess.run(command, env=environment, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, timeout=8)
        if response.returncode:
            raise RuntimeError('application_status_unavailable')
        session = json.loads(response.stdout)
        if not session.get('application_running') or not session.get('display_running'):
            raise RuntimeError('application_start_failed')
        if session.get('application_ready'):
            return session
        if time.monotonic() >= deadline:
            raise RuntimeError('application_window_not_ready')
        time.sleep(.25)


def main():
    allowed = (['prepare'], ['start'], ['status'], ['stop'], ['wait-ready'], ['proxy-show'], ['proxy-hide'])
    if os.getuid() != 0 or sys.argv[1:] not in allowed:
        raise SystemExit('fixed_administrative_action_required')
    STATE.mkdir(mode=0o755, exist_ok=True)
    with (STATE / 'entry.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        action = sys.argv[1]
        if action == 'stop':
            teardown_workspace()
            stopped = {kind: stop_owned(kind) for kind in ('session', 'relay', 'control')}
            app_state = pathlib.Path('/home/runner/.local/state/claude-portable/app')
            for sock_name in ('manager.sock', 'display.sock', 'control.sock'):
                (app_state / sock_name).unlink(missing_ok=True)
            print(json.dumps({'state': 'stopped', 'stopped': stopped}))
            return
        if action == 'status':
            try:
                state = json.loads((STATE / 'network.json').read_text())
                network.verify(state)
            except (OSError, ValueError, KeyError, subprocess.CalledProcessError, RuntimeError) as error:
                print(json.dumps({'state': 'network_not_ready', 'isolation_ready': False,
                                  'reason': type(error).__name__, 'application_started': False}))
                return
        else:
            state = network.ensure()
            network.verify(state)
        if action in ('proxy-show', 'proxy-hide'):
            launch_owned('control', ['python3', '-I', str(BASE / 'control_session.py')],
                         extra={'FLCLASH_ACCEPT_DISCLAIMER': '1'}, proxy_group=True)
            sub = 'show' if action == 'proxy-show' else 'hide'
            cmd, env = user_command(['python3', '-I', str(BASE / 'control_session.py'), sub])
            for _ in range(40):
                res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=5)
                if res.returncode == 0:
                    print(res.stdout.strip())
                    return
                time.sleep(0.25)
            raise RuntimeError('flclash_window_not_ready')
        if action == 'prepare':
            extra_env = {'FLCLASH_ACCEPT_DISCLAIMER': '1'}
            launch_owned('control', ['python3', '-I', str(BASE / 'control_session.py')], extra=extra_env, proxy_group=True)
            publish_relay_state(state)
            launch_owned('relay', ['python3', '-I', str(BASE / 'proxy_relay.py'),
                                   state['proxy_address'], state['app_address'],
                                   str(state['proxy_port']), str(state['fixed_port']),
                                   str(state.get('core_port', state['proxy_port']))],
                         proxy_group=True)
            print(json.dumps({'state': 'background_preparing', 'application_started': False}))
            return
        configuration = STATE / 'instance.json'
        if not configuration.exists():
            if action == 'status':
                print(json.dumps({'state': 'needs_configuration', 'isolation_ready': True}))
                return
            raise RuntimeError('instance_configuration_required')
        config = json.loads(configuration.read_text())
        expected = str(ipaddress.IPv4Address(config['expected_exit']))
        timezone = config['timezone']
        zoneinfo.ZoneInfo(timezone)
        if config.get('timezone_confirmed') is not True:
            raise RuntimeError('timezone_confirmation_required')
        if action == 'status':
            app_state = pathlib.Path('/home/runner/.local/state/claude-portable/app')
            session = {'application_running': False, 'display_running': False, 'input_running': False}
            if (app_state / 'manager.sock').is_socket():
                command, env = user_command(['/usr/bin/python3', '-I', str(BASE / 'session_client.py'), 'status'],
                                            state['namespace'])
                result = subprocess.run(command, env=env, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        text=True, timeout=5)
                if result.returncode == 0:
                    session = json.loads(result.stdout)
            try:
                proxy_ready = wait_proxy.ready(state)
            except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
                proxy_ready = False
            print(json.dumps({'state': 'configured', 'isolation_ready': True, 'timezone': timezone,
                              'expected_exit': expected, 'session': session,
                              'proxy_ready': proxy_ready}))
            return
        launch_owned('control', ['python3', '-I', str(BASE / 'control_session.py')], proxy_group=True)
        publish_relay_state(state)
        launch_owned('relay', ['python3', '-I', str(BASE / 'proxy_relay.py'),
                               state['proxy_address'], state['app_address'],
                               str(state['proxy_port']), str(state['fixed_port']),
                               str(state.get('core_port', state['proxy_port']))],
                     proxy_group=True)
        # The app session is the sole owner of Xpra, input, keyring, browser, and Claude.
        # It runs inside an unprivileged user/PID/IPC and private mount namespace.
        for _ in range(480):
            if wait_proxy.ready(state):
                break
            time.sleep(0.25)
        else:
            raise RuntimeError('owned_fixed_egress_proxy_not_ready')
        if action == 'wait-ready':
            session = wait_application_ready(state)
            print(json.dumps({'state': 'application_ready', 'session': session}))
            return
        app_sandbox.prepare()
        identity = 'net:[%d]' % os.stat('/run/netns/' + state['namespace']).st_ino
        ws_win = config.get('workspace_path')
        ws_staging = setup_workspace(ws_win, config.get('install_directory'))
        session_env = dict(CP_NETWORK_NAMESPACE=identity,
                           CP_PROXY='http://%s:%d' % (state['proxy_address'], state['proxy_port']),
                           CP_EXPECTED_EXIT=expected, TZ=timezone)
        if config.get('location'):
            session_env['CP_LOCATION'] = json.dumps(config['location'], allow_nan=False)
        if ws_staging:
            session_env['CP_WORKSPACE_DIR'] = ws_staging
        command = app_sandbox.command(dict(HOME='/home/runner', USER='runner', LOGNAME='runner',
                              LANG='en_US.UTF-8', PATH='/usr/local/bin:/usr/bin:/bin', **session_env))
        app_state = pathlib.Path('/home/runner/.local/state/claude-portable/app')
        session_record = STATE / 'session-process.json'
        session_alive = False
        if session_record.exists():
            try:
                old = json.loads(session_record.read_text())
                proc = pathlib.Path('/proc', str(old['pid']))
                session_alive = proc.joinpath('stat').read_text().rsplit(')', 1)[1].split()[19] == old['ticks']
            except (OSError, ValueError, KeyError, IndexError):
                session_alive = False
        if not session_alive:
            for stale_sock in ('manager.sock', 'display.sock', 'control.sock'):
                (app_state / stale_sock).unlink(missing_ok=True)
        result = launch_owned('session', command, state['namespace'], session_env)
        for _ in range(150):
            if (app_state / 'manager.sock').is_socket():
                break
            time.sleep(.1)
        else:
            raise RuntimeError('private_session_manager_not_ready')
        open_command, open_env = user_command(['/usr/bin/python3', '-I', str(BASE / 'session_client.py'), 'open'],
                                               state['namespace'])
        opened = subprocess.run(open_command, env=open_env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, timeout=8)
        if opened.returncode:
            raise RuntimeError('private_session_open_failed')
        print(json.dumps({'state': 'application_start_requested', 'session_reused': result['reused'],
                          'session': json.loads(opened.stdout)}))



if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        code = str(error) if isinstance(error, RuntimeError) else ''
        if not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', code):
            code = 'unclassified_runtime_error'
        print(json.dumps({**safe_session_diagnostics(), 'ready': False,
                          'error_type': type(error).__name__, 'error_code': code}), file=sys.stderr)
        raise SystemExit(1)
