"""Serve the showreel on 127.0.0.1 and make its ramen ai calls.

    .venv/bin/python demos/showreel/serve.py --open          # live calls with RAMEN_API_KEY
    .venv/bin/python demos/showreel/serve.py --trial --open  # live calls on the keyless trial
    .venv/bin/python demos/showreel/serve.py --record        # refresh recorded.json, then exit
    .venv/bin/python demos/showreel/serve.py --record knife  # refresh only the named chapters
    python3 demos/showreel/serve.py --offline --open         # recorded responses only

Each chapter sends one real governed tool call (payloads.json) through POST /api/evaluate.
The API key stays in this process. When a live call fails, or there is no key, the page
shows the recorded response for that chapter (recorded.json, real responses saved with
--record) and labels it "recorded".

On first launch this script downloads three.js 0.187.0 (MIT) from jsDelivr into vendor/
(git-ignored) and checks every file against a pinned SHA-256.
URL options: ?section=how|packaging|planner jumps to a section, ?chapter=<id> to a chapter,
?auto starts autoplay, ?recorded skips live calls.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import hashlib
import http.server
import json
import sys
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, ClassVar

ROOT = Path(__file__).resolve().parent
THREE_VERSION = "0.187.0"
CDN = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}/"
VENDOR: dict[str, tuple[str, str]] = {
    # local path under vendor/three: (package path, sha256)
    "three.module.js": (
        "build/three.module.js",
        "104f56145899722094556490d787aae0617cc2fc3382f31df02d724ea1aee341",
    ),
    "three.core.js": (
        "build/three.core.js",
        "613e370f76638fdef83926642bf256dc9615684922de1ce1f63a8583e5d78578",
    ),
    "addons/RoomEnvironment.js": (
        "examples/jsm/environments/RoomEnvironment.js",
        "55f466192cc84298755a424c5e040345006b2ee1455589b3b54126c2ea4123f4",
    ),
    "addons/RoundedBoxGeometry.js": (
        "examples/jsm/geometries/RoundedBoxGeometry.js",
        "c5feab96123858ed8823c889b238dc8734adab7e760e3cfd21e7f3f2f3e348e3",
    ),
    "LICENSE": ("LICENSE", "8b378ebe60e2fe500158cb0ac71cb5e8b7d92953c2abcc63a0eb90499653b5bc"),
}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ensure_vendor() -> None:
    """Downloads any missing or altered three.js file and verifies its hash."""
    for local, (remote, digest) in VENDOR.items():
        path = ROOT / "vendor" / "three" / local
        if path.exists() and _sha256(path.read_bytes()) == digest:
            continue
        print(f"fetching three.js {THREE_VERSION}: {remote}")
        with urllib.request.urlopen(CDN + remote, timeout=30) as response:  # noqa: S310 - fixed https URL
            data = response.read()
        if _sha256(data) != digest:
            sys.exit(f"{remote}: SHA-256 mismatch, refusing to serve it")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map: ClassVar[dict[str, str]] = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
    }
    evaluator: ClassVar[Any] = None  # live.Evaluator when live calls are on
    status: ClassVar[dict[str, object]] = {"live": False, "mode": "offline"}

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, code: int, body: object) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path.split("?")[0] == "/api/status":
            self._json(200, self.status)
        else:
            super().do_GET()

    def do_POST(self) -> None:
        if self.path != "/api/evaluate":
            self._json(404, {"ok": False, "error": "not found"})
            return
        try:
            length = min(int(self.headers.get("Content-Length") or 0), 4096)
            name = json.loads(self.rfile.read(length) or b"{}").get("id")
        except (ValueError, AttributeError):
            self._json(400, {"ok": False, "error": "bad request"})
            return
        if self.evaluator is None:
            self._json(503, {"ok": False, "error": "live calls are off"})
            return
        try:
            self._json(200, {"ok": True, "result": self.evaluator.evaluate(name)})
        except KeyError:
            self._json(404, {"ok": False, "error": "unknown chapter"})
        except Exception as error:
            self._json(502, {"ok": False, "error": str(error)})

    def log_message(self, format: str, *args: object) -> None:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--open", action="store_true", help="open the showreel in the default browser")
    parser.add_argument(
        "--trial", action="store_true", help="with no RAMEN_API_KEY, use the keyless public trial"
    )
    parser.add_argument("--offline", action="store_true", help="no live calls; show recorded responses")
    parser.add_argument(
        "--record",
        nargs="*",
        metavar="CHAPTER",
        help="call ramen ai for every chapter (or only the named ones), save recorded.json, exit",
    )
    args = parser.parse_args()

    if not args.offline:
        try:
            import live  # needs the repository environment
        except ImportError as error:
            if args.record is not None:
                sys.exit(f"--record needs the repository environment (.venv): {error}")
            print(f"live calls off ({error}); run with .venv/bin/python for live calls")
        else:
            live.check_payloads()
            evaluator = live.Evaluator(trial=args.trial)
            if args.record is not None:
                if not evaluator.live:
                    sys.exit("--record needs RAMEN_API_KEY (shell or .env) or --trial")
                evaluator.record(ROOT / "recorded.json", args.record or None)
                return
            if evaluator.live:
                Handler.evaluator = evaluator
                Handler.status = {"live": True, "mode": evaluator.mode}
            print(
                f"ramen ai: {evaluator.mode} mode" + ("" if evaluator.live else " (recorded responses only)")
            )

    ensure_vendor()
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", args.port), functools.partial(Handler, directory=str(ROOT))
    )
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"ramen robotics showreel: {url}  (Ctrl+C to stop)")
    if args.open:
        webbrowser.open(url)
    with contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()


if __name__ == "__main__":
    main()
