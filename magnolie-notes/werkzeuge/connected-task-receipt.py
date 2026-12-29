"""#899: Linux-Leser für einen beendeten synthetischen Taskversuch.

Frische und Ausschluss paralleler Schreiber muss der Aufrufer sicherstellen.
"""

import os
import re
import stat
import sys
from contextlib import contextmanager


NAME = "connected-task.txt"


def require(condition):
    if not condition:
        raise ValueError


@contextmanager
def directory(path):
    parts = path.split("/")
    require(parts[0] == "" and len(parts) > 1)
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags | os.O_PATH)
    try:
        for index, part in enumerate(parts[1:], 1):
            require(part not in ("", ".", ".."))
            access = os.O_RDONLY if index == len(parts) - 1 else os.O_PATH
            parent = fd
            fd = os.open(part, flags | access, dir_fd=parent)
            os.close(parent)
        yield fd
    finally:
        os.close(fd)


def snapshot(info):
    return (info.st_dev, info.st_ino, info.st_uid, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def entry(folder, size):
    with os.scandir(folder) as entries:
        first = next(entries, None)
        require(first is not None and first.name == NAME and next(entries, None) is None)
    info = os.stat(NAME, dir_fd=folder, follow_symlinks=False)
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid())
    require(info.st_nlink == 1 and info.st_size == size)
    require(stat.S_IMODE(info.st_mode) in (0o400, 0o600))
    return snapshot(info)


def check(path, dev, ino, attempt, status):
    require(status == "0" and re.fullmatch("[0-9a-f]{32}", attempt))
    expected = f"connected-v1 {attempt} :app:connectedReleaseAndroidTest EXECUTED\n".encode("ascii")
    with directory(path) as folder:
        info = os.fstat(folder)
        require((dev, ino) == (str(info.st_dev), str(info.st_ino)))
        require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700)
        before = entry(folder, len(expected))
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY
        fd = os.open(NAME, flags, dir_fd=folder)
        try:
            require(snapshot(os.fstat(fd)) == before)
            require(os.read(fd, len(expected) + 1) == expected)
            require(os.read(fd, 1) == b"")
            require(snapshot(os.fstat(fd)) == before)
            with directory(path) as current:
                require(snapshot(os.fstat(current)) == snapshot(info))
                require(entry(current, len(expected)) == before)
                require(snapshot(os.fstat(current)) == snapshot(info))
        finally:
            os.close(fd)


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 6)
        check(*sys.argv[1:])
    except (OSError, ValueError, OverflowError):
        sys.exit("Tasknachweis ungültig.")
