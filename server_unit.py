"""One server, one unit (3.101.0).

Gunicorn runs several worker processes. Work that belongs to the SERVER, not
to a worker (start-up log lines, local backups, one-time upkeep), is done by
exactly one of them, the lead worker; heavy programs share one set of slots.

Both use flock() on small files in the temp directory: the kernel drops a
lock when its process ends, however it ends, so a crashed lead is replaced
by the next worker that asks and a slot can never leak.

Dependency-free: never imports app.py.
"""
import errno
import fcntl
import hashlib
import os
import tempfile
import threading
import time

_DIR = os.path.dirname(os.path.abspath(__file__))
# Per install directory AND per user: two installs on one machine never
# share a lock, and a file left by a root-run script can't block the service.
_KEY = f'{hashlib.md5(_DIR.encode()).hexdigest()[:8]}_{os.getuid()}'


def lock_path(tag):
    return os.path.join(tempfile.gettempdir(), f'321theater_{tag}_{_KEY}.lock')


def _try_lock(path):
    """An open, locked file; None when another holder has it. Raises OSError
    when the file itself can't be used."""
    f = open(path, 'a')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError as e:
        f.close()
        if e.errno in (errno.EWOULDBLOCK, errno.EACCES):
            return None
        raise


def try_lock(tag):
    """A server-wide lock: the open file (close it to release; it is released
    when the process ends too), or None when another worker holds it."""
    return _try_lock(lock_path(tag))


_lead_lock = threading.Lock()
_lead = {'pid': None, 'file': None}


def is_lead():
    """Is this process its server's lead worker? The first to ask keeps the
    role until it ends. When the lock file can't be used at all every worker
    answers True: server work then runs more than once (as it did before
    3.101.0) instead of never."""
    pid = os.getpid()
    with _lead_lock:
        if _lead['pid'] == pid and _lead['file'] is not None:
            return True
        try:
            f = _try_lock(lock_path('lead'))
        except OSError:
            return True
        if f is None:
            return False
        _lead.update(pid=pid, file=f)
        return True


class HostSlots:
    """At most `n` holders at once on the whole server (all workers).
    acquire() / release() must be called by the same thread."""

    def __init__(self, tag, n):
        self.tag, self.n = tag, n
        self._held = threading.local()

    def acquire(self, timeout=0):
        deadline = time.monotonic() + timeout
        while True:
            for i in range(self.n):
                try:
                    f = _try_lock(lock_path(f'{self.tag}{i}'))
                except OSError:
                    f = True            # no usable temp file: don't refuse the work
                if f is not None:
                    self._held.f = f
                    return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.2)

    def release(self):
        f, self._held.f = getattr(self._held, 'f', None), None
        if f is not None and f is not True:
            f.close()                   # closing drops the lock
