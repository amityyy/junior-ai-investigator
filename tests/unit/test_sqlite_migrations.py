from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from investigator.storage.sqlite import (
    Migration,
    MigrationError,
    apply_migrations,
    connect,
    load_migrations,
    migrate,
)


def _write(directory: Path, name: str, sql: str) -> None:
    (directory / name).write_text(sql, encoding="utf-8")


def _tables(path: Path) -> set[str]:
    with closing(connect(path)) as connection:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {row[0] for row in rows}


@pytest.fixture
def migrations_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "migrations"
    directory.mkdir()
    _write(directory, "0601_reviews.sql", "CREATE TABLE reviews (id INTEGER PRIMARY KEY);")
    _write(directory, "0401_documents.sql", "CREATE TABLE documents (id INTEGER PRIMARY KEY);")
    _write(directory, "README.md", "not a migration")
    return directory


def test_loads_sql_files_in_version_order(migrations_dir: Path) -> None:
    loaded = load_migrations(migrations_dir)

    assert [m.name for m in loaded] == ["0401_documents.sql", "0601_reviews.sql"]


def test_applies_once_and_records_each_migration(tmp_path: Path, migrations_dir: Path) -> None:
    database = tmp_path / "nested" / "state.sqlite3"
    migrations = load_migrations(migrations_dir)

    first = migrate(database, migrations)
    second = migrate(database, migrations)

    assert [m.version for m in first] == [401, 601]
    assert second == []
    assert {"documents", "reviews", "schema_migrations"} <= _tables(database)


def test_editing_an_applied_migration_is_an_error(tmp_path: Path, migrations_dir: Path) -> None:
    database = tmp_path / "state.sqlite3"
    migrate(database, load_migrations(migrations_dir))
    _write(migrations_dir, "0401_documents.sql", "CREATE TABLE documents (id TEXT);")

    with pytest.raises(MigrationError, match="changed after it was applied"):
        migrate(database, load_migrations(migrations_dir))


def test_a_database_from_another_branch_is_reported(tmp_path: Path, migrations_dir: Path) -> None:
    database = tmp_path / "state.sqlite3"
    migrate(database, load_migrations(migrations_dir))
    (migrations_dir / "0601_reviews.sql").unlink()

    with pytest.raises(MigrationError, match="does not include"):
        migrate(database, load_migrations(migrations_dir))


def test_a_failing_migration_rolls_back_completely(tmp_path: Path) -> None:
    database = tmp_path / "state.sqlite3"
    broken = Migration(
        version=701,
        name="0701_broken.sql",
        sql="CREATE TABLE partial (id INTEGER);\nTHIS IS NOT SQL;",
    )

    with pytest.raises(MigrationError, match="rolled back"):
        migrate(database, [broken])

    assert "partial" not in _tables(database)
    with closing(connect(database)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 0


@pytest.mark.parametrize("name", ["601_reviews.sql", "0601-reviews.sql", "0601_Reviews.sql"])
def test_badly_named_files_are_rejected(tmp_path: Path, name: str) -> None:
    _write(tmp_path, name, "SELECT 1;")

    with pytest.raises(MigrationError, match="NNNN_short_description"):
        load_migrations(tmp_path)


def test_duplicate_versions_are_rejected(migrations_dir: Path) -> None:
    _write(migrations_dir, "0601_other.sql", "SELECT 1;")

    with pytest.raises(MigrationError, match="reuses version 0601"):
        load_migrations(migrations_dir)


def test_packaged_migrations_load_and_apply(tmp_path: Path) -> None:
    packaged = load_migrations()

    with closing(connect(tmp_path / "state.sqlite3")) as connection:
        assert apply_migrations(connection, packaged) == packaged
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert isinstance(connection, sqlite3.Connection)
