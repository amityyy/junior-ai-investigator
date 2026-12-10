"""Command-line entry point: ``python -m investigator <command>``. Commands are discovered
from ``cli/commands``: each module defines ``register(subparsers)`` and sets ``handler``."""

from __future__ import annotations

import argparse
import importlib
import pkgutil
from collections.abc import Callable, Sequence
from typing import cast

from investigator import __version__
from investigator.cli import commands
from investigator.config import Settings
from investigator.logging_config import configure_logging

Handler = Callable[[argparse.Namespace], int]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m investigator",
        description="Junior AI Investigator maintenance commands.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="command")
    for info in sorted(pkgutil.iter_modules(commands.__path__), key=lambda item: item.name):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{commands.__name__}.{info.name}")
        register = getattr(module, "register", None)
        if not callable(register):
            raise RuntimeError(f"{module.__name__} must define register(subparsers)")
        register(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings.from_env()
    # Commands print their report to stdout; structured events go to stderr and the log file.
    configure_logging(settings.log_level, settings.log_file)
    handler = cast(Handler, args.handler)
    return handler(args)
