"""``migrate``: apply pending SQLite migrations to the local database."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from investigator.config import Settings
from investigator.storage.sqlite import MigrationError, migrate


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "migrate", help="Apply pending SQLite migrations to the local database."
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=None,
        help="SQLite file. Defaults to INVESTIGATOR_SQLITE_PATH or .local/investigator.sqlite3.",
    )
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    path: Path = args.database or Settings.from_env().sqlite_path
    try:
        applied = migrate(path)
    except MigrationError as exc:
        print(f"Migration failed: {exc}", file=sys.stderr)
        return 1
    if applied:
        for migration in applied:
            print(f"Applied {migration.name}")
    else:
        print(f"{path} is up to date.")
    return 0
