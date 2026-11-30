"""Serve the showreel on 127.0.0.1 and optionally open it in a browser.

    python demos/showreel/serve.py --open
    python demos/showreel/serve.py --port 0 --open      # any free port

The page is static HTML, CSS and JavaScript. On first launch this script downloads three.js
0.187.0 (MIT) from jsDelivr into vendor/ (git-ignored) and checks every file against a
pinned SHA-256, so later runs work offline. The page is served over HTTP only because
browsers refuse ES module imports from file://.
URL options: ?chapter=N jumps to a chapter (0 intro, 1-9, 10 end), ?auto starts autoplay.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import http.server
import sys
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
THREE_VERSION = "0.187.0"
CDN = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}/"
VENDOR: dict[str, tuple[str, str]] = {
    # local path under vendor/three: (package path, sha256)
    "three.module.js": ("build/three.module.js", "104f56145899722094556490d787aae0617cc2fc3382f31df02d724ea1aee341"),
    "three.core.js": ("build/three.core.js", "613e370f76638fdef83926642bf256dc9615684922de1ce1f63a8583e5d78578"),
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
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--open", action="store_true", help="open the showreel in the default browser")
    args = parser.parse_args()

    ensure_vendor()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), functools.partial(Handler, directory=str(ROOT)))
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"ramen robotics showreel: {url}  (Ctrl+C to stop)")
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
