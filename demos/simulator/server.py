"""CLI launcher for the ramen robotics 3D governance simulator on 127.0.0.1.

python demos/simulator/server.py --local
python demos/simulator/server.py --trial
RAMEN_API_KEY=... python demos/simulator/server.py --keyed
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
import threading
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ramen_robotics.gate import GateConfigError

try:
    from demos.simulator.console_service import ConsoleService
    from demos.simulator.http_app import (
        BIND_HOST,
        DIST_DIR,
        MAX_BODY_BYTES,
        TOKEN_PLACEHOLDER,
        SimulatorApp,
        SimulatorServer,
        make_handler,
        make_server,
    )
    from demos.simulator.scenarios.base import DEFAULT_BUNDLE_ID, Mode
    from demos.simulator.session import (
        API_KEY_ENV,
        DEFAULT_RUN_ROOT,
        ModeError,
        SimulatorSession,
        mode_environment,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from console_service import ConsoleService  # type: ignore[no-redef]
    from http_app import (  # type: ignore[no-redef]
        BIND_HOST,
        DIST_DIR,
        MAX_BODY_BYTES,
        TOKEN_PLACEHOLDER,
        SimulatorApp,
        SimulatorServer,
        make_handler,
        make_server,
    )
    from scenarios.base import DEFAULT_BUNDLE_ID, Mode  # type: ignore[no-redef]
    from session import (  # type: ignore[no-redef]
        API_KEY_ENV,
        DEFAULT_RUN_ROOT,
        ModeError,
        SimulatorSession,
        mode_environment,
    )

DEFAULT_PORT = 8780
__all__ = [
    "BIND_HOST",
    "DEFAULT_PORT",
    "DIST_DIR",
    "MAX_BODY_BYTES",
    "TOKEN_PLACEHOLDER",
    "SimulatorApp",
    "SimulatorServer",
    "main",
    "make_handler",
    "make_server",
    "parse_arguments",
]


def _parse_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("--port must be an integer from 0 to 65535") from error
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("--port must be an integer from 0 to 65535")
    return port


def parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ramen robotics 3D governance simulator bridge, bound to 127.0.0.1 only"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--local", dest="mode", action="store_const", const="local", help="offline local checks"
    )
    modes.add_argument(
        "--trial", dest="mode", action="store_const", const="trial", help="keyless public trial"
    )
    modes.add_argument("--keyed", dest="mode", action="store_const", const="keyed", help="use RAMEN_API_KEY")
    parser.set_defaults(mode="local")
    parser.add_argument(
        "--port", type=_parse_port, default=DEFAULT_PORT, help="loopback port (0 = ephemeral)"
    )
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_ROOT, help="audit/journal run directory")
    parser.add_argument("--block-store", type=Path, default=None, help="optional SQLite block store path")
    parser.add_argument(
        "--nav-bundle-id",
        default=DEFAULT_BUNDLE_ID,
        help=f"policy bundle for Scene 2 nav gate (default {DEFAULT_BUNDLE_ID})",
    )
    parser.add_argument(
        "--mission-bundle-id",
        default=DEFAULT_BUNDLE_ID,
        help=f"policy bundle for Scenes 4, 7, and 8 mission gates (default {DEFAULT_BUNDLE_ID})",
    )
    parser.add_argument("--allow-trial-dossier", action="store_true", help="allow trial dossier export")
    parser.add_argument(
        "--llm-base-url",
        default="http://127.0.0.1:1234/v1",
        help="OpenAI-compatible base URL for --keyed System 2 traces",
    )
    parser.add_argument(
        "--llm-model",
        default="local-model",
        help="Model identifier for --keyed System 2 traces",
    )
    parser.add_argument(
        "--llm-api-key-env",
        default=None,
        help="Optional env var name holding the LLM bearer token (never reads .env)",
    )
    parser.add_argument("--open", action="store_true", help="open browser on launch")
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    client: Any = None,
    gate_options: Mapping[str, Any] | None = None,
    serve: Callable[[SimulatorServer], None] | None = None,
    dist_dir: Path = DIST_DIR,
) -> int:
    args = parse_arguments(argv)
    source = os.environ if environ is None else environ
    mode: Mode = args.mode
    try:
        env = mode_environment(mode, source)
        block_store_path = (
            args.block_store if args.block_store is not None else args.run_dir / "blocks.sqlite3"
        )
        sim = SimulatorSession(
            mode,
            environ=env,
            run_root=args.run_dir,
            client=client,
            gate_options=gate_options,
            block_store_path=block_store_path,
            nav_bundle_id=args.nav_bundle_id,
            mission_bundle_id=args.mission_bundle_id,
            allow_trial_dossier=args.allow_trial_dossier,
        )
    except (ModeError, GateConfigError) as error:
        print(f"ramen simulator: {error}", file=sys.stderr)
        return 2
    try:
        console = ConsoleService(
            sim,
            llm_base_url=args.llm_base_url,
            llm_model=args.llm_model,
            llm_api_key_env=args.llm_api_key_env,
        )
        app = SimulatorApp(sim, token=secrets.token_urlsafe(32), dist_dir=dist_dir, console=console)
        try:
            srv = make_server(app, args.port)
        except OSError as error:
            print(
                f"ramen simulator: could not bind {BIND_HOST}:{args.port} ({error.strerror})", file=sys.stderr
            )
            return 1
        url = f"http://{BIND_HOST}:{app.port}/"
        print("ramen robotics 3D governance simulator")
        print(sim.mode_line())
        if mode != "keyed" and source.get(API_KEY_ENV, "").strip():
            print(f"{API_KEY_ENV} is set and ignored in --{mode} mode; pass --keyed to use it")
        print(f"Open {url}  (Ctrl+C to stop)", flush=True)
        if args.open:
            threading.Timer(0.5, webbrowser.open, args=(url,)).start()
        try:
            (serve or (lambda s: s.serve_forever(poll_interval=0.5)))(srv)
        except KeyboardInterrupt:
            print("\nramen simulator stopped")
        finally:
            srv.server_close()
    finally:
        sim.close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
