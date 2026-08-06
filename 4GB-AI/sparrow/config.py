"""Configuration for Sparrow (Sprint 2: full section coverage).

Single source of truth for all tunables, covering every future module:
brain, memory, voice, planner, safety, performance, experimental, and
module enablement. Loaded from TOML (stdlib tomllib) with 12-factor
environment overrides. No YAML dependency.

File precedence:
  1. $SPARROW_CONFIG   (explicit path)
  2. ./sparrow.toml
  3. ~/.config/sparrow/sparrow.toml
  4. built-in defaults

Extending: add a @dataclass section, a `_defaults` entry, and (if it
has runtime constraints) a block in `validate()`. TOML keys map to the
dataclass fields 1:1; env overrides are registered in `_ENV_OVERRIDES`.
"""

from __future__ import annotations

import dataclasses
import os
import pathlib
import tomllib

from .errors import ConfigError

DEFAULT_PERSONA = (
    "You are Sparrow, a private offline AI assistant running on a small "
    "laptop. You are concise, accurate, and careful. If you are not sure, "
    "say so instead of guessing."
)

DEFAULT_SECTIONS = ("brain", "memory", "logging", "voice", "planner",
                    "safety", "tools", "performance", "experimental", "modules")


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
class VoiceConfig:
    enabled: bool = False
    wake_word: bool = True
    model_dir: str = "~/.local/share/sparrow/voice"
    stt: str = "whisper.cpp"
    tts: str = "piper"


@dataclasses.dataclass
class PlannerConfig:
    max_steps: int = 6
    plan_max_tokens: int = 400
    think_max_tokens: int = 800
    final_max_tokens: int = 1200
    clarification_cap: int = 2


@dataclasses.dataclass
class SafetyConfig:
    mode: str = "ask"  # deny | ask | allow
    allow_read: bool = True
    allow_terminal: bool = False
    bubblewrap: bool = False


@dataclasses.dataclass
class ToolsConfig:
    enabled: str = "calculator,memory_search,datetime,units"
    timeout_seconds: float = 30.0


@dataclasses.dataclass
class PerformanceConfig:
    keep_alive_seconds: int = 600
    context_cap_tokens: int = 8192
    kv_quant: str = "q8_0"
    threads: int = 2
    zram_hint: bool = True


@dataclasses.dataclass
class ExperimentalConfig:
    memory_vector: bool = False
    async_extraction: bool = True


@dataclasses.dataclass
class ModulesConfig:
    enabled: str = "brain,memory"  # comma-separated; loader resolves ids
    disabled: str = ""


@dataclasses.dataclass
class Config:
    brain: BrainConfig
    memory: MemoryConfig
    logging: LoggingConfig
    voice: VoiceConfig
    planner: PlannerConfig
    safety: SafetyConfig
    tools: ToolsConfig
    performance: PerformanceConfig
    experimental: ExperimentalConfig
    modules: ModulesConfig
    source: str = "<defaults>"

    def validate(self) -> None:
        if self.memory.top_k < 1 or self.memory.candidate_k < 1:
            raise ConfigError("memory.top_k and candidate_k must be >= 1",
                              code="config.invalid_weights")
        if self.memory.candidate_k < self.memory.top_k:
            raise ConfigError("memory.candidate_k must be >= memory.top_k",
                              code="config.invalid_weights")
        w = (self.memory.weight_relevance + self.memory.weight_recency +
             self.memory.weight_importance)
        if abs(w - 1.0) > 1e-6:
            raise ConfigError(f"memory weights must sum to 1.0, got {w:.4f}",
                              code="config.invalid_weights")
        if not (0.0 <= self.memory.lambda_base <= 1.0):
            raise ConfigError("memory.lambda_base must be in [0, 1]",
                              code="config.out_of_range")
        if self.brain.context_turns < 1:
            raise ConfigError("brain.context_turns must be >= 1",
                              code="config.out_of_range")
        if self.planner.max_steps < 1 or self.planner.max_steps > 10:
            raise ConfigError("planner.max_steps must be in [1, 10]",
                              code="config.out_of_range")
        if self.safety.mode not in ("deny", "ask", "allow"):
            raise ConfigError(f"safety.mode must be one of deny/ask/allow, got {self.safety.mode!r}",
                              code="config.invalid_value")
        if self.performance.context_cap_tokens < 512:
            raise ConfigError("performance.context_cap_tokens must be >= 512",
                              code="config.out_of_range")

    @classmethod
    def load(cls, path: str | None = None) -> Config:
        """Load config from the best available source, merged over defaults."""
        merged, source = _load_from_file(path)
        return _build(merged, source)


def _defaults() -> dict:
    return {
        "brain": dataclasses.asdict(BrainConfig()),
        "memory": dataclasses.asdict(MemoryConfig()),
        "logging": dataclasses.asdict(LoggingConfig()),
        "voice": dataclasses.asdict(VoiceConfig()),
        "planner": dataclasses.asdict(PlannerConfig()),
        "safety": dataclasses.asdict(SafetyConfig()),
        "tools": dataclasses.asdict(ToolsConfig()),
        "performance": dataclasses.asdict(PerformanceConfig()),
        "experimental": dataclasses.asdict(ExperimentalConfig()),
        "modules": dataclasses.asdict(ModulesConfig()),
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
    return Config.load(path)


def _load_from_file(path: str | None) -> tuple[dict, str]:
    if path is not None:
        chosen = pathlib.Path(path).expanduser()
        if not chosen.exists():
            raise ConfigError(f"Sparrow config not found: {chosen}",
                              code="config.not_found", recoverable=False)
        candidates = [chosen]
    else:
        candidates = _candidate_paths()

    merged: dict = {}
    source = "<defaults>"
    for candidate in candidates:
        if candidate.exists():
            with candidate.open("rb") as fh:
                try:
                    merged = _deep_merge(merged, tomllib.load(fh))
                except tomllib.TOMLDecodeError as exc:
                    raise ConfigError(f"invalid TOML in {candidate}: {exc}",
                                      code="config.toml_error") from exc
            source = str(candidate)
            break
    return merged, source


def _build(merged: dict, source: str) -> Config:
    full = _deep_merge(_defaults(), merged)
    try:
        cfg = Config(
            brain=BrainConfig(**full["brain"]),
            memory=MemoryConfig(**full["memory"]),
            logging=LoggingConfig(**full["logging"]),
            voice=VoiceConfig(**full["voice"]),
            planner=PlannerConfig(**full["planner"]),
            safety=SafetyConfig(**full["safety"]),
            tools=ToolsConfig(**full["tools"]),
            performance=PerformanceConfig(**full["performance"]),
            experimental=ExperimentalConfig(**full["experimental"]),
            modules=ModulesConfig(**full["modules"]),
            source=source,
        )
    except TypeError as exc:
        raise ConfigError(f"unknown config key or type mismatch: {exc}",
                          code="config.unknown_key") from exc
    cfg.validate()
    _apply_env_overrides(cfg)
    return cfg


_ENV_OVERRIDES = {
    "SPARROW_MODEL": lambda cfg, v: setattr(cfg.brain, "model", v),
    "SPARROW_ENDPOINT": lambda cfg, v: setattr(cfg.brain, "endpoint", v),
    "SPARROW_DB": lambda cfg, v: setattr(cfg.memory, "path", v),
    "SPARROW_LOGLEVEL": lambda cfg, v: setattr(cfg.logging, "level", v),
    "SPARROW_VOICE": lambda cfg, v: setattr(cfg.voice, "enabled", v.lower() == "true"),
}


def _apply_env_overrides(cfg: Config) -> None:
    for var, apply in _ENV_OVERRIDES.items():
        value = os.environ.get(var)
        if value:
            apply(cfg, value)