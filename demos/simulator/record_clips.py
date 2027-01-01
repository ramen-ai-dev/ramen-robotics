"""Optional local headed-Chromium video clip recorder for the 3D governance simulator.

Requires a local Playwright install (never added to core pyproject.toml or CI):
    pip install playwright && playwright install chromium

Example:
    python demos/simulator/record_clips.py --mode local --scenarios workcell,amr_zone --clip-type pair
"""

from __future__ import annotations

import argparse
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from collections.abc import Sequence
from pathlib import Path

try:
    from demos.simulator.console_service import ConsoleService
    from demos.simulator.http_app import BIND_HOST, DIST_DIR, SimulatorApp, make_server
    from demos.simulator.scenarios.base import Mode
    from demos.simulator.session import DEFAULT_RUN_ROOT, SimulatorSession, mode_environment
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from console_service import ConsoleService  # type: ignore[no-redef]
    from http_app import BIND_HOST, DIST_DIR, SimulatorApp, make_server  # type: ignore[no-redef]
    from scenarios.base import Mode  # type: ignore[no-redef]
    from session import DEFAULT_RUN_ROOT, SimulatorSession, mode_environment  # type: ignore[no-redef]

DEFAULT_OUT_DIR = Path("out") / "clips"
DEFAULT_SCENARIOS = ("workcell", "amr_zone")


def parse_arguments(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Record 60 FPS GPU WebGL simulator clips via headed Chromium into gitignored out/clips/."
    )
    parser.add_argument("--mode", choices=("local", "trial", "keyed"), default="local")
    parser.add_argument(
        "--scenarios",
        default=",".join(DEFAULT_SCENARIOS),
        help="Comma-separated scenario ids (e.g. workcell,amr_zone,vla_manipulation)",
    )
    parser.add_argument("--clip-type", choices=("pair", "full"), default="pair")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_ROOT)
    parser.add_argument("--timeout-s", type=float, default=180.0)
    parser.add_argument("--no-mp4", action="store_true", help="Skip optional ffmpeg .mp4 conversion")
    return parser.parse_args(argv)


def _find_ffmpeg() -> str | None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return ffmpeg
    try:
        import imageio_ffmpeg

        exe = str(imageio_ffmpeg.get_ffmpeg_exe())
        return exe if Path(exe).is_file() else None
    except Exception:
        return None


def _convert_mp4(webm_path: Path) -> Path | None:
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        return None
    mp4_path = webm_path.with_suffix(".mp4")
    subprocess.run(  # noqa: S603
        [ffmpeg, "-y", "-i", str(webm_path), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4_path)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return mp4_path


_SAFE_SLUG = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _parse_targets(raw: str) -> list[tuple[str, str | None]]:
    targets: list[tuple[str, str | None]] = []
    for entry in raw.split(","):
        cleaned = entry.strip()
        if not cleaned:
            continue
        if ":" in cleaned:
            sid, cid = cleaned.split(":", 1)
            sid_c, cid_c = sid.strip(), cid.strip() or None
            if not _SAFE_SLUG.match(sid_c) or (cid_c is not None and not _SAFE_SLUG.match(cid_c)):
                raise ValueError(f"invalid scenario target: {cleaned!r}")
            targets.append((sid_c, cid_c))
        else:
            if not _SAFE_SLUG.match(cleaned):
                raise ValueError(f"invalid scenario target: {cleaned!r}")
            targets.append((cleaned, None))
    return targets


def _record_in_browser(
    url: str,
    targets: Sequence[tuple[str, str | None]],
    titles_by_id: dict[str, str],
    *,
    clip_type: str,
    out_dir: Path,
    timeout_ms: int,
    convert_mp4: bool,
) -> list[Path]:
    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError as error:
        raise RuntimeError(
            "playwright is optional and not installed; run `pip install playwright && playwright install chromium`"
        ) from error

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    menu_label = "Record Pair" if clip_type == "pair" else "Record Full Scenario"

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page = context.new_page()
        page.goto(url, wait_until="networkidle")
        page.wait_for_selector(".canvas-layer canvas", timeout=30_000)

        for sid, case_id in targets:
            title = titles_by_id.get(sid, sid)
            page.locator("button.picker-trigger").dispatch_event("click")
            page.locator("div.picker-menu button[role='option']").filter(has_text=title).first.dispatch_event(
                "click"
            )
            page.wait_for_timeout(900)
            if case_id:
                num = case_id.replace("case-", "").zfill(2)
                page.locator("button.case-item").filter(
                    has=page.locator("span.case-item-num", has_text=num)
                ).first.dispatch_event("click")
                page.wait_for_timeout(700)
            page.get_by_role("button", name="Record ▾").dispatch_event("click")
            with page.expect_download(timeout=timeout_ms) as dl_info:
                page.locator("div.picker-menu button.picker-option").filter(
                    has_text=menu_label
                ).first.dispatch_event("click")
                confirm = page.get_by_role("button", name="Confirm", exact=True)
                if confirm.count() > 0 and confirm.is_visible():
                    confirm.dispatch_event("click")
            download = dl_info.value
            suffix = f"{sid}-{case_id}" if case_id else sid
            safe_name = Path(download.suggested_filename).name
            target = out_dir / f"{suffix}-{clip_type}-{safe_name}"
            download.save_as(str(target))
            saved.append(target)
            if convert_mp4:
                mp4 = _convert_mp4(target)
                if mp4 is not None:
                    saved.append(mp4)
            page.wait_for_timeout(600)
        browser.close()
    return saved


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_arguments(argv)
    if not (DIST_DIR / "index.html").is_file():
        print("ramen clip recorder: run `npm run build` in demos/simulator/frontend/ first", file=sys.stderr)
        return 2
    mode: Mode = args.mode
    targets = _parse_targets(args.scenarios)
    if not targets:
        print("ramen clip recorder: --scenarios must list at least one scenario id", file=sys.stderr)
        return 2

    env = mode_environment(mode, os.environ)
    sim = SimulatorSession(
        mode,
        environ=env,
        run_root=args.run_dir,
        block_store_path=args.run_dir / "blocks.sqlite3",
    )
    titles_by_id = {
        str(item["scenario_id"]): str(item["title"]) for item in sim.session_view().get("scenarios", [])
    }
    try:
        app = SimulatorApp(sim, token=secrets.token_urlsafe(32), console=ConsoleService(sim))
        srv = make_server(app, 0)
        thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.25}, daemon=True)
        thread.start()
        url = f"http://{BIND_HOST}:{app.port}/"
        try:
            paths = _record_in_browser(
                url,
                targets,
                titles_by_id,
                clip_type=args.clip_type,
                out_dir=args.out_dir,
                timeout_ms=int(args.timeout_s * 1000),
                convert_mp4=not args.no_mp4,
            )
        except RuntimeError as error:
            print(f"ramen clip recorder: {error}", file=sys.stderr)
            return 2
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=5.0)
    finally:
        sim.close()

    for path in paths:
        print(f"saved {path}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
