from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from investigator.api.factory import create_app
from investigator.config import Settings


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    directory = tmp_path / "dist"
    (directory / "assets").mkdir(parents=True)
    (directory / "index.html").write_text("<div id=root>app</div>", encoding="utf-8")
    (directory / "assets" / "app.js").write_text("console.log('app')", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside the build", encoding="utf-8")
    return directory


@pytest.fixture
def ui_client(tmp_path: Path, dist: Path) -> Iterator[TestClient]:
    settings = Settings(sqlite_path=tmp_path / "s.sqlite3", frontend_dist=dist)
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.mark.parametrize("path", ["/", "/cases/C1050", "/queue"])
def test_client_routes_fall_back_to_the_app_shell(ui_client: TestClient, path: str) -> None:
    response = ui_client.get(path)

    assert response.status_code == 200
    assert "app" in response.text
    assert response.headers["Cache-Control"] == "no-cache"


def test_built_assets_are_served(ui_client: TestClient) -> None:
    response = ui_client.get("/assets/app.js")

    assert response.status_code == 200
    assert "console.log" in response.text


def test_a_missing_asset_is_not_answered_with_html(ui_client: TestClient) -> None:
    response = ui_client.get("/assets/missing.js")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("path", ["/..%2Fsecret.txt", "/assets/..%2F..%2Fsecret.txt"])
def test_files_outside_the_build_are_never_served(ui_client: TestClient, path: str) -> None:
    response = ui_client.get(path)

    assert "outside the build" not in response.text


def test_api_routes_win_and_unknown_api_paths_stay_json(ui_client: TestClient) -> None:
    assert ui_client.get("/api/health").json() == {"status": "ok"}

    response = ui_client.get("/api/unknown")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_without_a_build_the_root_is_a_json_not_found(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
