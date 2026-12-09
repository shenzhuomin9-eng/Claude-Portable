#!/usr/bin/python3 -I
"""Build the fixed Bubblewrap command for the application-only session."""
import os
import pathlib
import stat

HOME = pathlib.PurePosixPath('/home/runner')
WRITABLE = (
    '.config/dconf',
    '.config/fcitx5',
    '.config/claude-portable',
    '.config/Claude',
    '.cache/claude-portable',
    '.cache/mozilla',
    '.mozilla/claude-login',
    '.claude',
    '.local/share/keyrings',
    '.local/share/claude',
    '.local/share/Claude',
    '.local/share/applications',
    '.local/state/claude-portable/app',
    'Transfers/inbox',
    'Transfers/outbox',
)
SAFE_ENV = (
    'HOME', 'USER', 'LOGNAME', 'LANG', 'TZ', 'CP_NETWORK_NAMESPACE',
    'CP_PROXY', 'CP_EXPECTED_EXIT', 'CP_HOST_PIDNS',
    'CP_WORKSPACE_DIR', 'CP_LOCATION',
)


def prepare():
    """Create only the user-owned data roots that the app may write."""
    if os.geteuid() != 0:
        raise PermissionError('fixed_root_initialization_required')
    home_dir = pathlib.Path(str(HOME))
    info = home_dir.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 1000:
        raise RuntimeError('unsafe_application_home')
    home_dir.chmod(0o700)
    for relative in WRITABLE:
        current = home_dir
        for part in pathlib.PurePosixPath(relative).parts:
            current /= part
            try:
                current.mkdir(mode=0o700)
                os.chown(current, 1000, 1000)
            except FileExistsError:
                pass
            info = current.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != 1000:
                raise RuntimeError('unsafe_application_data_directory')
            if info.st_mode & 0o777 != 0o700:
                current.chmod(0o700)


def command(environment, probe=False, writable_mounts=None):
    """Return a minimal-env command inside private user/PID/IPC and mount namespaces."""
    env = dict(environment)
    if env.get('HOME') != str(HOME) or env.get('USER') != 'runner':
        raise RuntimeError('unexpected_sandbox_identity')
    if writable_mounts is None:
        writable_mounts = not probe
    ns_path = pathlib.Path('/proc/self/ns/pid')
    pidns = ns_path.stat().st_ino if ns_path.exists() else 0
    env['CP_HOST_PIDNS'] = str(pidns)

    args = [
        'bwrap', '--unshare-user', '--uid', '1000', '--gid', '1000',
        '--unshare-pid', '--unshare-ipc', '--ro-bind', '/', '/',
        '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp',
        '--tmpfs', '/run',
    ]
    args += ['--tmpfs', '/mnt', '--tmpfs', str(HOME)]
    ws_staging = env.get('CP_WORKSPACE_DIR')
    if ws_staging and pathlib.Path(ws_staging).is_dir():
        ws_dest = str(HOME / 'workspace')
        args += ['--dir', ws_dest, '--bind', ws_staging, ws_dest]
    if writable_mounts:
        parents = set()
        for relative in WRITABLE:
            path = pathlib.PurePosixPath(relative)
            while str(path) != '.':
                parents.add(str(HOME / path))
                path = path.parent
        for target in sorted(parents, key=lambda value: (value.count('/'), value)):
            args += ['--dir', target]
        for relative in WRITABLE:
            directory = str(HOME / relative)
            # Bubblewrap resolves bind sources from the host namespace. A staging
            # path created inside its private /run is not a valid later source.
            # Bind each pre-created user data directory directly over its exact
            # path in the tmpfs home, keeping every other home entry hidden.
            args += ['--bind', directory, directory]
    args += ['--ro-bind', '/dev/null', '/init', '--clearenv']
    for key in SAFE_ENV:
        value = env.get(key)
        if value is not None:
            args += ['--setenv', key, value]
    args += ['--setenv', 'PATH', '/usr/local/bin:/usr/bin:/bin']
    target = 'sandbox_probe.py' if probe else 'session.py'
    args += ['--', '/usr/bin/python3', '-I', str(pathlib.PurePosixPath('/opt/claude-portable') / target)]
    return args
