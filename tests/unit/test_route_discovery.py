from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from fastapi import APIRouter

from investigator.api.routes import RouteDiscoveryError, discover_routers


def _make_package(root: Path, name: str, modules: dict[str, str]) -> None:
    package = root / name
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    for module, source in modules.items():
        (package / f"{module}.py").write_text(source, encoding="utf-8")


ROUTER = "from fastapi import APIRouter\nrouter = APIRouter()\n"


def test_discovers_every_public_module_in_name_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_package(
        tmp_path, "routes_ok", {"zeta": ROUTER, "alpha": ROUTER, "_private": "router = None\n"}
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    package = importlib.import_module("routes_ok")

    routers = discover_routers(package)

    assert len(routers) == 2
    assert all(isinstance(router, APIRouter) for router in routers)
    assert routers[0] is importlib.import_module("routes_ok.alpha").router


def test_a_module_without_a_router_fails_fast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_package(tmp_path, "routes_bad", {"orphan": "value = 1\n"})
    monkeypatch.syspath_prepend(str(tmp_path))

    with pytest.raises(RouteDiscoveryError, match=r"routes_bad\.orphan"):
        discover_routers(importlib.import_module("routes_bad"))


def test_the_shipped_route_modules_are_all_mounted() -> None:
    paths = {
        getattr(route, "path", None) for router in discover_routers() for route in router.routes
    }

    assert {"/health", "/runtime", "/queue", "/cases/{case_id}"} <= paths
