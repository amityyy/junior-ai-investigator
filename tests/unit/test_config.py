from __future__ import annotations

from pathlib import Path

from investigator.config import DEFAULT_SQLITE_PATH, LiveAIReason, Settings, env_value


def test_defaults_need_no_environment() -> None:
    settings = Settings.from_env({})

    assert settings.sqlite_path == DEFAULT_SQLITE_PATH
    assert settings.live_ai_status().enabled is False
    assert settings.live_ai_status().reason_code == LiveAIReason.MISSING_API_KEY


def test_live_ai_needs_both_a_key_and_a_model() -> None:
    key_only = Settings.from_env({"OPENAI_API_KEY": "sk-test"})
    both = Settings.from_env({"OPENAI_API_KEY": "sk-test", "OPENAI_MODEL": " model-x "})

    assert key_only.live_ai_status().reason_code == LiveAIReason.MISSING_MODEL
    assert both.live_ai_status().enabled is True
    assert both.live_ai_status().model == "model-x"


def test_blank_values_count_as_unset() -> None:
    settings = Settings.from_env({"OPENAI_API_KEY": "   ", "INVESTIGATOR_SQLITE_PATH": ""})

    assert settings.has_openai_api_key is False
    assert settings.sqlite_path == DEFAULT_SQLITE_PATH


def test_feature_settings_read_variables_the_same_way() -> None:
    assert env_value("DATABASE_URL", {"DATABASE_URL": "  postgresql://x  "}) == "postgresql://x"
    assert env_value("DATABASE_URL", {"DATABASE_URL": "   "}) is None
    assert env_value("DATABASE_URL", {}) is None


def test_paths_come_from_the_environment() -> None:
    settings = Settings.from_env(
        {"INVESTIGATOR_SQLITE_PATH": "data/x.db", "INVESTIGATOR_FRONTEND_DIST": "web"}
    )

    assert settings.sqlite_path == Path("data/x.db")
    assert settings.frontend_dist == Path("web")


def test_the_api_key_is_never_in_repr_or_status() -> None:
    settings = Settings.from_env({"OPENAI_API_KEY": "sk-secret-value", "OPENAI_MODEL": "m"})

    assert "sk-secret-value" not in repr(settings)
    assert "sk-secret-value" not in settings.live_ai_status().model_dump_json()
    assert settings.openai_api_key() == "sk-secret-value"
