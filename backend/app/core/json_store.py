"""Atomic, corruption-safe JSON document store.

Replaces the copy-pasted ``try: json.loads(...) except: return {}`` pattern
that silently turned a corrupt database file into an empty database and then
overwrote the original data on the next save.

Guarantees:
- Writes go to a unique temp file in the same directory, are fsynced, then
  atomically renamed over the target (0600 permissions).
- A corrupt / non-object file is quarantined to ``<name>.corrupt-<ts>`` and
  an error is raised instead of pretending the store is empty, so callers
  fail loudly rather than destroying data.
- An advisory file lock (fcntl, POSIX) serialises writers across processes
  where available; threading locks in callers still apply in-process.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator

logger = logging.getLogger(__name__)

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]


class CorruptStoreError(RuntimeError):
    """Raised when a JSON store file exists but cannot be parsed."""


@contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    if fcntl is None:
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def load_json_dict(path: Path) -> Dict[str, Any]:
    """Load a JSON object store. Missing/empty file -> {}. Corrupt -> raise."""
    path = Path(path)
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        quarantine = path.with_name(f"{path.name}.corrupt-{int(time.time())}")
        try:
            path.replace(quarantine)
            logger.error(
                "Corrupt JSON store %s quarantined to %s (%s)", path, quarantine, exc
            )
        except OSError:
            logger.error("Corrupt JSON store %s could not be quarantined: %s", path, exc)
        raise CorruptStoreError(
            f"Data store {path.name} is corrupt and was quarantined; "
            "refusing to treat it as empty."
        ) from exc
    if not isinstance(data, dict):
        raise CorruptStoreError(f"Data store {path.name} does not contain a JSON object.")
    return data


def load_json_list(path: Path) -> list:
    path = Path(path)
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        quarantine = path.with_name(f"{path.name}.corrupt-{int(time.time())}")
        try:
            path.replace(quarantine)
        except OSError:
            pass
        raise CorruptStoreError(
            f"Data store {path.name} is corrupt and was quarantined."
        ) from exc
    if not isinstance(data, list):
        raise CorruptStoreError(f"Data store {path.name} does not contain a JSON array.")
    return data


def save_json(path: Path, data: Any) -> None:
    """Atomically persist ``data`` as JSON with owner-only permissions."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, default=str)
    with _file_lock(path):
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
