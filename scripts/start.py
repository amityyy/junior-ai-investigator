"""One-command local start for reviewers: set up, load the saved AI assessments, serve, open.

Run from the repository root with Python 3.11+ (standard library only):

    python scripts/start.py              # set up if needed, then serve http://127.0.0.1:8000
    python scripts/start.py --set-key    # save an OpenAI key to .env with a hidden prompt

Every setup step is skipped when its inputs have not changed, so later runs start in seconds.
The OpenAI key is read from the environment or the git-ignored .env file, passed only to the
backend process, and never printed.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import venv
import webbrowser
from collections.abc import Iterable, Mapping
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
VENV = REPO / ".venv"
FRONTEND = REPO / "frontend"
LOCAL = REPO / ".local"
STAMPS = LOCAL / "setup"
ENV_FILE = REPO / ".env"
DEFAULT_MODEL = "gpt-5.4-mini-2026-03-17"
DEFAULT_PORT = 8000
MIN_PYTHON = (3, 11)
READY_TIMEOUT_S = 90
KEY_NAME = "OPENAI_API_KEY"
MODEL_NAME = "OPENAI_MODEL"


class StartError(Exception):
    """A problem the user can fix; printed without a traceback."""


# ---------------------------------------------------------------------------- .env and the key


def parse_env_file(text: str) -> dict[str, str]:
    """Read KEY=VALUE lines. Blank lines, comments and empty values are ignored."""
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.removeprefix("export ").partition("=")
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name and value:
            values[name] = value
    return values


def write_env_values(path: Path, updates: Mapping[str, str]) -> None:
    """Set the given names in a .env file, keeping every other line as it was."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    pending = dict(updates)
    for i, raw in enumerate(lines):
        name = raw.strip().removeprefix("export ").partition("=")[0].strip()
        if name in pending and not raw.lstrip().startswith("#"):
            lines[i] = f"{name}={pending.pop(name)}"
    lines += [f"{name}={value}" for name, value in pending.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if os.name != "nt":
        path.chmod(0o600)


def server_env(
    environ: Mapping[str, str], dotenv: Mapping[str, str], *, use_key: bool
) -> tuple[dict[str, str], str | None]:
    """Build the backend's environment; shell variables win over .env. Also returns where the
    key came from, or None when live AI stays off."""
    env = {**dotenv, **{name: value for name, value in environ.items() if value.strip()}}
    source = None
    if environ.get(KEY_NAME, "").strip():
        source = "environment variable"
    elif dotenv.get(KEY_NAME):
        source = ".env file"
    if not use_key or source is None:
        env.pop(KEY_NAME, None)
        return env, None
    env.setdefault(MODEL_NAME, DEFAULT_MODEL)
    return env, source


def check_key(env: Mapping[str, str]) -> tuple[bool, str]:
    """Ask the provider whether this key can use the model: (usable, explanation).
    An unreachable provider counts as usable so an offline check never blocks a working key."""
    base = env.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    request = urllib.request.Request(
        f"{base}/models/{env[MODEL_NAME]}",
        headers={"Authorization": f"Bearer {env[KEY_NAME]}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15):
            return True, "key verified"
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return False, "OpenAI rejected the key (401)"
        if exc.code in (403, 404):
            return False, f"this key cannot use model {env[MODEL_NAME]} ({exc.code})"
        if exc.code == 429:
            return True, "key accepted, but OpenAI reports a rate or quota limit (429)"
        return True, f"could not verify the key (HTTP {exc.code}); trying it anyway"
    except (urllib.error.URLError, TimeoutError, OSError):
        return True, "could not reach OpenAI to verify the key; trying it anyway"


def set_key() -> int:
    if not sys.stdin.isatty():
        raise StartError(
            "--set-key needs an interactive terminal. Run it yourself in a terminal, or copy "
            ".env.example to .env and fill in OPENAI_API_KEY."
        )
    print("The key is saved only to .env in this folder (git-ignored) and is never printed.")
    key = getpass.getpass("OpenAI API key (input hidden): ").strip()
    if not key or any(ch.isspace() for ch in key):
        raise StartError("No key saved: the key was empty or contained spaces.")
    model = input(f"Model [{DEFAULT_MODEL}]: ").strip() or DEFAULT_MODEL
    usable, detail = check_key({KEY_NAME: key, MODEL_NAME: model})
    print(f"Check: {detail}.")
    if not usable and input("Save it anyway? [y/N]: ").strip().lower() != "y":
        print("Nothing saved.")
        return 1
    write_env_values(ENV_FILE, {KEY_NAME: key, MODEL_NAME: model})
    print("Saved to .env. Start the app with: python scripts/start.py")
    return 0


# ------------------------------------------------------------------------------- prerequisites


def node_version_ok(version: str) -> bool:
    """Match frontend/package.json engines: ^22.12.0 || ^24.0.0 || >=26.0.0."""
    match = re.match(r"v?(\d+)\.(\d+)", version.strip())
    if not match:
        return False
    major, minor = int(match[1]), int(match[2])
    return (major == 22 and minor >= 12) or major == 24 or major >= 26


def require_tools() -> str:
    """Check Python, Node.js and npm before changing anything. Returns the npm executable."""
    if sys.version_info < MIN_PYTHON:
        raise StartError(
            f"Python 3.11+ is needed; this is {sys.version.split()[0]}. "
            "Install it from https://www.python.org/downloads/."
        )
    npm = shutil.which("npm")
    node = shutil.which("node")
    if not node or not npm:
        raise StartError(
            "Node.js 22.12+, 24 or 26 with npm is needed to build the UI. "
            "Install it from https://nodejs.org/."
        )
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
    if not node_version_ok(version):
        raise StartError(
            f"Node.js {version.strip()} is not supported; use 22.12+, 24 or 26 "
            "(https://nodejs.org/)."
        )
    return npm


# ----------------------------------------------------------------------------------- setup


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def fingerprint(paths: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(REPO).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def frontend_sources() -> list[Path]:
    skip = {"node_modules", "dist"}
    return [
        path
        for path in FRONTEND.rglob("*")
        if path.is_file()
        and not skip.intersection(path.relative_to(FRONTEND).parts)
        and path.name != "schema.gen.ts"
    ]


def run_step(title: str, stamp: str, inputs: str, command: list[str], *, force: bool) -> None:
    """Run a setup command unless its inputs match the last successful run."""
    stamp_path = STAMPS / stamp
    if not force and stamp_path.exists() and stamp_path.read_text() == inputs:
        print(f"  [ok] {title} (up to date)")
        return
    print(f"  [..] {title}", flush=True)
    if subprocess.run(command, cwd=REPO).returncode != 0:
        raise StartError(f"{title} failed; see the output above.")
    STAMPS.mkdir(parents=True, exist_ok=True)
    stamp_path.write_text(inputs)
    print(f"  [ok] {title}")


def create_venv() -> Path:
    python = venv_python()
    if not python.exists():
        print("  [..] Creating .venv", flush=True)
        try:
            venv.EnvBuilder(with_pip=True).create(VENV)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise StartError(
                f"Could not create .venv ({exc}). On Debian or Ubuntu, install python3-venv."
            ) from exc
    check = subprocess.run(
        [str(python), "-c", "import sys; print(sys.version_info >= (3, 11))"],
        capture_output=True,
        text=True,
    )
    if check.stdout.strip() != "True":
        raise StartError(".venv uses Python older than 3.11. Delete .venv and run again.")
    return python


def setup(npm: str) -> Path:
    print("Setting up (the first run takes a few minutes; later runs skip finished steps):")
    python = create_venv()
    pip = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-q"]
    run_step(
        "Python packages",
        "python",
        fingerprint([REPO / "requirements.txt", REPO / "pyproject.toml"]),
        [*pip, "-r", "requirements.txt"],
        force=False,
    )
    run_step(
        "Frontend packages",
        "npm",
        fingerprint([FRONTEND / "package-lock.json"]),
        [npm, "--prefix", str(FRONTEND), "ci", "--no-audit", "--no-fund"],
        force=not (FRONTEND / "node_modules").exists(),
    )
    run_step(
        "Frontend build",
        "build",
        fingerprint([*frontend_sources(), REPO / "contracts" / "openapi.json"]),
        [npm, "--prefix", str(FRONTEND), "run", "build"],
        force=not (FRONTEND / "dist" / "index.html").exists(),
    )
    return python


def load_assessments(python: Path, env: Mapping[str, str]) -> None:
    """Load the committed replay only when no batch is loaded, so a restart keeps the
    investigator's reassessments, verdicts and notes."""
    probe = (
        "from investigator.config import Settings\n"
        "from investigator.storage.sqlite import migrate\n"
        "from investigator.assessments.store import AssessmentStore\n"
        "s = Settings.from_env(); migrate(s.sqlite_path)\n"
        "print('loaded' if AssessmentStore(s.sqlite_path).current_batch() else 'empty')\n"
    )
    result = subprocess.run(
        [str(python), "-c", probe], cwd=REPO, env=dict(env), capture_output=True, text=True
    )
    if result.returncode != 0:
        raise StartError(f"Could not open the local database:\n{result.stderr.strip()}")
    if result.stdout.strip() == "loaded":
        print("  [ok] Saved AI assessments (already loaded; earlier review work is kept)")
        return
    print("  [..] Loading the 50 saved AI assessments", flush=True)
    command = [str(python), "-m", "investigator", "load-replay"]
    if subprocess.run(command, cwd=REPO, env=dict(env)).returncode != 0:
        raise StartError("Loading the saved assessments failed; see the output above.")


def reset_demo(env: Mapping[str, str]) -> None:
    """Delete local review state so the next load starts from the saved assessments."""
    targets = [
        Path(env.get("INVESTIGATOR_SQLITE_PATH") or LOCAL / "investigator.sqlite3"),
        Path(env.get("INVESTIGATOR_DOCUMENTS_DIR") or LOCAL / "documents"),
    ]
    for target in targets:
        path = (REPO / target).resolve()
        if not path.is_relative_to(LOCAL.resolve()):
            raise StartError(f"Refusing to delete {path}: --reset-demo only clears .local/.")
        for item in [path, *(path.with_name(path.name + s) for s in ("-wal", "-shm"))]:
            if item.is_dir():
                shutil.rmtree(item)
            elif item.exists():
                item.unlink()
    print("  [ok] Cleared local review state and uploads")


# ----------------------------------------------------------------------------------- serve


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0


def choose_port(requested: int | None) -> int:
    if requested is not None:
        if not port_free(requested):
            raise StartError(f"Port {requested} is in use. Stop that process or pick another.")
        return requested
    for port in range(DEFAULT_PORT, DEFAULT_PORT + 20):
        if port_free(port):
            if port != DEFAULT_PORT:
                print(f"  Port {DEFAULT_PORT} is in use; using {port}.")
            return port
    raise StartError(f"Ports {DEFAULT_PORT}-{DEFAULT_PORT + 19} are all in use.")


def get_json(url: str) -> dict[str, object] | None:
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            data = json.load(response)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# Runs uvicorn and exits when the launcher's stdin pipe closes, so ending the launcher in any way
# (Ctrl+C, a killed background job, a crash) also stops the server instead of orphaning it.
SERVER = (
    "import os, sys, threading, uvicorn\n"
    "threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()\n"
    "uvicorn.run('investigator.api:app', host='127.0.0.1', port=int(sys.argv[1]),"
    " access_log=False)\n"
)


def serve(python: Path, env: Mapping[str, str], port: int, *, open_browser: bool) -> int:
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(
        [str(python), "-c", SERVER, str(port)], cwd=REPO, env=dict(env), stdin=subprocess.PIPE
    )
    try:
        deadline = time.monotonic() + READY_TIMEOUT_S
        while get_json(f"{url}/api/health") != {"status": "ok"}:
            if server.poll() is not None:
                raise StartError("The backend stopped during startup; see the output above.")
            if time.monotonic() > deadline:
                raise StartError(f"The backend did not answer {url}/api/health in time.")
            time.sleep(0.5)
        live = (get_json(f"{url}/api/runtime") or {}).get("live_ai")
        if isinstance(live, dict) and live.get("enabled") is True:
            mode = f"on ({live.get('model')})"
        else:
            mode = "off (browsing, review and the saved AI assessments still work)"
        print(f"\nLive AI: {mode}")
        print(f"READY {url}  (API docs: {url}/api/docs). Press Ctrl+C to stop.\n", flush=True)
        if open_browser:
            webbrowser.open(url)
        return server.wait()
    except KeyboardInterrupt:
        print("\nStopping.")
        return 0
    finally:
        if server.poll() is None:
            if server.stdin is not None:
                with contextlib.suppress(OSError):
                    server.stdin.close()
            with contextlib.suppress(subprocess.TimeoutExpired):
                server.wait(timeout=10)
            if server.poll() is None:
                server.kill()


# ------------------------------------------------------------------------------------ main


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Set up and start the Junior AI Investigator at http://127.0.0.1:8000."
    )
    parser.add_argument("--port", type=int, help="port to serve on (default: first free 8000+)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    parser.add_argument("--no-key", action="store_true", help="start with live AI off")
    parser.add_argument(
        "--set-key", action="store_true", help="save an OpenAI key to .env (hidden), then exit"
    )
    parser.add_argument(
        "--setup-only", action="store_true", help="install, build and load data, then exit"
    )
    parser.add_argument(
        "--reset-demo",
        action="store_true",
        help="delete local review state and uploads, then reload the saved assessments",
    )
    return parser.parse_args(argv)


def live_ai_check(env: dict[str, str], key_source: str | None, *, no_key: bool) -> str:
    """Verify the key once; drop it from the backend's environment if it cannot work."""
    if key_source is None:
        return "off: " + ("--no-key" if no_key else "no OPENAI_API_KEY set")
    usable, detail = check_key(env)
    if usable:
        return f"on: key from {key_source}, {detail}"
    env.pop(KEY_NAME)
    return f"off: key from {key_source}, {detail}. Fix it with: python scripts/start.py --set-key"


def main(argv: list[str] | None = None) -> int:
    # Keep this script's lines in order with the child processes' output when piped.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(line_buffering=True)
    args = parse_args(argv)
    try:
        if args.set_key:
            return set_key()
        npm = require_tools()
        dotenv = parse_env_file(ENV_FILE.read_text(encoding="utf-8")) if ENV_FILE.exists() else {}
        env, key_source = server_env(os.environ, dotenv, use_key=not args.no_key)
        live = live_ai_check(env, key_source, no_key=args.no_key)
        python = setup(npm)
        if args.reset_demo:
            reset_demo(env)
        load_assessments(python, env)
        print(f"  Live AI {live}")
        if args.setup_only:
            print("\nSetup complete. Start the app with: python scripts/start.py")
            return 0
        return serve(python, env, choose_port(args.port), open_browser=not args.no_browser)
    except StartError as exc:
        print(f"\nCannot start: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
