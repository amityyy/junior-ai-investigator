"""Keep documentation navigable: every relative Markdown link must resolve."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.support import REPO_ROOT

SKIP_DIRS = {".git", ".venv", "node_modules", "dist", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
EXTERNAL = ("http://", "https://", "mailto:", "#")


def _markdown_files() -> list[Path]:
    return sorted(
        path
        for path in REPO_ROOT.rglob("*.md")
        if not SKIP_DIRS.intersection(path.relative_to(REPO_ROOT).parts)
    )


def _without_code(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return re.sub(r"`[^`\n]*`", "", text)


@pytest.mark.parametrize(
    "path", _markdown_files(), ids=lambda p: p.relative_to(REPO_ROOT).as_posix()
)
def test_relative_links_point_to_existing_files(path: Path) -> None:
    broken = []
    for target in LINK.findall(_without_code(path.read_text(encoding="utf-8"))):
        if target.startswith(EXTERNAL):
            continue
        relative = target.split("#", 1)[0]
        if relative and not (path.parent / relative).exists():
            broken.append(target)

    assert broken == [], f"{path.relative_to(REPO_ROOT)} links to missing files: {broken}"


def test_every_decision_record_is_indexed() -> None:
    adr_dir = REPO_ROOT / "docs" / "adr"
    index = (adr_dir / "README.md").read_text(encoding="utf-8")
    records = sorted(p.name for p in adr_dir.glob("[0-9][0-9][0-9][0-9]-*.md"))

    assert records, "expected at least one decision record"
    assert [name for name in records if f"({name})" not in index] == []
