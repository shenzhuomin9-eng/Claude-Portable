#!/usr/bin/python3 -I
"""FlClash control display with X11 frame-clock settling (0% idle CPU) and on-demand show/hide."""
import ctypes as C
import ctypes.util
import fcntl
import json
import os
import pathlib
import re
import select
import subprocess
import sys
import tempfile
import threading
import time


Window = C.c_ulong
Atom = C.c_ulong
Display = C.c_void_p


class XClassHint(C.Structure):
    _fields_ = [('res_name', C.c_void_p), ('res_class', C.c_void_p)]


class ClientData(C.Union):
    _fields_ = [('b', C.c_char * 20), ('s', C.c_short * 10), ('l', C.c_long * 5)]


class XClientMessageEvent(C.Structure):
    _fields_ = [
        ('type', C.c_int),
        ('serial', C.c_ulong),
        ('send_event', C.c_int),
        ('display', Display),
        ('window', Window),
        ('message_type', Atom),
        ('format', C.c_int),
        ('data', ClientData),
    ]


class XEvent(C.Union):
    _fields_ = [('xclient', XClientMessageEvent), ('pad', C.c_long * 24)]


def x11_window_action(action, display_name=None):
    """Show or hide (via WM_DELETE_WINDOW) FlClash's X11 window."""
    try:
        x = C.CDLL(C.util.find_library('X11') or 'libX11.so.6')
        signatures = {
            'XOpenDisplay': ([C.c_char_p], Display),
            'XCloseDisplay': ([Display], C.c_int),
            'XDefaultRootWindow': ([Display], Window),
            'XGetClassHint': ([Display, Window, C.POINTER(XClassHint)], C.c_int),
            'XQueryTree': (
                [Display, Window, C.POINTER(Window), C.POINTER(Window),
                 C.POINTER(C.POINTER(Window)), C.POINTER(C.c_uint)], C.c_int
            ),
            'XFree': ([C.c_void_p], C.c_int),
            'XInternAtom': ([Display, C.c_char_p, C.c_int], Atom),
            'XMapRaised': ([Display, Window], C.c_int),
            'XSendEvent': ([Display, Window, C.c_int, C.c_long, C.POINTER(XEvent)], C.c_int),
            'XSync': ([Display, C.c_int], C.c_int),
        }
        for name, (args, result) in signatures.items():
            fn = getattr(x, name)
            fn.argtypes, fn.restype = args, result
        err_cb = C.CFUNCTYPE(C.c_int, Display, C.c_void_p)(lambda _d, _e: 0)
        x.XSetErrorHandler.argtypes = [type(err_cb)]
        x.XSetErrorHandler.restype = C.c_void_p
        x.XSetErrorHandler(err_cb)
        disp_arg = display_name.encode('ascii') if display_name else None
        display = x.XOpenDisplay(disp_arg)
        if not display:
            return False
        try:
            root = x.XDefaultRootWindow(display)
            pending, seen, target = [root], set(), None
            while pending and len(seen) < 10000:
                win = pending.pop()
                if win in seen:
                    continue
                seen.add(win)
                if win != root:
                    hint = XClassHint()
                    if x.XGetClassHint(display, win, C.byref(hint)):
                        try:
                            vals = [C.string_at(p).lower() for p in (hint.res_name, hint.res_class) if p]
                            if b'com.follow.clash' in vals:
                                target = win
                                break
                        finally:
                            for p in (hint.res_name, hint.res_class):
                                if p:
                                    x.XFree(p)
                r_out, p_out = Window(), Window()
                children = C.POINTER(Window)()
                count = C.c_uint()
                if x.XQueryTree(display, win, C.byref(r_out), C.byref(p_out),
                                C.byref(children), C.byref(count)):
                    try:
                        pending.extend(int(children[i]) for i in range(count.value))
                    finally:
                        if children:
                            x.XFree(children)
            if target is None:
                return False
            ev = XEvent()
            ev.xclient.type = 33
            ev.xclient.send_event = 1
            ev.xclient.display = display
            ev.xclient.window = target
            ev.xclient.format = 32
            if action == 'show':
                x.XMapRaised(display, target)
                ev.xclient.message_type = x.XInternAtom(display, b'_NET_ACTIVE_WINDOW', 0)
                ev.xclient.data.l[0] = 1
                sent = bool(x.XSendEvent(display, root, 0, (1 << 20) | (1 << 19), C.byref(ev)))
            else:
                delete_atom = x.XInternAtom(display, b'WM_DELETE_WINDOW', 0)
                ev.xclient.message_type = x.XInternAtom(display, b'WM_PROTOCOLS', 0)
                ev.xclient.data.l[0] = delete_atom
                sent = bool(x.XSendEvent(display, target, 0, 0, C.byref(ev)))
            x.XSync(display, 0)
            return sent
        finally:
            x.XCloseDisplay(display)
    except Exception:
        return False


def optimize_preferences():
    pref = pathlib.Path.home() / '.local/share/com.follow.clash/shared_preferences.json'
    if not pref.is_file():
        return
    try:
        data = json.loads(pref.read_text())
        config = json.loads(data.get('flutter.config', '{}'))
        settings = config.setdefault('appSettingProps', {})
        widgets = settings.get('dashboardWidgets', [])
        static_widgets = [w for w in widgets if w not in ('networkSpeed', 'networkDetection', 'trafficUsage')]
        if not static_widgets:
            static_widgets = ['outboundMode', 'profiles', 'proxyGroups', 'intranetIp']
        settings.update(silentLaunch=True, autoRun=True, minimizeOnExit=True,
                        openLogs=False, autoCheckUpdate=False, dashboardWidgets=static_widgets)
        data['flutter.config'] = json.dumps(config, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(prefix='.prefs-', dir=pref.parent)
        with os.fdopen(fd, 'w') as stream:
            json.dump(data, stream, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        os.replace(tmp, pref)
    except Exception:
        pass


def settle_window_loop(display_name, auth_file=None):
    """Map FlClash window immediately so Flutter initializes and starts FlClashCore, then hide it to keep 0% CPU."""
    if auth_file:
        os.environ['XAUTHORITY'] = str(auth_file)
    for _ in range(60):
        if x11_window_action('show', display_name):
            break
        time.sleep(0.2)
    for _ in range(300):
        has_core = any(
            p.name.isdigit() and (p / 'comm').is_file() and (p / 'comm').read_text(errors='ignore').strip() == 'FlClashCore'
            for p in pathlib.Path('/proc').iterdir()
        )
        if has_core:
            break
        time.sleep(0.2)
    time.sleep(0.5)
    x11_window_action('hide', display_name)


def main():
    if os.getuid() != 1000:
        raise SystemExit('normal_user_required')
    os.umask(0o077)
    state = pathlib.Path.home() / '.local/state/claude-portable/control'
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.environ.get('CP_CONTROL_PRIVATE_X11') != '1':
        # WSLg may mount /tmp/.X11-unix read-only, and abstract socket numbers
        # are shared by distributions. Give this controller a writable private
        # directory without changing the shared mount or another instance.
        sockets = state / 'x11'
        sockets.mkdir(mode=0o1777, exist_ok=True)
        sockets.chmod(0o1777)
        environment = dict(os.environ, CP_CONTROL_PRIVATE_X11='1')
        command = ['/usr/bin/bwrap', '--unshare-user', '--uid', '1000', '--gid', '1000',
                   '--bind', '/', '/', '--dev', '/dev', '--tmpfs', '/dev/shm',
                   '--tmpfs', '/mnt', '--bind', str(sockets), '/tmp/.X11-unix',
                   '--', '/usr/bin/python3', '-I', __file__, *sys.argv[1:]]
        os.execve(command[0], command, environment)
    if sys.argv[1:] in (['show'], ['hide']):
        action = sys.argv[1]
        info_file = state / 'display.json'
        if not info_file.is_file():
            raise SystemExit('control_display_not_ready')
        info = json.loads(info_file.read_text())
        disp = info.get('display')
        if not isinstance(disp, str) or not re.fullmatch(r':[0-9]{1,5}', disp):
            raise SystemExit('control_display_not_ready')
        if info.get('xauthority') != str(state / 'Xauthority'):
            raise SystemExit('control_display_identity_mismatch')
        os.environ['XAUTHORITY'] = info['xauthority']
        ok = x11_window_action(action, disp)
        print(json.dumps({'action': action, 'display': disp, 'success': ok}))
        raise SystemExit(0 if ok else 1)

    with (state / 'session.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        optimize_preferences()
        auth = state / 'Xauthority'
        auth.unlink(missing_ok=True)
        cookie = os.urandom(16).hex()
        # The shared Windows display session may already own :0. Pick a high
        # display number that is free both as a socket file and as an abstract
        # socket; a hard-coded :0 makes the network controller fail to start as
        # soon as the dedicated browser activates the Windows display server.
        candidates = [':%d' % number for number in range(95, 100)]
        for name in candidates:
            subprocess.run(['xauth', '-f', str(auth), 'add', name, 'MIT-MAGIC-COOKIE-1', cookie],
                           check=True, capture_output=True)
        auth.chmod(0o600)
        xserver = None
        display_name = None
        for name in candidates:
            xserver = subprocess.Popen(['Xvfb', name, '-screen', '0', '1280x800x24',
                                       '-nolisten', 'tcp', '-auth', str(auth)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(30):
                if xserver.poll() is not None:
                    break
                if (pathlib.Path('/tmp/.X11-unix') / ('X' + name[1:])).exists():
                    break
                time.sleep(0.1)
            if xserver.poll() is None:
                display_name = name
                break
            xserver = None
        if xserver is None or display_name is None:
            raise RuntimeError('control_display_failed')
        runtime = state / 'run'
        runtime.mkdir(mode=0o700, exist_ok=True)
        runtime.chmod(0o700)
        env = dict(os.environ, DISPLAY=display_name, XAUTHORITY=str(auth),
                   XDG_RUNTIME_DIR=str(runtime), GDK_BACKEND='x11', LP_NUM_THREADS='2')
        for key in ('WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS', 'SESSION_MANAGER'):
            env.pop(key, None)
        (state / 'display.json').write_text(json.dumps({'display': display_name, 'xauthority': str(auth), 'wslg': False}))

        threading.Thread(target=settle_window_loop,
                         args=(display_name, env.get('XAUTHORITY')), daemon=True).start()

        flclash_cmd = ['dbus-run-session', '--', '/opt/FlClash/FlClash']
        client = subprocess.Popen(flclash_cmd, env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            client.wait()
        finally:
            if xserver is not None:
                xserver.terminate()
                xserver.wait()


if __name__ == '__main__':
    main()
