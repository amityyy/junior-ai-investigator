"""Guards for a public repository: no internal registry URLs, secrets or local state."""

from __future__ import annotations

import re
import subprocess

import pytest

from tests.support import REPO_ROOT

INTERNAL_HOSTS = re.compile(
    r"pkgs\.visualstudio\.com|packagefeedproxy\.microsoft\.io|dev\.azure\.com", re.IGNORECASE
)


def _tracked_and_new_files() -> list[str]:
    try:
        output = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],  # noqa: S607
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not available")
    return [line for line in output.splitlines() if line]


def test_lockfiles_and_manifests_do_not_pin_an_internal_registry() -> None:
    for name in ("frontend/package-lock.json", "requirements.txt", "requirements-dev.txt"):
        text = (REPO_ROOT / name).read_text(encoding="utf-8")
        assert not INTERNAL_HOSTS.search(text), f"{name} references an internal package registry"


def test_the_frontend_lockfile_omits_registry_urls() -> None:
    lockfile = (REPO_ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8")

    assert '"resolved"' not in lockfile, "keep omit-lockfile-registry-resolved in frontend/.npmrc"


def test_local_state_and_secrets_are_not_committed() -> None:
    files = _tracked_and_new_files()
    forbidden = [
        path
        for path in files
        if path.startswith((".local/", ".venv/", "frontend/node_modules/", "frontend/dist/"))
        or path.endswith((".sqlite3", ".env"))
        or path
        in (
            "frontend/src/api/schema.gen.ts",
            "data/sample_cases.csv",
            "data/assessments/replay.json",
        )
    ]

    assert forbidden == []
