"""Module system for Sparrow (Sprint 2, Task 4).

Every future module (Brain, Planner, Memory, Voice, Tools, Personality,
Learning, Safety) is an independently loadable, replaceable, testable
unit. Modules:

  - declare `name`, `version`, `dependencies`, and a `handle` of the
    component they wrap;
  - receive (config, bus, logger) at construction — never globals;
  - publish/subscribe events; never call each other directly;
  - are loaded lazily by the Loader (import only on enablement — RAM
    discipline: an idle Sparrow imports nothing beyond core).

The Registry maps a module id to a class; registering a new class under
the same id replaces the previous one (replaceability, S11). The Loader
resolves enablement from config, topologically sorts dependencies, and
instantiates in dependency order.
"""

from __future__ import annotations

import importlib
import inspect
import time
from dataclasses import dataclass, field
from typing import Any, Type

from ..config import Config
from ..errors import ConfigError, ModuleError, SparrowError
from ..events import E_MODULE_ERROR, E_MODULE_STARTED, E_MODULE_STOPPED, EventBus
from ..logging_ import SparrowLogger


@dataclass
class Module:
    """Base class for Sparrow modules (duck-typed; registration only
    requires the class attributes and `handle`)."""

    name: str
    version: str = "0.1"
    dependencies: list[str] = field(default_factory=list)

    def __init__(self, config: Config, bus: EventBus, logger: SparrowLogger) -> None:
        self.config = config
        self.bus = bus
        self.log = logger

    @property
    def handle(self) -> Any:
        """The wrapped component instance (Brain, MemoryStore, ...)."""
        raise NotImplementedError

    def start(self) -> None:
        self.bus.emit(E_MODULE_STARTED, source=self.name, module=self.name)

    def stop(self) -> None:
        self.bus.emit(E_MODULE_STOPPED, source=self.name, module=self.name)


class Registry:
    """id → Module class; re-registering an id replaces it (S11)."""

    def __init__(self) -> None:
        self._classes: dict[str, Type] = {}

    def register(self, module_id: str, cls: Type) -> None:
        if not (hasattr(cls, "name") and hasattr(cls, "handle")):
            raise ModuleError(f"module class {cls!r} lacks name/handle",
                              code="module.invalid_class")
        self._classes[module_id] = cls

    def __contains__(self, module_id: str) -> bool:
        return module_id in self._classes

    def ids(self) -> list[str]:
        return sorted(self._classes)

    def get(self, module_id: str) -> Type:
        try:
            return self._classes[module_id]
        except KeyError as exc:
            raise ModuleError(f"module {module_id!r} not registered",
                              code="module.unknown") from exc


def default_registry() -> Registry:
    """The built-in registry. Imported lazily inside this function so
    an idle Sparrow never imports module wrappers it does not use."""
    from .brain_module import BrainModule
    from .memory_module import MemoryModule

    registry = Registry()
    registry.register("brain", BrainModule)
    registry.register("memory", MemoryModule)
    return registry


class Loader:
    """Instantiates enabled modules in dependency order, lazily."""

    def __init__(self, config: Config, bus: EventBus, logger: SparrowLogger,
                 registry: Registry | None = None) -> None:
        self.config = config
        self.bus = bus
        self.log = logger
        self.registry = registry if registry is not None else default_registry()
        self._instances: dict[str, Module] = {}

    def _enabled_ids(self) -> list[str]:
        def split(value: str) -> list[str]:
            return [part.strip() for part in value.split(",") if part.strip()]

        enabled = split(self.config.modules.enabled)
        disabled = set(split(self.config.modules.disabled))
        return [mid for mid in enabled if mid not in disabled]

    def _topological(self, ids: list[str]) -> list[str]:
        order: list[str] = []
        visited: set[str] = set()

        def visit(module_id: str, stack: set[str]) -> None:
            if module_id in visited:
                return
            if module_id in stack:
                raise ConfigError(f"circular module dependency at {module_id!r}",
                                  code="config.module_cycle")
            cls = self.registry.get(module_id)
            stack.add(module_id)
            for dep in getattr(cls, "dependencies", []):
                if dep not in visited:
                    visit(dep, stack)
            stack.discard(module_id)
            visited.add(module_id)
            order.append(module_id)

        for module_id in ids:
            visit(module_id, set())
        return order

    def load(self, ids: list[str] | None = None) -> dict[str, Module]:
        """Instantiate and start modules. Returns {id: module} in
        dependency order; already-loaded modules are returned as-is."""
        ids = ids if ids is not None else self._enabled_ids()
        order = self._topological([mid for mid in ids if mid not in self._instances])
        for module_id in order:
            cls = self.registry.get(module_id)
            started = time.monotonic()
            try:
                module = cls(self.config, self.bus, self.log)
                module.start()
            except SparrowError:
                raise
            except Exception as exc:
                raise ModuleError(f"failed to start module {module_id!r}: {exc}",
                                  code="module.start_failed",
                                  recoverable=True) from exc
            elapsed = (time.monotonic() - started) * 1000.0
            self.log.module("loaded", module_id, version=getattr(cls, "version", "?"),
                            load_ms=round(elapsed, 2))
            self._instances[module_id] = module
        return self._instances

    def unload(self, module_id: str) -> None:
        module = self._instances.pop(module_id, None)
        if module is None:
            return
        try:
            module.stop()
        except SparrowError:
            raise
        except Exception as exc:
            self.log.module("error", module_id, error=str(exc))
        self.log.module("unloaded", module_id)

    def get(self, module_id: str) -> Module:
        try:
            return self._instances[module_id]
        except KeyError as exc:
            raise ModuleError(f"module {module_id!r} not loaded",
                              code="module.not_loaded", recoverable=True) from exc

    def instances(self) -> dict[str, Module]:
        return dict(self._instances)

    def shutdown(self) -> None:
        # reverse start order: dependents stop before their dependencies
        for module_id in reversed(list(self._instances)):
            self.unload(module_id)


def load_module_class(module_id: str, class_name: str, module_path: str) -> Type:
    """Lazy-import a module class by (id, class name, import path)."""
    imported = importlib.import_module(module_path)
    cls = getattr(imported, class_name, None)
    if cls is None:
        raise ModuleError(f"{module_path} has no {class_name!r}",
                          code="module.missing_class")
    return cls