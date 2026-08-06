"""Structured JSONL logging for Sparrow (Sprint 2: full event coverage).

Logs startup/shutdown, errors, warnings, module load/unload, tool
execution, memory operations, and benchmark results — all as structured
JSON lines with an `event` field, sized rotation, and a never-network
sink. Never logs raw prompts/tokens (privacy, R12).

Event naming convention: `domain.verb` (session.start, cli.turn,
brain.chat, module.loaded, tool.exec, memory.stored, benchmark.run).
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
    "CRITICAL": 50,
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
        self.max_bytes = max_bytes
        self.backups = max(0, backups)
        self._path = self.dir / "sparrow.log"
        self._pending = 0
        self._lock = threading.Lock()

    def _rotate(self) -> None:
        if not self._path.exists():
            return
        if self._path.stat().st_size + self._pending > self.max_bytes:
            self._pending = 0
            for i in range(self.backups, 0, -1):
                dst = self._path.with_suffix(f".log.{i}")
                src = self._path if i == 1 else self._path.with_suffix(f".log.{i - 1}")
                if src.exists():
                    dst.unlink(missing_ok=True)
                    os.replace(src, dst)

    def _log(self, level: str, event: str, **fields) -> None:
        if _LEVELS.get(level.upper(), 20) < self.level:
            return
        if "event" in fields:
            sub = fields.pop("event")
            event = f"{event}.{sub}"
        record = {
            "ts": round(time.time(), 4),
            "level": level.upper(),
            "event": event,
            "pid": os.getpid(),
        }
        record.update(fields)
        line = json.dumps(record, default=str)
        self._pending = len(line) + 1
        with self._lock:
            self._rotate()
            with self._path.open("a") as fh:
                fh.write(line + "\n")
        self._pending = 0

    def debug(self, event: str, **fields) -> None:
        self._log("DEBUG", event, **fields)

    def info(self, event: str, **fields) -> None:
        self._log("INFO", event, **fields)

    def warning(self, event: str, **fields) -> None:
        self._log("WARNING", event, **fields)

    def error(self, event: str, **fields) -> None:
        self._log("ERROR", event, **fields)

    def critical(self, event: str, **fields) -> None:
        self._log("CRITICAL", event, **fields)

    def timing(self, operation: str, seconds: float, **fields) -> None:
        self._log("INFO", "timing", operation=operation, seconds=round(seconds, 4), **fields)

    def benchmark(self, name: str, metrics: dict) -> None:
        """One JSON line per benchmark run — the raw material of history."""
        self._log("INFO", "benchmark", name=name, metrics=metrics)

    def module(self, action: str, module: str, **fields) -> None:
        """Log module load/unload/error uniformly (Task 4)."""
        self._log("INFO", f"module.{action}", module=module, **fields)

    @property
    def path(self) -> pathlib.Path:
        return self._path