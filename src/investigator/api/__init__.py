"""HTTP API served by ``uvicorn investigator.api:app``. ``app`` is built on first access,
so importing routes, contracts or tests never reads the environment or opens the database."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from investigator.api.factory import create_app

if TYPE_CHECKING:
    from fastapi import FastAPI

    app: FastAPI

_app: Any = None


def __getattr__(name: str) -> Any:
    # Module-level __getattr__ (PEP 562) creates the app lazily and caches it.
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["app", "create_app"]
