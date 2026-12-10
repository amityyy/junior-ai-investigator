"""Local SQLite for investigation state. Migrations are ``NNNN_name.sql`` files applied once,
in order, with a checksum so an edited migration is caught instead of silently diverging."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path

MIGRATION_FILE = re.compile(r"^(?P<version>\d{4})_(?P<slug>[a-z0-9_]+)\.sql$")
MIGRATIONS_PACKAGE = "investigator.storage.migrations"

_CREATE_LEDGER = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL,
    checksum   TEXT    NOT NULL,
    applied_at TEXT    NOT NULL
)
"""


class MigrationError(RuntimeError):
    """The migration files or the database ledger are inconsistent."""


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def load_migrations(source: Traversable | Path | None = None) -> list[Migration]:
    """Read ``*.sql`` migrations from the package (or ``source``) in version order."""
    directory = source if source is not None else resources.files(MIGRATIONS_PACKAGE)
    migrations: dict[int, Migration] = {}
    for entry in directory.iterdir():
        if not entry.name.endswith(".sql"):
            continue
        match = MIGRATION_FILE.fullmatch(entry.name)
        if match is None:
            raise MigrationError(
                f"{entry.name}: name migrations NNNN_short_description.sql (lowercase, digits, _)"
            )
        version = int(match["version"])
        if version in migrations:
            raise MigrationError(
                f"{entry.name} reuses version {version:04d} from {migrations[version].name}"
            )
        sql = entry.read_text(encoding="utf-8").replace("\r\n", "\n")
        migrations[version] = Migration(version=version, name=entry.name, sql=sql)
    return [migrations[version] for version in sorted(migrations)]


def connect(path: Path) -> sqlite3.Connection:
    """Open the local database with explicit transactions and foreign keys enforced."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Autocommit mode: migrations and services issue BEGIN/COMMIT themselves.
    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row
    # SQLite leaves foreign keys off per connection; wait instead of failing on a brief lock.
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def apply_migrations(
    connection: sqlite3.Connection, migrations: Iterable[Migration]
) -> list[Migration]:
    """Apply pending migrations, each in its own transaction. Returns the ones applied now."""
    migrations = list(migrations)
    connection.execute(_CREATE_LEDGER)
    ledger = {
        row[0]: (row[1], row[2])
        for row in connection.execute("SELECT version, name, checksum FROM schema_migrations")
    }

    known = {migration.version for migration in migrations}
    # A version recorded in the database but absent from the code means another branch's DB.
    unknown = sorted(set(ledger) - known)
    if unknown:
        names = ", ".join(ledger[version][0] for version in unknown)
        raise MigrationError(
            f"The database has migrations this code does not include ({names}). It was likely "
            "created on another branch; reset the local database to continue."
        )

    applied: list[Migration] = []
    for migration in migrations:
        recorded = ledger.get(migration.version)
        if recorded is not None:
            # Already applied: only verify the file has not been edited since.
            if recorded[1] != migration.checksum:
                raise MigrationError(
                    f"{migration.name} changed after it was applied. Add a new migration instead."
                )
            continue
        _apply_one(connection, migration)
        applied.append(migration)
    return applied


def migrate(path: Path, migrations: Iterable[Migration] | None = None) -> list[Migration]:
    """Open ``path``, apply pending migrations and close the connection."""
    with closing(connect(path)) as connection:
        return apply_migrations(connection, load_migrations() if migrations is None else migrations)


def _apply_one(connection: sqlite3.Connection, migration: Migration) -> None:
    # Values are validated (integer, file-name pattern, hex digest, ISO timestamp), so the
    # ledger insert can live inside the same script and transaction as the migration itself.
    applied_at = datetime.now(UTC).isoformat(timespec="seconds")
    script = (
        "BEGIN;\n"
        f"{migration.sql}\n;\n"
        "INSERT INTO schema_migrations (version, name, checksum, applied_at) VALUES "
        f"({migration.version}, '{migration.name}', '{migration.checksum}', '{applied_at}');\n"
        "COMMIT;"
    )
    try:
        connection.executescript(script)
    except sqlite3.Error as exc:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise MigrationError(f"{migration.name} failed and was rolled back: {exc}") from exc
