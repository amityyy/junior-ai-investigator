"""``export-openapi``: write or check the committed API contract used by the frontend."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from investigator.api.factory import create_app
from investigator.config import Settings

DEFAULT_OUTPUT = Path("contracts") / "openapi.json"


def render_openapi() -> str:
    """Deterministic OpenAPI JSON. Uses default settings so the output never depends on env."""
    # A missing build folder keeps the static UI catch-all route out of the app entirely.
    app = create_app(Settings(frontend_dist=Path("__no_frontend__")))
    # Sorted keys and a trailing newline keep the committed file diff-stable.
    return json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def register(subparsers: Any) -> None:
    parser: argparse.ArgumentParser = subparsers.add_parser(
        "export-openapi",
        help="Write contracts/openapi.json, or verify it is current with --check.",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit with status 1 if the file differs from the current API.",
    )
    parser.set_defaults(handler=run)


def run(args: argparse.Namespace) -> int:
    output: Path = args.output
    current = render_openapi()
    if args.check:
        existing = output.read_text(encoding="utf-8") if output.is_file() else ""
        if existing.replace("\r\n", "\n") != current:
            print(
                f"{output} is out of date. Run: python -m investigator export-openapi",
                file=sys.stderr,
            )
            return 1
        print(f"{output} matches the API.")
        return 0
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(current, encoding="utf-8", newline="\n")
    print(f"Wrote {output}")
    return 0
