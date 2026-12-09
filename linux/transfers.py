"""User-selected file transfer store. Never accepts an arbitrary source path."""
import base64
import hashlib
import os
import pathlib
import re
import shutil
import time
import uuid


class Transfers:
    def __init__(self, root, reserve=128 * 1024 * 1024):
        self.root = pathlib.Path(root).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.reserve = reserve
        self.active = {}

    @staticmethod
    def filename(value):
        if not isinstance(value, str) or value in ('', '.', '..') or len(value.encode('utf-8')) > 240:
            raise ValueError('invalid_filename')
        if any(c in value for c in '/\\:\x00') or any(ord(c) < 32 for c in value):
            raise ValueError('invalid_filename')
        return value

    def begin(self, filename, size):
        filename = self.filename(filename)
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise ValueError('invalid_size')
        if shutil.disk_usage(self.root).free < size + self.reserve:
            raise ValueError('insufficient_space')
        token = uuid.uuid4().hex
        fd = os.open(self.root / ('.' + token + '.part'), os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                     0o600)
        self.active[token] = dict(fd=fd, name=filename, size=size, received=0,
                                  digest=hashlib.sha256(), time=time.monotonic())
        return token

    def chunk(self, token, offset, encoded):
        state = self.active[token]
        if not isinstance(encoded, str) or len(encoded) > 1400000:
            raise ValueError('invalid_chunk')
        data = base64.b64decode(encoded, validate=True)
        if offset != state['received'] or len(data) > 1024 * 1024 or offset + len(data) > state['size']:
            raise ValueError('invalid_offset_or_size')
        if shutil.disk_usage(self.root).free < len(data) + self.reserve:
            raise ValueError('insufficient_space')
        view = memoryview(data)
        while view:
            count = os.write(state['fd'], view)
            view = view[count:]
        state['digest'].update(data)
        state['received'] += len(data)
        state['time'] = time.monotonic()
        return state['received']

    def finish(self, token, sha256):
        state = self.active[token]
        if state['received'] != state['size'] or state['digest'].hexdigest() != sha256:
            raise ValueError('incomplete_or_corrupt')
        os.fsync(state['fd'])
        part = self.root / ('.' + token + '.part')
        # Link is atomic and refuses collisions, including symlinks. Never overwrite.
        name = state['name']
        for i in range(10000):
            dest = self.root / (name if i == 0 else token[:12] + '-' + str(i) + '-' + name)
            try:
                os.link(part, dest, follow_symlinks=False)
                break
            except FileExistsError:
                continue
        else:
            raise ValueError('name_collision')
        os.close(state['fd'])
        del self.active[token]
        part.unlink()
        return dest.name

    def cancel(self, token):
        state = self.active.pop(token)
        os.close(state['fd'])
        (self.root / ('.' + token + '.part')).unlink(missing_ok=True)

    def cleanup(self, max_age=86400):
        # Active uploads are never removed underneath a live transfer.
        protected = {'.' + token + '.part' for token in self.active}
        now = time.time()
        for path in self.root.iterdir():
            if path.name in protected or path.is_symlink() or not path.is_file():
                continue
            if now - path.stat().st_mtime >= max_age:
                path.unlink()


def open_export(root, identifier):
    """Identifier must be an immediate filename from the explicitly authorized outbox."""
    name = Transfers.filename(identifier)
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        import stat
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise ValueError('not_regular_file')
        return fd
    finally:
        os.close(directory)
