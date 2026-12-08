"""Cross-process file locking & atomic file write primitives for zywoo工作节点."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any, Iterator
import uuid

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

_THREAD_LOCAL = threading.local()


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_bytes(data)
        for attempt in range(4):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 3:
                    raise
                time.sleep(0.05)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _atomic_write_text(path: Path, text: str) -> None:
    _atomic_write_bytes(path, text.encode("utf-8"))


def _atomic_write_json(path: Path, payload: Any) -> None:
    _atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


class InterProcessFileLock:
    """Reentrant advisory cross-process file lock (msvcrt on Windows, fcntl on POSIX)."""

    def __init__(self, lock_path: Path, timeout: float = 10.0, poll_interval: float = 0.02) -> None:
        self.lock_path = lock_path.resolve()
        self.timeout = max(0.5, float(timeout))
        self.poll_interval = max(0.005, float(poll_interval))
        self._fp: Any = None
        self._reentrant_depth = 0

    @staticmethod
    def _held_counts() -> dict[str, int]:
        held = getattr(_THREAD_LOCAL, "held_locks", None)
        if held is None:
            held = {}
            _THREAD_LOCAL.held_locks = held
        return held

    def acquire(self) -> None:
        key = str(self.lock_path)
        held = self._held_counts()
        depth = held.get(key, 0)
        if depth > 0:
            held[key] = depth + 1
            self._reentrant_depth = depth + 1
            return

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fp = open(self.lock_path, "a+b")
        if sys.platform == "win32":
            fp.seek(0, os.SEEK_END)
            if fp.tell() == 0:
                fp.write(b"\0")
                fp.flush()

        deadline = time.monotonic() + self.timeout
        while True:
            try:
                if sys.platform == "win32":
                    fp.seek(0)
                    msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._fp = fp
                held[key] = 1
                self._reentrant_depth = 1
                return
            except OSError:
                if time.monotonic() >= deadline:
                    fp.close()
                    raise TimeoutError(f"Timed out waiting for file lock: {self.lock_path}")
                time.sleep(self.poll_interval)

    def release(self) -> None:
        key = str(self.lock_path)
        held = self._held_counts()
        depth = held.get(key, 0)
        if depth > 1:
            held[key] = depth - 1
            return
        held.pop(key, None)

        fp = self._fp
        if fp is None:
            return
        self._fp = None
        try:
            if sys.platform == "win32":
                fp.seek(0)
                msvcrt.locking(fp.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                fp.close()
            except OSError:
                pass

    def __enter__(self) -> InterProcessFileLock:
        self.acquire()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.release()


@contextmanager
def locked_operation(thread_lock: Any, lock_path: Path, timeout: float = 10.0) -> Iterator[None]:
    """Acquire in-process RLock first, then reentrant cross-process file lock."""
    with thread_lock:
        with InterProcessFileLock(lock_path, timeout=timeout):
            yield
