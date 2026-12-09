#!/usr/bin/python3 -I
"""Fixed unprivileged lifecycle request; never a browser-exposed command channel."""
import os
import pathlib
import socket
import stat
import struct
import sys

if os.getuid() != 1000 or sys.argv[1:] not in (['open'], ['status']):
    raise SystemExit('invalid_lifecycle_request')
path = pathlib.Path.home() / '.local/state/claude-portable/app/manager.sock'
info = path.lstat()
if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
    raise SystemExit('unsafe_lifecycle_socket')
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
    connection.settimeout(5)
    connection.connect(str(path))
    _, uid, _ = struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid():
        raise SystemExit('unexpected_lifecycle_peer')
    connection.sendall(sys.argv[1].encode('ascii') + b'\n')
    print(connection.recv(4096).decode('utf-8'))
