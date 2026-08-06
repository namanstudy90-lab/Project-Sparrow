"""Sparrow error taxonomy — every failure is categorized, recoverable or
not, and user-actionable.

Design (Sprint 2, Task 6):
  - category: machine-consumable group (CONFIG, STORAGE, NETWORK, MODULE,
    TIMEOUT, TOOL, SECURITY, INTERNAL).
  - code: stable machine code, e.g. "config.invalid_weights".
  - recoverable: whether the system may continue degraded after the error.
  - user_message: one line the CLI may show a user.
  - debug: structured detail for logs (never secrets).
Recovery strategies are declared, not executed here; the module layer
decides (retry / degrade / abort) based on `recoverable` and `category`.
"""

from __future__ import annotations

from enum import Enum


class ErrorCategory(str, Enum):
    CONFIG = "config"
    STORAGE = "storage"
    NETWORK = "network"
    MODULE = "module"
    TIMEOUT = "timeout"
    TOOL = "tool"
    SECURITY = "security"
    INTERNAL = "internal"


class SparrowError(Exception):
    category = ErrorCategory.INTERNAL
    code = "sparrow.error"
    recoverable = False
    user_message = "Something went wrong."

    def __init__(
        self,
        message: str = "",
        *,
        code: str | None = None,
        category: ErrorCategory | None = None,
        recoverable: bool | None = None,
        user_message: str | None = None,
        debug: dict | None = None,
    ) -> None:
        super().__init__(message or self.__doc__ or self.user_message)
        if code:
            self.code = code
        if category:
            self.category = category
        if recoverable is not None:
            self.recoverable = recoverable
        if user_message:
            self.user_message = user_message
        self.debug = debug or {}

    def as_dict(self) -> dict:
        return {
            "category": self.category.value,
            "code": self.code,
            "recoverable": self.recoverable,
            "user_message": self.user_message,
            "debug": self.debug,
            "detail": str(self),
        }

    def __str__(self) -> str:
        detail = super().__str__()
        return f"[{self.category.value}] {self.code}: {detail}"


class ConfigError(SparrowError):
    category = ErrorCategory.CONFIG
    code = "config.invalid"
    recoverable = False
    user_message = "The configuration is invalid; check the error detail."


class StorageError(SparrowError):
    category = ErrorCategory.STORAGE
    code = "storage.failed"
    recoverable = True
    user_message = "A storage operation failed; recent conversation may be lost."


class NetworkError(SparrowError):
    category = ErrorCategory.NETWORK
    code = "network.failed"
    recoverable = True
    user_message = "A network operation failed; retrying."


class ModuleError(SparrowError):
    category = ErrorCategory.MODULE
    code = "module.failed"
    recoverable = True
    user_message = "A module failed; Sparrow will continue degraded."


class TimeoutError(SparrowError):
    category = ErrorCategory.TIMEOUT
    code = "timeout.exceeded"
    recoverable = True
    user_message = "An operation took too long and was cancelled."


class ToolError(SparrowError):
    category = ErrorCategory.TOOL
    code = "tool.failed"
    recoverable = True
    user_message = "The tool failed; no changes were made."


class SecurityError(SparrowError):
    category = ErrorCategory.SECURITY
    code = "security.denied"
    recoverable = True
    user_message = "That action was not allowed."


def wrap(exc: Exception, *, code: str | None = None, category: ErrorCategory | None = None,
         recoverable: bool | None = None, user_message: str | None = None) -> SparrowError:
    """Wrap an unknown exception into a categorized SparrowError."""
    return SparrowError(
        f"{type(exc).__name__}: {exc}",
        code=code or "internal.unhandled",
        category=category,
        recoverable=recoverable,
        user_message=user_message,
    )