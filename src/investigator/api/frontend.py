"""Serve the built React app from FastAPI so a reviewer starts a single process."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from investigator.api.errors import ApiError
from investigator.contracts.errors import ErrorCode

_NO_CACHE = {"Cache-Control": "no-cache"}


def mount_frontend(app: FastAPI, dist: Path) -> bool:
    """Serve ``dist`` and fall back to ``index.html`` for client routes; register after /api.
    Returns False when there is no build, which is normal while Vite serves the UI."""
    index = dist / "index.html"
    if not index.is_file():
        return False
    root = dist.resolve()

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def serve_frontend(full_path: str) -> FileResponse:
        # Unknown API paths must stay JSON errors, never the HTML app shell.
        if full_path == "api" or full_path.startswith("api/"):
            raise ApiError(ErrorCode.NOT_FOUND)
        if full_path:
            # Resolve and contain the path so "../" cannot read files outside the build.
            candidate = (root / full_path).resolve()
            if not candidate.is_relative_to(root):
                raise ApiError(ErrorCode.NOT_FOUND)
            if candidate.is_file():
                return FileResponse(candidate)
            # A missing asset (has an extension) is a 404; anything else is a client-side route.
            if Path(full_path).suffix:
                raise ApiError(ErrorCode.NOT_FOUND)
        # Never cache the shell, so a rebuild's new hashed asset names are picked up.
        return FileResponse(index, headers=_NO_CACHE)

    return True
