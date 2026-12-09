#!/usr/bin/env python3
"""Prepared Claude-only candidate for the private input pilot; not auto-enabled.

Run as the normal user with DISPLAY=:90 and --state-dir <private 0700 dir>.
control.sock is a same-UID, mode-0600 AF_UNIX newline-JSON interface:
  {"action":"hello"} -> session, capabilities, focus
  {"action":"status"} -> focus and activity metadata, never clipboard contents
  {"action":"commit_text","session":...,"seq":1,"text":"..."}
  {"action":"paste_png","session":...,"seq":2,"png_base64":"..."}
  {"action":"key","session":...,"seq":3,"name":"BackSpace","modifiers":[]}
Mutations optionally include target_xid, the whitelisted top-level XID from hello.
Only the two exact Claude WM_CLASS pairs, the fixed official executable, same
UID, and private DISPLAY=:90 are eligible.
Text/image ACKs mean that a matching UTF-8/PNG selection-get served bytes.
application_consumed is always false: rendering/attachment is not verified.
The controller must serialize requests and never retry an uncertain action.
The payload stays owned for 150 ms after the last data request before ACK and
release. No request reads a test-app status file or application contents.
Sequences are exactly-once within one backend session, including failed actions.
No shell, remote sockets, background clipboard reads, or input-body logs exist.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import ctypes as C
import ctypes.util
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import stat
import struct
import threading
import time
from file_spool import FileSpool, FILE_ERRORS


DISPLAY = ":90"
CLAUDE_EXE = "/usr/lib/claude-desktop/claude-desktop"
FIREFOX_EXES = frozenset({
    "/usr/lib/firefox/firefox",
    "/usr/lib/firefox/firefox-bin",
})
FIREFOX_CLASSES = frozenset({
    (b"Navigator", b"firefox"),
    (b"Navigator", b"Firefox"),
    (b"firefox", b"firefox"),
    (b"firefox", b"Firefox"),
})
WM_CLASS_PAIRS = frozenset({
    (b"claude-desktop", b"Claude-desktop"),
    (b"com.anthropic.claude", b"com.anthropic.Claude"),
    (b"gcr-prompter", b"Gcr-prompter"),
}) | FIREFOX_CLASSES
KEYRING_CLASS = (b"gcr-prompter", b"Gcr-prompter")
UTF8_TARGETS = frozenset({"UTF8_STRING", "text/plain", "text/plain;charset=utf-8", "text/plain;charset=UTF-8"})
RELEASE_GRACE = 0.150
MAX_PNG = 16 * 1024 * 1024
MAX_TEXT = 1024 * 1024
MAX_LINE = 4 * ((MAX_PNG + 2) // 3) + 4096
MAX_PIXELS = 32 * 1024 * 1024
MAX_SEQUENCES = 4096
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def private_directory(value):
    path = Path(value)
    if not path.is_absolute() or path.is_symlink():
        raise ValueError("State directory must be an existing absolute private directory")
    resolved = path.resolve(strict=True)
    st = resolved.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError("State directory must belong to this UID and have mode 0700")
    return resolved


def png_dimensions(data):
    """Validate framing before passing PNG bytes to the local image decoder."""
    if not 33 <= len(data) <= MAX_PNG or not data.startswith(PNG_MAGIC):
        raise ValueError("invalid_png")
    offset, first, ended = 8, True, False
    width = height = 0
    while offset + 12 <= len(data):
        length = struct.unpack_from(">I", data, offset)[0]
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + length
        if end > len(data) or length > MAX_PNG:
            raise ValueError("invalid_png_chunk")
        body = data[offset + 8:offset + 8 + length]
        expected = struct.unpack_from(">I", data, offset + 8 + length)[0]
        if binascii.crc32(kind + body) & 0xFFFFFFFF != expected:
            raise ValueError("invalid_png_crc")
        if first:
            if kind != b"IHDR" or length != 13:
                raise ValueError("invalid_png_header")
            width, height = struct.unpack_from(">II", body)
            if not width or not height or width * height > MAX_PIXELS:
                raise ValueError("png_dimensions_too_large")
            first = False
        elif kind == b"IHDR":
            raise ValueError("duplicate_png_header")
        if kind == b"IEND":
            if length or end != len(data):
                raise ValueError("invalid_png_end")
            ended = True
            break
        offset = end
    if not ended:
        raise ValueError("incomplete_png")
    return width, height


class XClassHint(C.Structure):
    _fields_ = [("res_name", C.c_void_p), ("res_class", C.c_void_p)]


class PrivateX11:
    """All calls occur on the GTK main thread and this one private display."""

    def __init__(self):
        self.x = C.CDLL(C.util.find_library("X11") or "libX11.so.6")
        self.xt = C.CDLL(C.util.find_library("Xtst") or "libXtst.so.6")
        ptr, ulong = C.c_void_p, C.c_ulong
        specs = {
            "XOpenDisplay": ([C.c_char_p], ptr),
            "XCloseDisplay": ([ptr], C.c_int),
            "XGetInputFocus": ([ptr, C.POINTER(ulong), C.POINTER(C.c_int)], C.c_int),
            "XGetClassHint": ([ptr, ulong, C.POINTER(XClassHint)], C.c_int),
            "XQueryTree": ([ptr, ulong, C.POINTER(ulong), C.POINTER(ulong), C.POINTER(ptr), C.POINTER(C.c_uint)], C.c_int),
            "XInternAtom": ([ptr, C.c_char_p, C.c_int], ulong),
            "XGetSelectionOwner": ([ptr, ulong], ulong),
            "XGetWindowProperty": ([ptr, ulong, ulong, C.c_long, C.c_long, C.c_int, ulong, C.POINTER(ulong), C.POINTER(C.c_int), C.POINTER(ulong), C.POINTER(ulong), C.POINTER(ptr)], C.c_int),
            "XStringToKeysym": ([C.c_char_p], ulong),
            "XKeysymToKeycode": ([ptr, ulong], C.c_uint),
            "XFree": ([ptr], C.c_int),
            "XSync": ([ptr, C.c_int], C.c_int),
            "XGrabServer": ([ptr], C.c_int),
            "XUngrabServer": ([ptr], C.c_int),
        }
        for name, (args, result) in specs.items():
            fn = getattr(self.x, name)
            fn.argtypes, fn.restype = args, result
        self._error_type = C.CFUNCTYPE(C.c_int, ptr, ptr)
        self._error_handler = self._error_type(lambda _d, _e: 0)
        self.x.XSetErrorHandler.argtypes = [self._error_type]
        self.x.XSetErrorHandler.restype = ptr
        self.x.XSetErrorHandler(self._error_handler)
        self.xt.XTestFakeKeyEvent.argtypes = [ptr, C.c_uint, C.c_int, ulong]
        self.xt.XTestFakeKeyEvent.restype = C.c_int
        self.xt.XTestQueryExtension.argtypes = [ptr] + [C.POINTER(C.c_int)] * 4
        self.xt.XTestQueryExtension.restype = C.c_int
        self.display = self.x.XOpenDisplay(DISPLAY.encode("ascii"))
        if not self.display:
            raise RuntimeError("private_display_unavailable")
        values = [C.c_int() for _ in range(4)]
        if not self.xt.XTestQueryExtension(self.display, *(C.byref(v) for v in values)):
            raise RuntimeError("xtest_unavailable")
        self.clipboard_atom = self.x.XInternAtom(self.display, b"CLIPBOARD", 0)

    def close(self):
        if self.display:
            self.x.XCloseDisplay(self.display)
            self.display = None

    def _class(self, window):
        hint = XClassHint()
        if not self.x.XGetClassHint(self.display, window, C.byref(hint)):
            return None
        try:
            return tuple(C.string_at(p)
                         if p else b"" for p in (hint.res_name, hint.res_class))
        finally:
            for ptr in (hint.res_name, hint.res_class):
                if ptr:
                    self.x.XFree(ptr)

    def _pid(self, window):
        atom = self.x.XInternAtom(self.display, b"_NET_WM_PID", 1)
        actual, count, after = C.c_ulong(), C.c_ulong(), C.c_ulong()
        fmt, data = C.c_int(), C.c_void_p()
        if not atom:
            return None
        result = self.x.XGetWindowProperty(self.display, window, atom, 0, 1, 0, 6,
                                          C.byref(actual), C.byref(fmt), C.byref(count),
                                          C.byref(after), C.byref(data))
        try:
            if result or actual.value != 6 or fmt.value != 32 or count.value != 1 or not data.value:
                return None
            pid = int(C.cast(data, C.POINTER(C.c_ulong))[0])
            proc = Path("/proc", str(pid))
            if pid <= 1 or proc.stat().st_uid != os.getuid():
                return None
            wclass = self._class(window)
            exe = os.readlink(proc / "exe")
            if wclass == KEYRING_CLASS:
                if exe != '/usr/libexec/gcr-prompter':
                    return None
            elif wclass in FIREFOX_CLASSES:
                if exe not in FIREFOX_EXES:
                    return None
            elif exe != CLAUDE_EXE:
                return None
            if os.readlink(proc / 'ns/net') != os.readlink('/proc/self/ns/net'):
                return None
            return pid
        except (OSError, UnicodeError):
            return None
        finally:
            if data.value:
                self.x.XFree(data)

    def focus(self):
        focused, revert = C.c_ulong(), C.c_int()
        self.x.XGetInputFocus(self.display, C.byref(focused), C.byref(revert))
        window = int(focused.value)
        for _ in range(16):
            if window <= 1:
                break
            if self._class(window) in WM_CLASS_PAIRS:
                pid = self._pid(window)
                if pid:
                    return {"allowed": True, "xid": window, "pid": pid,
                            "credential_dialog": self._class(window) == KEYRING_CLASS}
                break
            root, parent, children, count = C.c_ulong(), C.c_ulong(), C.c_void_p(), C.c_uint()
            result = self.x.XQueryTree(self.display, window, C.byref(root), C.byref(parent),
                                       C.byref(children), C.byref(count))
            if children.value:
                self.x.XFree(children)
            if not result or not parent.value or parent.value in (root.value, window):
                break
            window = int(parent.value)
        return {"allowed": False, "xid": None}

    def selection_owner(self):
        return int(self.x.XGetSelectionOwner(self.display, self.clipboard_atom))

    def type_keyring_text(self, text, expected):
        # User-approved input-only path. Secrets never enter an X11 clipboard selection.
        if len(text) > 256 or any(not 32 <= ord(char) <= 126 for char in text):
            raise ValueError('input_validation_failed')
        from Xlib import display
        keyboard = display.Display(DISPLAY)
        try:
            low, high = keyboard.display.info.min_keycode, keyboard.display.info.max_keycode
            mapping = keyboard.get_keyboard_mapping(low, high - low + 1)
            shift = int(self.x.XKeysymToKeycode(self.display, self.x.XStringToKeysym(b'Shift_L')))
            for char in text:
                key = next(((low + index, level) for index, values in enumerate(mapping)
                            for level in (0, 1) if len(values) > level and values[level] == ord(char)), None)
                if key is None:
                    raise ValueError('keymap_unavailable')
                code, shifted = key
                self.x.XGrabServer(self.display)
                try:
                    if self.focus() != expected:
                        raise ValueError('target_xid_mismatch')
                    if shifted:
                        self.xt.XTestFakeKeyEvent(self.display, shift, 1, 0)
                    self.xt.XTestFakeKeyEvent(self.display, code, 1, 0)
                    self.xt.XTestFakeKeyEvent(self.display, code, 0, 0)
                    if shifted:
                        self.xt.XTestFakeKeyEvent(self.display, shift, 0, 0)
                    self.x.XSync(self.display, 0)
                finally:
                    self.x.XUngrabServer(self.display)
                    self.x.XSync(self.display, 0)
        finally:
            keyboard.close()

    def inject(self, name, modifiers, expected):
        """Recheck focus under a brief private-server grab; always release keys."""
        names = {"Enter": "Return", "Backspace": "BackSpace", "Space": "space",
                 "PageUp": "Prior", "PageDown": "Next", "Esc": "Escape"}
        name = names.get(name, name)
        special = {"Return", "BackSpace", "Delete", "Tab", "ISO_Left_Tab", "Escape",
                   "Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next", "space"}
        if name not in special and not (len(name) == 1 and name.isascii() and name.isalnum()):
            raise ValueError("key_not_allowed")
        if len(modifiers) != len(set(modifiers)) or any(m not in ("Control", "Shift") for m in modifiers):
            raise ValueError("modifier_not_allowed")
        keys = [{"Control": "Control_L", "Shift": "Shift_L"}[m] for m in modifiers] + [name]
        codes = [int(self.x.XKeysymToKeycode(self.display, self.x.XStringToKeysym(n.encode("ascii"))))
                 for n in keys]
        if not all(codes):
            raise ValueError("keymap_unavailable")
        pressed = []
        self.x.XGrabServer(self.display)
        try:
            now = self.focus()
            if not now["allowed"] or now["xid"] != expected["xid"] or now["pid"] != expected["pid"]:
                raise ValueError("focus_changed")
            for code in codes:
                if not self.xt.XTestFakeKeyEvent(self.display, code, 1, 0):
                    raise ValueError("key_delivery_failed")
                pressed.append(code)
            for code in reversed(pressed):
                self.xt.XTestFakeKeyEvent(self.display, code, 0, 0)
            pressed.clear()
            self.x.XSync(self.display, 0)
        finally:
            for code in reversed(pressed):
                self.xt.XTestFakeKeyEvent(self.display, code, 0, 0)
            self.x.XUngrabServer(self.display)
            self.x.XSync(self.display, 0)


@dataclass
class Entry:
    fingerprint: str
    event: threading.Event = field(default_factory=threading.Event)
    ack: dict | None = None


@dataclass
class Job:
    request: dict
    entry: Entry
    started: bool = False
    cancelled: bool = False
    expected: dict | None = None
    deadline: float = 0
    delivered: bool = False
    payload_served: bool = False
    last_served_at: float = 0
    payload_target: str | None = None


class Backend:
    def __init__(self, state, Gtk, Gdk, GdkPixbuf, GLib):
        self.state, self.Gtk, self.Gdk, self.GdkPixbuf, self.GLib = state, Gtk, Gdk, GdkPixbuf, GLib
        self.x = PrivateX11()
        self.session = secrets.token_hex(16)
        self.entries = {}
        self.entries_lock = threading.Lock()
        self.sequence_floor = 0
        self.imports = FileSpool(state)
        self.active = None
        self.payload = None
        self.owner_xid = None
        self.stopping = threading.Event()
        self.widget = Gtk.Invisible.new()
        self.widget.realize()
        self.widget.connect("selection-get", self.selection_get)
        self.widget.connect("selection-clear-event", self.selection_clear)
        self.sockpath = state / "control.sock"
        if len(os.fsencode(self.sockpath)) > 100 or self.sockpath.is_symlink():
            raise RuntimeError("control_socket_path_unavailable")
        if self.sockpath.exists():
            info = self.sockpath.lstat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
                raise RuntimeError("control_socket_path_unavailable")
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe.connect(str(self.sockpath))
                raise RuntimeError("control_socket_path_unavailable")
            except ConnectionRefusedError:
                self.sockpath.unlink()
            finally:
                probe.close()
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(self.sockpath))
        os.chmod(self.sockpath, 0o600)
        self.sock_inode = self.sockpath.stat().st_ino
        self.server.listen(4)
        self.server.settimeout(0.5)
        self.slots = threading.BoundedSemaphore(4)

    def status(self):
        return {"ok": True, "session": self.session, "protocol": 1, "display": DISPLAY,
                "target": "verified_claude_desktop", "executable": CLAUDE_EXE,
                "wm_class_pairs": [[name.decode("ascii") for name in pair] for pair in sorted(WM_CLASS_PAIRS)],
                "required_network_namespace": "same_as_input_backend", "focus": self.x.focus(), "busy": self.active is not None,
                "clipboard_owned": self.payload is not None, "clipboard_sync": False,
                "ack_semantics": "selection_bytes_served_only", "application_consumed": False,
                "capabilities": ["copy_out", "commit_text", "paste_png", "key", "file_begin", "file_chunk", "file_end", "file_cancel", "paste_file"],
                "limits": {"png_bytes": MAX_PNG, "text_bytes": MAX_TEXT,
                           "file_count": None, "file_types": "any", "file_retention_hours": 24}}

    def finish(self, job, ok, error=None, **extra):
        if job.entry.event.is_set():
            return
        ack = {"ok": ok, "session": self.session, "seq": job.request.get("seq"),
               "action": job.request.get("action"), "delivered": job.delivered,
               "payload_served": job.payload_served, "application_consumed": False, **extra}
        if error:
            ack["error"] = error
        job.entry.ack = ack
        job.entry.event.set()
        if self.active is job:
            self.active = None
            self.release_selection()
        job.request.clear()

    def release_selection(self):
        self.payload = None
        if self.owner_xid and self.x.selection_owner() == self.owner_xid:
            self.Gtk.selection_owner_set(None, self.Gdk.SELECTION_CLIPBOARD, self.Gdk.CURRENT_TIME)
        self.owner_xid = None
        self.Gtk.selection_clear_targets(self.widget, self.Gdk.SELECTION_CLIPBOARD)

    def selection_clear(self, _widget, _event):
        # A delayed clear event for the previous payload must not erase a newer
        # selection acquired by this same invisible owner window.
        if self.owner_xid and self.x.selection_owner() == self.owner_xid:
            return False
        self.payload = None
        if self.active:
            self.finish(self.active, False, "clipboard_ownership_lost_no_replay")
        return False

    def selection_get(self, _widget, data, info, _time):
        payload = self.payload
        job = self.active
        if not payload or not job or not job.delivered or job.cancelled:
            return
        now = time.monotonic()
        if now >= job.deadline:
            return
        try:
            target = data.get_target().name()
            if ((info != 2 or payload["kind"] != "text" or target not in UTF8_TARGETS)
                    and (info != 3 or payload["kind"] != "png" or target != "image/png")
                    and (info != 4 or payload["kind"] != "file" or target != "text/uri-list")
                    and (info != 5 or payload["kind"] != "file" or target != "x-special/gnome-copied-files")):
                return
            focused = self.x.focus()
            if (not focused["allowed"] or focused["xid"] != job.expected["xid"]
                    or focused["pid"] != job.expected["pid"]):
                self.finish(job, False, "focus_changed")
                return
            if info == 2:
                if not data.set_text(payload["data"], -1):
                    self.finish(job, False, "selection_data_failed_no_replay")
                    return
                expected_length = len(payload["data"].encode("utf-8"))
            else:
                raw = payload["data"]
                if info == 5:
                    raw = b"copy\n" + raw.rstrip(b"\r\n") + b"\n"
                data.set(data.get_target(), 8, raw)
                expected_length = len(raw)
            if data.get_length() != expected_length:
                self.finish(job, False, "selection_length_mismatch_no_replay")
                return
            # Only this metadata is retained; a selection-get is not evidence
            # that Electron rendered the text or accepted an image attachment.
            job.payload_served = True
            job.last_served_at = time.monotonic()
            job.payload_target = target
        except Exception:
            self.finish(job, False, "selection_data_failed_no_replay")

    def dispatch(self, job):
        if job.cancelled or self.stopping.is_set():
            self.finish(job, False, "request_cancelled")
            return False
        job.started = True
        req = job.request
        action = req.get("action")
        if action in ("hello", "status"):
            result = self.status()
            if "seq" in req:
                result["seq"] = req["seq"]
            job.entry.ack = result
            job.entry.event.set()
            return False
        if self.active:
            self.finish(job, False, "busy_no_replay")
            return False
        self.active = job
        try:
            if self.x.focus().get('credential_dialog') and action in ('file_begin', 'file_chunk', 'file_end', 'file_cancel'):
                raise ValueError('input_validation_failed')
            if action in ("file_begin", "file_chunk", "file_end", "file_cancel"):
                if action == "file_begin":
                    result = self.imports.begin(req["name"], req["size"])
                elif action == "file_chunk":
                    result = self.imports.chunk(req["token"], req["offset"], req["base64"], req["sha256"])
                elif action == "file_end":
                    result = self.imports.end(req["token"])
                else:
                    result = self.imports.cancel(req["token"])
                self.finish(job, True, **result)
                return False
            expected = self.x.focus()
            if not expected["allowed"]:
                raise ValueError("focus_not_verified_claude")
            if "target_xid" in req and req["target_xid"] != expected["xid"]:
                raise ValueError("target_xid_mismatch")
            job.expected = expected
            if expected.get('credential_dialog'):
                if action == 'commit_text':
                    self.x.type_keyring_text(req.pop('text'), expected)
                elif action == 'key' and req['name'] in ('BackSpace', 'Delete', 'Tab', 'Return', 'Escape', 'Left', 'Right', 'Home', 'End') and not req.get('modifiers'):
                    self.x.inject(req['name'], [], expected)
                else:
                    raise ValueError('input_validation_failed')
                job.delivered = True
                self.finish(job, True)
                return False
            if action == "copy_out":
                job.deadline = time.monotonic() + 4.0
                if req.get("shortcut", False):
                    self.x.inject("c", ["Control"], expected)
                    job.delivered = True
                self.GLib.timeout_add(120, self.copy_read, job)
                self.GLib.timeout_add(4200, self.copy_timeout, job)
                return False
            if action == "key":
                self.x.inject(req["name"], req.get("modifiers", []), expected)
                job.delivered = True
                self.finish(job, True)
                return False
            if action == "commit_text":
                text = req.pop("text")
                if "\0" in text or len(text.encode("utf-8")) > MAX_TEXT:
                    raise ValueError("invalid_or_oversize_text")
                data, kind = text, "text"
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            elif action == "paste_png":
                encoded = req.pop("png_base64")
                try:
                    data = base64.b64decode(encoded, validate=True)
                except (ValueError, binascii.Error):
                    raise ValueError("invalid_png_base64") from None
                png_dimensions(data)
                loader = self.GdkPixbuf.PixbufLoader.new_with_type("png")
                loader.write(data)
                loader.close()
                if not loader.get_pixbuf():
                    raise ValueError("png_decode_failed")
                kind, digest = "png", hashlib.sha256(data).hexdigest()
            elif action == "paste_file":
                data = (self.imports.uri(req["token"]) + "\r\n").encode("ascii")
                kind, digest = "file", hashlib.sha256(data).hexdigest()
            else:
                raise ValueError("unsupported_action_or_field")
            self.payload = {"session": self.session, "seq": req["seq"], "kind": kind,
                            "sha256": digest, "data": data}
            names = (sorted(UTF8_TARGETS) if kind == "text" else ["image/png"] if kind == "png"
                     else ["text/uri-list", "x-special/gnome-copied-files"])
            targets = [self.Gtk.TargetEntry.new(name, 0, 2 if kind == "text" else 3 if kind == "png"
                       else 4 if name == "text/uri-list" else 5) for name in names]
            self.Gtk.selection_clear_targets(self.widget, self.Gdk.SELECTION_CLIPBOARD)
            self.Gtk.selection_add_targets(self.widget, self.Gdk.SELECTION_CLIPBOARD, targets)
            if not self.Gtk.selection_owner_set(self.widget, self.Gdk.SELECTION_CLIPBOARD, self.Gdk.CURRENT_TIME):
                raise ValueError("clipboard_owner_failed")
            self.x.x.XSync(self.x.display, 0)
            self.owner_xid = self.x.selection_owner()
            if not self.owner_xid:
                raise ValueError("clipboard_owner_unavailable")
            job.deadline = time.monotonic() + 4.0
            self.GLib.timeout_add(30, self.deliver_paste, job)
        except (ValueError, TypeError, UnicodeError, self.GLib.Error) as exc:
            error = str(exc) if isinstance(exc, ValueError) else "input_validation_failed"
            self.finish(job, False, error if error in ERROR_CODES else "input_validation_failed")
        except Exception:
            self.finish(job, False, "input_backend_failed")
        return False

    def copy_timeout(self, job):
        if not job.entry.event.is_set():
            self.finish(job, False, "copy_timeout")
        return False

    def copy_valid(self, job):
        if job.entry.event.is_set():
            return False
        focus = self.x.focus()
        if (job.cancelled or time.monotonic() >= job.deadline or
                not focus.get("allowed") or focus.get("xid") != job.expected["xid"] or
                focus.get("pid") != job.expected["pid"]):
            self.finish(job, False, "copy_focus_changed_or_expired")
            return False
        return True

    def copy_read(self, job):
        if not self.copy_valid(job):
            return False
        owner = self.x.selection_owner()
        if not owner or owner == self.owner_xid:
            self.finish(job, False, "copy_no_application_selection")
            return False
        clipboard = self.Gtk.Clipboard.get(self.Gdk.SELECTION_CLIPBOARD)
        def received(clip, selection, _data):
            if not self.copy_valid(job):
                return
            if self.x.selection_owner() != owner:
                self.finish(job, False, "copy_selection_changed")
                return
            raw = selection.get_data() if selection.get_length() > 0 else None
            if raw:
                if len(raw) > MAX_TEXT:
                    self.finish(job, False, "copy_text_too_large")
                    return
                try:
                    text = bytes(raw).decode("utf-8", errors="strict")
                    if "\0" in text:
                        raise ValueError()
                except (UnicodeError, ValueError):
                    self.finish(job, False, "copy_invalid_text")
                    return
                self.finish(job, True, copy_mime="text/plain", copy_text=text)
            else:
                clip.request_contents(self.Gdk.Atom.intern("image/png", False), received_png, None)
        def received_png(_clip, selection, _data):
            if not self.copy_valid(job):
                return
            if self.x.selection_owner() != owner:
                self.finish(job, False, "copy_selection_changed")
                return
            raw = selection.get_data() if 0 < selection.get_length() <= MAX_PNG else None
            try:
                if not raw:
                    raise ValueError()
                raw = bytes(raw)
                png_dimensions(raw)
            except (ValueError, TypeError):
                self.finish(job, False, "copy_no_text_or_png")
                return
            self.finish(job, True, copy_mime="image/png", copy_base64=base64.b64encode(raw).decode("ascii"))
        clipboard.request_contents(self.Gdk.Atom.intern("UTF8_STRING", False), received, None)
        return False

    def deliver_paste(self, job):
        if self.active is not job or job.entry.event.is_set():
            return False
        if job.cancelled or time.monotonic() >= job.deadline:
            self.finish(job, False, "selection_send_deadline_no_replay")
            return False
        try:
            self.x.inject("v", ["Control"], job.expected)
            job.delivered = True
            self.GLib.timeout_add(15, self.check_payload_served, job)
        except Exception as exc:
            error = str(exc) if isinstance(exc, ValueError) else "paste_delivery_failed"
            self.finish(job, False, error if error in ERROR_CODES else "paste_delivery_failed")
        return False

    def check_payload_served(self, job):
        if self.active is not job or job.entry.event.is_set():
            return False
        if job.cancelled:
            self.finish(job, False, "selection_wait_cancelled_no_replay")
            return False
        now = time.monotonic()
        if job.payload_served and now - job.last_served_at >= RELEASE_GRACE:
            self.finish(job, True, payload_target=job.payload_target)
            return False
        # The four-second limit applies to serving new data. After a request
        # immediately before that limit, retain ownership for its 150 ms grace.
        if not job.payload_served and now >= job.deadline:
            self.finish(job, False, "selection_data_timeout_no_replay")
            return False
        return True

    def request(self, req):
        if not isinstance(req, dict):
            return {"ok": False, "error": "request_must_be_object"}
        action = req.get("action")
        allowed = {"hello": {"action", "seq"}, "status": {"action", "seq"},
                   "commit_text": {"action", "session", "seq", "target_xid", "text"},
                   "paste_png": {"action", "session", "seq", "target_xid", "png_base64"},
                   "paste_file": {"action", "session", "seq", "target_xid", "token"},
                   "file_begin": {"action", "session", "seq", "name", "size"},
                   "file_chunk": {"action", "session", "seq", "token", "offset", "base64", "sha256"},
                   "file_end": {"action", "session", "seq", "token"},
                   "file_cancel": {"action", "session", "seq", "token"},
                   "copy_out": {"action", "session", "seq", "target_xid", "shortcut"},
                   "key": {"action", "session", "seq", "target_xid", "name", "modifiers"}}
        if not isinstance(action, str) or action not in allowed or set(req) - allowed[action]:
            return {"ok": False, "error": "unsupported_action_or_field"}
        read_only = action in ("hello", "status")
        if action == "copy_out" and type(req.get("shortcut", False)) is not bool:
            return {"ok": False, "error": "invalid_copy_shortcut"}
        seq = req.get("seq")
        if not read_only and req.get("session") != self.session:
            return {"ok": False, "seq": seq, "error": "session_mismatch_no_replay"}
        if (not read_only or seq is not None) and (type(seq) is not int or not 1 <= seq <= 2**53 - 1):
            return {"ok": False, "error": "positive_integer_seq_required"}
        if "target_xid" in req and (type(req["target_xid"]) is not int or not 1 <= req["target_xid"] < 2**32):
            return {"ok": False, "seq": seq, "error": "invalid_target_xid"}
        if action == "commit_text" and not isinstance(req.get("text"), str):
            return {"ok": False, "seq": seq, "error": "text_must_be_string"}
        if action == "paste_png" and not isinstance(req.get("png_base64"), str):
            return {"ok": False, "seq": seq, "error": "png_base64_must_be_string"}
        if action == "file_begin" and (not isinstance(req.get("name"), str) or type(req.get("size")) is not int):
            return {"ok": False, "seq": seq, "error": "invalid_file_fields"}
        if action in ("paste_file", "file_chunk", "file_end", "file_cancel") and not isinstance(req.get("token"), str):
            return {"ok": False, "seq": seq, "error": "invalid_file_fields"}
        if action == "file_chunk" and (type(req.get("offset")) is not int or not isinstance(req.get("base64"), str)
                                       or not isinstance(req.get("sha256"), str)):
            return {"ok": False, "seq": seq, "error": "invalid_file_fields"}
        if action == "key" and (not isinstance(req.get("name"), str) or not isinstance(req.get("modifiers", []), list)
                                or any(not isinstance(m, str) for m in req.get("modifiers", []))):
            return {"ok": False, "seq": seq, "error": "invalid_key_fields"}
        fingerprint = hashlib.sha256(json.dumps(req, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
        duplicate = False
        with self.entries_lock:
            if not read_only and seq in self.entries:
                if action == "copy_out":
                    return {"ok": False, "seq": seq, "error": "copy_not_replayed"}
                entry = self.entries[seq]
                if entry.fingerprint != fingerprint:
                    return {"ok": False, "seq": seq, "error": "sequence_conflict_no_replay"}
                duplicate = True
            else:
                if not read_only and seq <= self.sequence_floor:
                    return {"ok": False, "seq": seq, "error": "expired_sequence_no_replay"}
                if not read_only and len(self.entries) >= MAX_SEQUENCES:
                    finished = [s for s, e in self.entries.items() if e.event.is_set()]
                    if not finished:
                        return {"ok": False, "seq": seq, "error": "busy_no_replay"}
                    old = min(finished)
                    self.sequence_floor = max(self.sequence_floor, old)
                    del self.entries[old]
                entry = Entry(fingerprint)
                if not read_only:
                    self.entries[seq] = entry
                job = Job(req, entry)
                self.GLib.idle_add(self.dispatch, job)
        if not entry.event.wait(8.0):
            if not duplicate:
                job.cancelled = True
            return {"ok": False, "session": self.session, "seq": seq, "error": "backend_wait_timeout_no_replay"}
        result = dict(entry.ack)
        if action == "copy_out":
            # Export bytes live only for this response, never in replay storage.
            with self.entries_lock:
                entry.ack = {"ok": False, "seq": seq, "error": "copy_not_replayed"}
        if duplicate:
            result["duplicate"] = True
        return result

    def serve_client(self, conn):
        try:
            _pid, uid, _gid = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != os.getuid():
                return
            conn.settimeout(120.0)
            with conn.makefile("rb") as stream:
                while not self.stopping.is_set():
                    raw = stream.readline(MAX_LINE + 1)
                    if not raw:
                        break
                    if len(raw) > MAX_LINE or not raw.endswith(b"\n"):
                        ack = {"ok": False, "error": "request_too_large_or_unterminated"}
                    else:
                        try:
                            req = json.loads(raw.decode("utf-8"))
                            raw = b""
                            ack = self.request(req)
                            req = None
                        except (UnicodeError, ValueError):
                            ack = {"ok": False, "error": "invalid_json"}
                    conn.sendall((json.dumps(ack, separators=(",", ":")) + "\n").encode("utf-8"))
                    ack.pop("copy_text", None)
                    ack.pop("copy_base64", None)
                    if ack.get("error") == "request_too_large_or_unterminated":
                        break
        except (OSError, ValueError, struct.error):
            pass
        finally:
            conn.close()
            self.slots.release()

    def accept_loop(self):
        while not self.stopping.is_set():
            try:
                conn, _ = self.server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if not self.slots.acquire(blocking=False):
                conn.close()
                continue
            threading.Thread(target=self.serve_client, args=(conn,), daemon=True).start()

    def stop(self):
        if self.stopping.is_set():
            return False
        self.stopping.set()
        if self.active:
            self.finish(self.active, False, "backend_stopping_no_replay")
        self.release_selection()
        self.imports.close()
        self.server.close()
        try:
            if self.sockpath.lstat().st_ino == self.sock_inode:
                self.sockpath.unlink()
        except OSError:
            pass
        self.Gtk.main_quit()
        return False


ERROR_CODES = {"invalid_png", "invalid_png_chunk", "invalid_png_crc", "invalid_png_header",
               "png_dimensions_too_large", "duplicate_png_header", "invalid_png_end", "incomplete_png",
               "invalid_png_base64", "invalid_or_oversize_text", "png_decode_failed", "focus_changed",
               "focus_not_verified_claude", "target_xid_mismatch", "key_not_allowed", "modifier_not_allowed",
               "keymap_unavailable", "key_delivery_failed", "clipboard_owner_failed", "clipboard_owner_unavailable"}
ERROR_CODES.update(FILE_ERRORS)


def main():
    if os.geteuid() == 0 or os.environ.get("DISPLAY") != DISPLAY:
        raise SystemExit("Normal UID and exact DISPLAY=:90 are required.")
    if os.environ.get("GDK_BACKEND", "x11") != "x11":
        raise SystemExit("Only GDK_BACKEND=x11 is allowed.")
    os.environ["GDK_BACKEND"] = "x11"
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True)
    args = parser.parse_args()
    state = private_directory(args.state_dir)
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gtk, Gdk, GdkPixbuf, GLib
    initialized, _ = Gtk.init_check([])
    if not initialized or "X11" not in type(Gdk.Display.get_default()).__name__:
        raise SystemExit("Private GTK X11 display unavailable.")
    backend = Backend(state, Gtk, Gdk, GdkPixbuf, GLib)
    signal.signal(signal.SIGTERM, lambda *_: GLib.idle_add(backend.stop))
    signal.signal(signal.SIGINT, lambda *_: GLib.idle_add(backend.stop))
    threading.Thread(target=backend.accept_loop, daemon=True).start()
    print(json.dumps({"ready": True, "display": DISPLAY, "clipboard_sync": False, "socket": str(backend.sockpath)}), flush=True)
    try:
        Gtk.main()
    finally:
        backend.stop()
        backend.x.close()


if __name__ == "__main__":
    main()
