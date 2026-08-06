"""Configuration for Sparrow.

Single source of truth for all tunables. Loaded from a TOML file with
sensible-style environment overrides. No YAML dependency (tomllib stdlib).

File precedence:
  1. $SPARROW_CONFIG   (explicit path)
  2. ./sparrow.toml
  3. ~/.config/sparrow/sparrow.toml
  4. built-in defaults

Every value that matters for memory/perf lives here; nothing else in the
codebase hard-codes a tunable.
"""

from __future__ import annotations

import dataclasses
import os
import pathlib
import tomllib

DEFAULT_PERSONA = (
    "You are Sparrow, a private offline AI assistant running on a small "
    "laptop. You are concise, accurate, and careful. If you are not sure, "
    "say so instead of guessing."
)


@dataclasses.dataclass
class BrainConfig:
    endpoint: str = "http://127.0.0.1:11434/v1"
    model: str = "qwen2.5:3b-instruct"
    timeout: float = 120.0
    temperature: float = 0.7
    context_turns: int = 6
    system_prompt: str = DEFAULT_PERSONA


@dataclasses.dataclass
class MemoryConfig:
    path: str = "~/.local/share/sparrow/sparrow.db"
    top_k: int = 5
    candidate_k: int = 20
    lambda_base: float = 0.16
    reinforcement: float = 0.2
    recency_halflife_days: float = 30.0
    weight_relevance: float = 0.5
    weight_recency: float = 0.3
    weight_importance: float = 0.2


@dataclasses.dataclass
class LoggingConfig:
    level: str = "INFO"
    directory: str = "~/.local/share/sparrow/logs"
    max_bytes: int = 5 * 1024 * 1024
    backups: int = 3


@dataclasses.dataclass
class Config:
    brain: BrainConfig
    memory: MemoryConfig
    logging: LoggingConfig
    source: str = "<defaults>"

    def validate(self) -> None:
        if self.memory.top_k < 1 or self.memory.candidate_k < 1:
            raise ValueError("memory.top_k and candidate_k must be >= 1")
        if self.memory.candidate_k < self.memory.top_k:
            raise ValueError("memory.candidate_k must be >= memory.top_k")
        w = (
            self.memory.weight_relevance
            + self.memory.weight_recency
            + self.memory.weight_importance
        )
        if abs(w - 1.0) > 1e-6:
            raise ValueError(f"memory weights must sum to 1.0, got {w:.4f}")
        if self.memory.lambda_base < 0 or self.memory.lambda_base > 1:
            raise ValueError("memory.lambda_base must be in [0, 1]")
        if self.brain.context_turns < 1:
            raise ValueError("brain.context_turns must be >= 1")


def _defaults() -> dict:
    return {
        "brain": dataclasses.asdict(BrainConfig()),
        "memory": dataclasses.asdict(MemoryConfig()),
        "logging": dataclasses.asdict(LoggingConfig()),
    }


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _candidate_paths() -> list[pathlib.Path]:
    paths: list[pathlib.Path] = []
    env = os.environ.get("SPARROW_CONFIG")
    if env:
        paths.append(pathlib.Path(env).expanduser())
    paths.append(pathlib.Path("sparrow.toml").resolve())
    paths.append(pathlib.Path.home() / ".config" / "sparrow" / "sparrow.toml")
    return paths


def load(path: str | None = None) -> Config:
    """Load config from the best available source, merged over defaults."""
    if path is not None:
        chosen = pathlib.Path(path).expanduser()
        if not chosen.exists():
            raise FileNotFoundError(f"Sparrow config not found: {chosen}")
        candidates = [chosen]
    else:
        candidates = _candidate_paths()

    merged: dict = {}
    source = "<defaults>"
    for candidate in candidates:
        if candidate.exists():
            with candidate.open("rb") as fh:
                merged = _deep_merge(merged, tomllib.load(fh))
            source = str(candidate)
            break

    full = _deep_merge(_defaults(), merged)
    cfg = Config(
        brain=BrainConfig(**full["brain"]),
        memory=MemoryConfig(**full["memory"]),
        logging=LoggingConfig(**full["logging"]),
        source=source,
    )
    cfg.validate()

    # Environment overrides (12-factor style).
    os_env = {
        "SPARROW_MODEL": lambda v: setattr(cfg.brain, "model", v),
        "SPARROW_ENDPOINT": lambda v: setattr(cfg.brain, "endpoint", v),
        "SPARROW_DB": lambda v: setattr(cfg.memory, "path", v),
    }
    for var, apply in os_env.items():
        value = os.environ.get(var)
        if value:
            apply(value)
    return cfg