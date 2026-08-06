"""Structured JSONL logging for Sparrow.

Single-responsibility logger: emits one JSON object per line with an
`event` field plus structured fields. Rotation is size-bounded.
No network sink by default. Never logs raw prompts/tokens (privacy).
"""

from __future__ import annotations

import json
import os
import pathlib
import threading
import time

_LEVELS = {
    "DEBUG": 10,
    "INFO": 20,
    "WARNING": 30,
    "ERROR": 40,
}


class SparrowLogger:
    def __init__(
        self,
        directory: str = "~/.local/share/sparrow/logs",
        level: str = "INFO",
        max_bytes: int = 5 * 1024 * 1024,
        backups: int = 3,
    ) -> None:
        self.dir = pathlib.Path(directory).expanduser()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.level = _LEVELS.get(level.upper(), 20)
        self.max_bytes = max(1024, max_bytes)
        self.backups = max(0, backups)
        self._path = self.dir / "sparrow.log"
        self._lock = threading.Lock()

    def _rotate(self) -> None:
        if not self._path.exists() or self._path.stat().st_size < self.max_bytes:
            return
        for i in range(self.backups, 0, -1):
            dst = self._path.with_suffix(f".log.{i}")
            src = self._path if i == 1 else self._path.with_suffix(f".log.{i - 1}")
            if src.exists():
                dst.unlink(missing_ok=True)
                os.replace(src, dst)

    def _log(self, level: str, event: str, **fields) -> None:
        if _LEVELS.get(level.upper(), 20) < self.level:
            return
        record = {
            "ts": time.time(),
            "level": level.upper(),
            "event": event,
            "pid": os.getpid(),
        }
        record.update(fields)
        line = json.dumps(record, default=str)
        with self._lock:
            self._rotate()
            with self._path.open("a") as fh:
                fh.write(line + "\n")

    def debug(self, event: str, **fields) -> None:
        self._log("DEBUG", event, **fields)

    def info(self, event: str, **fields) -> None:
        self._log("INFO", event, **fields)

    def warning(self, event: str, **fields) -> None:
        self._log("WARNING", event, **fields)

    def error(self, event: str, **fields) -> None:
        self._log("ERROR", event, **fields)

    def timing(self, operation: str, seconds: float, **fields) -> None:
        self._log("INFO", "timing", operation=operation, seconds=round(seconds, 4), **fields)

    @property
    def path(self) -> pathlib.Path:
        return self._path