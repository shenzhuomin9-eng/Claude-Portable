#!/usr/bin/python3 -I
"""Unprivileged, fixed outbox export. No arbitrary paths or symlink following."""
import heapq
import json
import os
import pathlib
import stat
import sys

ROOT = pathlib.Path.home() / 'Transfers/outbox'


def identity(info):
    return [str(info.st_dev), str(info.st_ino), str(info.st_size), str(info.st_mtime_ns)]


def main():
    if os.getuid() == 0 or sys.argv[1:] not in (['list'], ['receive']):
        raise ValueError('invalid_export_request')
    request = json.loads(sys.stdin.buffer.readline(8192))
    directory = os.open(ROOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('unsafe_outbox')
        if sys.argv[1] == 'list':
            after = request.get('after', '')
            if not isinstance(after, str) or len(after.encode()) > 255:
                raise ValueError('invalid_cursor')
            def entries():
                with os.scandir(directory) as iterator:
                    for item in iterator:
                        if item.name <= after or not item.is_file(follow_symlinks=False):
                            continue
                        yield item.name
            names = heapq.nsmallest(101, entries())
            files = []
            for name in names[:100]:
                info = os.stat(name, dir_fd=directory, follow_symlinks=False)
                if stat.S_ISREG(info.st_mode):
                    files.append(dict(name=name, identity=identity(info)))
            print(json.dumps(dict(files=files, next=names[99] if len(names) > 100 else None)))
            return
        name = request['name']
        if not isinstance(name, str) or name in ('', '.', '..') or any(c in name for c in '/\\\0'):
            raise ValueError('invalid_export_name')
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, 'rb', buffering=0) as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or identity(before) != request['identity']:
                raise ValueError('export_changed_reselect_file')
            while True:
                chunk = stream.read(256 * 1024)
                if not chunk:
                    break
                sys.stdout.buffer.write(chunk)
            if identity(os.fstat(stream.fileno())) != identity(before):
                raise ValueError('export_changed_during_transfer')
    finally:
        os.close(directory)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # Never print an exception containing a filename or file content.
        raise SystemExit(1)
