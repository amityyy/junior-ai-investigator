"""The reviewer launcher (scripts/start.py): key handling, .env files and safety guards."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("start_script", ROOT / "scripts" / "start.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


start = _load()
KEY = "sk-test-not-a-real-key-0123456789"


def test_env_file_skips_comments_blanks_and_empty_values() -> None:
    text = (
        "# comment\n\nOPENAI_API_KEY=\nexport OPENAI_MODEL='gpt-x'\n"
        'DATABASE_URL="postgresql://u:p@h/db"\nnot a pair\n'
    )

    assert start.parse_env_file(text) == {
        "OPENAI_MODEL": "gpt-x",
        "DATABASE_URL": "postgresql://u:p@h/db",
    }


def test_shell_key_wins_and_model_defaults_only_with_a_key() -> None:
    env, source = start.server_env(
        {"OPENAI_API_KEY": KEY, "PATH": "p"}, {"OPENAI_API_KEY": "from-file"}, use_key=True
    )
    assert (env["OPENAI_API_KEY"], env["OPENAI_MODEL"], source) == (
        KEY,
        start.DEFAULT_MODEL,
        "environment variable",
    )

    env, source = start.server_env({"OPENAI_API_KEY": "  "}, {"OPENAI_API_KEY": KEY}, use_key=True)
    assert (env["OPENAI_API_KEY"], source) == (KEY, ".env file")

    env, source = start.server_env({}, {}, use_key=True)
    assert source is None
    assert "OPENAI_MODEL" not in env


def test_no_key_flag_keeps_the_key_away_from_the_backend() -> None:
    env, source = start.server_env({"OPENAI_API_KEY": KEY}, {}, use_key=False)

    assert source is None
    assert "OPENAI_API_KEY" not in env


def test_rejected_key_is_dropped_and_never_echoed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(start, "check_key", lambda env: (False, "OpenAI rejected the key (401)"))
    env = {"OPENAI_API_KEY": KEY, "OPENAI_MODEL": "m"}

    message = start.live_ai_check(env, ".env file", no_key=False)

    assert message.startswith("off:")
    assert "OPENAI_API_KEY" not in env
    assert KEY not in message


def test_saving_a_key_updates_in_place_and_keeps_other_lines(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("# keep me\nOPENAI_API_KEY=\nDATABASE_URL=x\n", encoding="utf-8")

    start.write_env_values(path, {"OPENAI_API_KEY": KEY, "OPENAI_MODEL": "m"})

    assert path.read_text(encoding="utf-8").splitlines() == [
        "# keep me",
        f"OPENAI_API_KEY={KEY}",
        "DATABASE_URL=x",
        "OPENAI_MODEL=m",
    ]


@pytest.mark.parametrize(
    ("version", "ok"),
    [
        ("v22.11.0", False),
        ("v22.12.0", True),
        ("v23.4.0", False),
        ("v24.0.1", True),
        ("v25.1.0", False),
        ("v26.13.0\n", True),
        ("", False),
    ],
)
def test_node_versions_follow_the_frontend_engines(version: str, ok: bool) -> None:
    assert start.node_version_ok(version) is ok


def test_reset_refuses_paths_outside_local_state(tmp_path: Path) -> None:
    outside = tmp_path / "keep.sqlite3"
    outside.write_text("data")

    with pytest.raises(start.StartError, match="only clears"):
        start.reset_demo({"INVESTIGATOR_SQLITE_PATH": str(outside)})

    assert outside.exists()
