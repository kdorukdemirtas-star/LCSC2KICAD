"""Recoverable file replacement for one selected project or library directory."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import uuid


def identity(path):
    info = path.stat()
    return info.st_dev, info.st_ino


def digest(content):
    return hashlib.sha256(content).hexdigest() if content is not None else None


@contextmanager
def parent_fd(root, relative, create=False):
    path = Path(relative)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise ValueError("Expected a relative output path")
    fd = os.dup(root)
    try:
        for part in path.parts[:-1]:
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, path.name
    finally:
        os.close(fd)


def read_file(root, name):
    try:
        with parent_fd(root, name) as (fd, leaf):
            handle = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None
    with os.fdopen(handle, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise RuntimeError(f"Expected a regular, unlinked file: {name}")
        return stream.read()


def replace_file(root, name, expected, content):
    with parent_fd(root, name, create=content is not None) as (fd, leaf):
        if content is None:
            if digest(read_file(fd, leaf)) != expected:
                raise RuntimeError(f"File changed during recovery: {name}")
            os.unlink(leaf, dir_fd=fd)
        else:
            temp = ".easyeda-" + uuid.uuid4().hex
            handle = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd)
            try:
                with os.fdopen(handle, "wb") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                if digest(read_file(fd, leaf)) != expected:
                    raise RuntimeError(f"File changed during import: {name}")
                os.replace(temp, leaf, src_dir_fd=fd, dst_dir_fd=fd)
            finally:
                try:
                    os.unlink(temp, dir_fd=fd)
                except FileNotFoundError:
                    pass
        os.fsync(fd)


class Transaction:
    def __init__(self, directory, fd, state):
        self.directory = directory
        self.fd = fd
        self.state = state
        self.pending = state / "pending.json"

    def recover(self):
        if not self.pending.exists():
            return
        record = json.loads(self.pending.read_text())
        if record["identity"] != list(identity(self.directory)):
            raise RuntimeError("Directory changed since the last import. Recovery paused.")
        backup = self.state / record["backup"]
        changes = []
        for number, (name, old, new) in enumerate(record["files"]):
            current = digest(read_file(self.fd, name))
            if current == old:
                continue
            if current != new:
                raise RuntimeError(f"Recovery paused. {name} was edited. Backup: {backup}")
            original = (backup / str(number)).read_bytes() if old else None
            if digest(original) != old:
                raise RuntimeError("Recovery backup failed its integrity check")
            changes.append((name, new, original))
        for change in reversed(changes):
            replace_file(self.fd, *change)
        self.pending.unlink()
        shutil.rmtree(backup, ignore_errors=True)

    def commit(self, updates):
        # Snapshot all affected files before publishing the first replacement.
        backup = Path(tempfile.mkdtemp(dir=self.state))
        info = os.fstat(self.fd)
        key = (info.st_dev, info.st_ino)
        files = []
        try:
            for name, (expected, replacement) in updates.items():
                current = read_file(self.fd, name)
                if digest(current) != expected:
                    raise RuntimeError(f"File changed during import: {name}")
                if current == replacement:
                    continue
                if current is not None:
                    with (backup / str(len(files))).open("xb") as stream:
                        stream.write(current)
                        stream.flush()
                        os.fsync(stream.fileno())
                files.append((name, expected, digest(replacement)))
            if not files:
                return
            if identity(self.directory) != key:
                raise RuntimeError("Selected folder changed during import")
            record = {"identity": key, "backup": backup.name, "files": files}
            with tempfile.NamedTemporaryFile(mode="w", dir=self.state, delete=False) as journal:
                json.dump(record, journal)
                journal.flush()
                os.fsync(journal.fileno())
            os.replace(journal.name, self.pending)
            try:
                for name, old, _ in files:
                    if identity(self.directory) != key:
                        raise RuntimeError("Selected folder changed during import")
                    replace_file(self.fd, name, old, updates[name][1])
            except BaseException:
                self.recover()
                raise
            self.pending.unlink()
        finally:
            if not self.pending.exists():
                shutil.rmtree(backup, ignore_errors=True)


@contextmanager
def transaction(directory, expected=None):
    directory = Path(directory).resolve(strict=True)
    state = Path.home() / "Library/Application Support/EasyEDAChat/transactions"
    state = state / hashlib.sha256(os.fsencode(directory)).hexdigest()
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if expected is not None and expected != (info.st_dev, info.st_ino):
                raise RuntimeError("Selected folder changed. Choose it again.")
            tx = Transaction(directory, fd, state)
            tx.recover()
            yield tx
        finally:
            os.close(fd)
