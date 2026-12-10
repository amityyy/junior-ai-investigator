"""Enforce the layering rules in docs/architecture.md."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

from tests.support import REPO_ROOT

PACKAGE = REPO_ROOT / "src" / "investigator"
WEB_FRAMEWORKS = ("fastapi", "starlette", "uvicorn")
# Packages that may use the web framework: the HTTP layer and the CLI that builds the app.
WEB_LAYERS = {"api", "cli"}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def _modules(directory: Path) -> list[Path]:
    return sorted(directory.rglob("*.py"))


def _top(name: str) -> str:
    return name.split(".", 1)[0]


@pytest.mark.parametrize("path", _modules(PACKAGE / "contracts"), ids=lambda p: p.name)
def test_contracts_depend_only_on_stdlib_pydantic_and_contracts(path: Path) -> None:
    disallowed = {
        name
        for name in _imports(path)
        if _top(name) not in sys.stdlib_module_names
        and _top(name) not in {"__future__", "pydantic"}
        and not name.startswith("investigator.contracts")
    }

    assert disallowed == set(), f"{path.name} imports {sorted(disallowed)}"


@pytest.mark.parametrize(
    "path",
    [path for path in _modules(PACKAGE) if path.relative_to(PACKAGE).parts[0] not in WEB_LAYERS],
    ids=lambda p: str(p.relative_to(PACKAGE)),
)
def test_services_stay_free_of_the_web_framework(path: Path) -> None:
    offending = {
        name
        for name in _imports(path)
        if _top(name) in WEB_FRAMEWORKS or name.startswith("investigator.api")
    }

    assert offending == set(), f"{path.relative_to(PACKAGE)} imports {sorted(offending)}"
