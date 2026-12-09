#!/usr/bin/python3 -I
"""Unprivileged stdin/stdout bridge to two fixed, same-user private sockets."""
import os
import pathlib
import select
import socket
import stat
import struct
import sys

if os.getuid() == 0 or len(sys.argv) != 2 or sys.argv[1] not in ('display', 'control'):
    raise SystemExit('invalid_stream_request')
base = pathlib.Path.home() / '.local/state/claude-portable/app'
info = base.lstat()
if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
    raise SystemExit('unsafe_session_directory')
target = base / (sys.argv[1] + '.sock')
info = target.lstat()
if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
    raise SystemExit('unsafe_session_socket')
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
    connection.connect(str(target))
    _, uid, _ = struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid():
        raise SystemExit('unexpected_peer')
    while True:
        ready, _, _ = select.select([0, connection], [], [])
        if 0 in ready:
            data = os.read(0, 65536)
            if not data:
                break
            connection.sendall(data)
        if connection in ready:
            data = connection.recv(65536)
            if not data:
                break
            view = memoryview(data)
            while view:
                view = view[os.write(1, view):]
