"""Route discovery: each public module here defines ``router = APIRouter(...)``, mounted
under ``/api``. Add a module instead of editing a shared list; ``_``-prefixed ones are skipped."""

from __future__ import annotations

import importlib
import pkgutil
from types import ModuleType

from fastapi import APIRouter


class RouteDiscoveryError(RuntimeError):
    """A route module does not expose an ``APIRouter`` named ``router``."""


def discover_routers(package: ModuleType | None = None) -> list[APIRouter]:
    package = package or importlib.import_module(__name__)
    routers: list[APIRouter] = []
    module_names = sorted(info.name for info in pkgutil.iter_modules(package.__path__))
    for name in module_names:
        if name.startswith("_"):
            continue
        module = importlib.import_module(f"{package.__name__}.{name}")
        router = getattr(module, "router", None)
        if not isinstance(router, APIRouter):
            raise RouteDiscoveryError(f"{module.__name__} must define `router = APIRouter(...)`")
        routers.append(router)
    return routers
