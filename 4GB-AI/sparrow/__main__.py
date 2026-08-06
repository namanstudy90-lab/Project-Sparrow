"""Sparrow v0.2 — central entry point.

Usage:
  python -m sparrow [--config PATH] [--one-shot QUERY]   chat mode
  python -m sparrow benchmark run [suite...]             benchmark mode
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("benchmark", "bench"):
        from .benchmark.__main__ import _main
        return _main(args[1:])
    from .cli import main as cli_main
    return cli_main(args)


if __name__ == "__main__":
    raise SystemExit(main())