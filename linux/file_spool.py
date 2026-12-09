"""One-way, chunked imports. Never accepts a source or destination path."""
import base64
import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import time

CHUNK = 192 * 1024
RESERVE = 64 * 1024 * 1024
RETENTION = 24 * 60 * 60
TOKEN = re.compile(r"[0-9a-f]{32}\Z")


def safe_name(name):
    if (not isinstance(name, str) or not name or name in (".", "..")
            or any(c in name for c in '/\\\0\r\n')
            or any(ord(c) < 32 for c in name)):
        raise ValueError('invalid_file_name')
    if len(name.encode('utf-8')) > 255:
        suffix = Path(name).suffix
        if len(suffix.encode('utf-8')) > 32:
            suffix = ''
        tail = '~' + hashlib.sha256(name.encode('utf-8')).hexdigest()[:12] + suffix
        name = name.encode('utf-8')[:255-len(tail.encode('utf-8'))].decode('utf-8', errors='ignore') + tail
    return name


class FileSpool:
    def __init__(self, state):
        self.root = Path.home() / 'Transfers/inbox'
        self.root.mkdir(mode=0o700, exist_ok=True)
        st = self.root.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError('unsafe_import_directory')
        self.files = {}
        self.cleanup()

    def cleanup(self):
        cutoff = time.time() - RETENTION
        for directory in self.root.iterdir():
            if not TOKEN.fullmatch(directory.name):
                continue
            ds = directory.lstat()
            if (not stat.S_ISDIR(ds.st_mode) or ds.st_uid != os.getuid()
                    or ds.st_mode & 0o077 or ds.st_mtime >= cutoff):
                continue
            children = list(directory.iterdir())
            if any(not stat.S_ISREG(p.lstat().st_mode) or p.lstat().st_uid != os.getuid()
                   for p in children):
                continue
            record = self.files.pop(directory.name, None)
            if record and record.get('fd') is not None:
                os.close(record['fd'])
            for child in children:
                child.unlink()
            directory.rmdir()

    def get(self, token):
        if not isinstance(token, str) or not TOKEN.fullmatch(token) or token not in self.files:
            raise ValueError('unknown_import_token')
        return self.files[token]

    def begin(self, name, size):
        self.cleanup()
        name = safe_name(name)
        if type(size) is not int or not 0 <= size <= 2**53 - 1:
            raise ValueError('invalid_file_size')
        if size > max(0, shutil.disk_usage(self.root).free - RESERVE):
            raise ValueError('import_disk_space_insufficient')
        token = secrets.token_hex(16)
        directory = self.root / token
        directory.mkdir(mode=0o700)
        path = directory / name
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except Exception:
            directory.rmdir()
            raise
        self.files[token] = dict(path=path, fd=fd, size=size, offset=0,
                                 hash=hashlib.sha256(), ready=False)
        return {'token': token, 'chunk_bytes': CHUNK}

    def chunk(self, token, offset, encoded, digest):
        record = self.get(token)
        if record['ready'] or type(offset) is not int or offset != record['offset']:
            raise ValueError('import_offset_mismatch')
        if not isinstance(encoded, str) or len(encoded) > 4 * ((CHUNK + 2) // 3):
            raise ValueError('import_chunk_too_large')
        try:
            data = base64.b64decode(encoded, validate=True)
        except Exception:
            raise ValueError('invalid_import_base64') from None
        if (not data or len(data) > CHUNK or record['offset'] + len(data) > record['size']
                or not isinstance(digest, str) or hashlib.sha256(data).hexdigest() != digest):
            raise ValueError('import_chunk_integrity_failed')
        if shutil.disk_usage(self.root).free < len(data) + RESERVE:
            raise ValueError('import_disk_space_insufficient')
        view = memoryview(data)
        while view:
            written = os.write(record['fd'], view)
            if written <= 0:
                raise OSError('import_write_failed')
            view = view[written:]
        record['hash'].update(data)
        record['offset'] += len(data)
        os.utime(record['path'].parent, None)
        return {'offset': record['offset']}

    def end(self, token):
        record = self.get(token)
        if record['offset'] != record['size']:
            raise ValueError('import_incomplete')
        if not record['ready']:
            os.fsync(record['fd'])
            os.close(record['fd'])
            record['fd'] = None
            record['ready'] = True
        return {'token': token, 'bytes': record['offset'], 'sha256': record['hash'].hexdigest()}

    def uri(self, token):
        record = self.get(token)
        if not record['ready']:
            raise ValueError('import_incomplete')
        st = record['path'].lstat()
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                or st.st_size != record['size'] or st.st_mode & 0o077):
            raise ValueError('import_file_changed')
        return record['path'].as_uri()

    def cancel(self, token):
        record = self.get(token)
        if record['fd'] is not None:
            os.close(record['fd'])
        record['path'].unlink()
        record['path'].parent.rmdir()
        del self.files[token]
        return {}

    def close(self):
        for token, record in list(self.files.items()):
            if not record['ready']:
                try:
                    self.cancel(token)
                except OSError:
                    pass


FILE_ERRORS = {'invalid_file_name', 'unsafe_import_directory', 'unknown_import_token',
               'invalid_file_size', 'import_disk_space_insufficient', 'import_offset_mismatch',
               'import_chunk_too_large', 'invalid_import_base64', 'import_chunk_integrity_failed',
               'import_incomplete', 'import_file_changed'}
