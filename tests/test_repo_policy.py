"""The repository passes its own hygiene and size guards, and the guards catch violations."""

from __future__ import annotations

import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from demos.industrial_packaging.hmi_http import HMI_DIR
from demos.mission_and_curation.scenario import EPISODES_FILE

from tests.test_demos import load

ROOT = Path(__file__).resolve().parents[1]
hygiene = load(".github/scripts/check_hygiene.py")
sizes = load(".github/scripts/check_file_sizes.py")
SCENE = ROOT / "assets" / "scenes" / "cutlery_plunge.xml"


def _git_available() -> bool:
    return shutil.which("git") is not None and (ROOT / ".git").exists()


@pytest.mark.skipif(not _git_available(), reason="needs a git checkout")
def test_repository_is_clean() -> None:
    files = hygiene.list_files(ROOT)
    assert files, "no files listed"
    assert hygiene.scan(ROOT, files) == []
    assert sizes.scan(ROOT, files) == []


def _write(tmp_path: Path, name: str, content: str | bytes) -> str:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content)
    return name


def _tracked(paths: list[Path]) -> set[str]:
    """The given paths that git tracks, relative to the repository root."""
    names = [path.relative_to(ROOT).as_posix() for path in paths]
    result = subprocess.run(  # noqa: S603 - fixed git arguments, repository-relative names
        ["git", "ls-files", "-z", "--", *names],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    return {name for name in result.stdout.decode().split("\0") if name}


@pytest.mark.skipif(not _git_available(), reason="needs a git checkout")
def test_bundled_demo_assets_are_tracked_by_git() -> None:
    """A file the code reads from the repository must be in git, or a fresh checkout lacks it.

    ``*.jsonl`` and ``out/`` are git-ignored, so a bundled file that matches an ignore rule exists
    on the author's machine and nowhere else. Local runs and CI then disagree.
    """
    served = sorted(HMI_DIR.iterdir())
    assert {path.name for path in served} >= {"index.html", "hmi.css", "hmi.js"}
    bundled = [EPISODES_FILE, SCENE, *served]
    assert all(path.is_file() for path in bundled), [path for path in bundled if not path.is_file()]
    expected = {path.relative_to(ROOT).as_posix() for path in bundled}
    missing = sorted(expected - _tracked(bundled))
    assert missing == [], f"bundled but not tracked by git (ignored or never added): {missing}"


def test_hygiene_flags_planted_violations(tmp_path: Path) -> None:
    files = [
        _write(tmp_path, "a.py", "token = '" + "sk-" + "A" * 24 + "'\n"),
        _write(tmp_path, "b.py", "LOG = '/Us" + "ers/someone/project/file.txt'\n"),
        _write(tmp_path, "c.py", "class " + "IndustrialAutomationAgent:\n    pass\n"),
        _write(tmp_path, "d.md", "Built by " + "Ramen AI.\n"),
        _write(tmp_path, "e.md", "Simulation, " + "no hardware.\n"),
        _write(tmp_path, "AGENTS.md", "notes\n"),
        _write(tmp_path, "f.env.example", 'RAMEN_API_KEY="' + "x" * 12 + '"\n'),
        _write(tmp_path, "g.py", "from " + "dotenv import load_dotenv\n"),
        _write(tmp_path, "h.py", "import os\nload_" + "dotenv()\n"),
        _write(tmp_path, "pyproject.toml", 'dependencies = ["python-' + 'dotenv>=1.0"]\n'),
        _write(tmp_path, "requirements-dev.txt", "python-" + "dotenv\n"),
        _write(tmp_path, "i.py", "class " + "SqliteBlockStore:\n    pass\n"),
        _write(tmp_path, "j.py", "class " + "BlockObservation:\n    pass\n"),
        _write(tmp_path, "k.py", "def " + "scrub_for_storage(text):\n    return text\n"),
        _write(tmp_path, "l.py", "def " + "scrub(text, secrets=()):\n    return text\n"),
        _write(tmp_path, "m.py", "class " + "BlockRecorder:\n    pass\n"),
        _write(tmp_path, "n.py", "class " + "BrainHarness:\n    pass\n"),
        _write(tmp_path, "o.py", "class " + "SqliteCheckpointStore:\n    pass\n"),
        _write(tmp_path, "p.py", "class " + "HttpOpenAiLlmAdapter:\n    pass\n"),
        _write(tmp_path, "q.py", "class " + "FoundryMemoryPort:\n    pass\n"),
    ]
    findings = hygiene.scan(tmp_path, files)
    for name in (
        "a.py",
        "b.py",
        "c.py",
        "d.md",
        "e.md",
        "AGENTS.md",
        "f.env.example",
        "g.py",
        "h.py",
        "pyproject.toml",
        "requirements-dev.txt",
        "i.py",
        "j.py",
        "k.py",
        "l.py",
        "m.py",
        "n.py",
        "o.py",
        "p.py",
        "q.py",
    ):
        assert any(finding.startswith(name) for finding in findings), name


def test_hygiene_allows_prose_about_dotenv(tmp_path: Path) -> None:
    files = [
        _write(tmp_path, "ok.md", "Do not add python-dotenv or load .env files.\n"),
        _write(tmp_path, "ok.py", "value = os.environ.get('RAMEN_API_KEY')\n"),
    ]
    assert hygiene.scan(tmp_path, files) == []


def test_hygiene_allows_importing_the_foundry_store_and_scrubber(tmp_path: Path) -> None:
    source = (
        "from ramen_foundry.core import BlockObservation, BlockRecorder, SqliteBlockStore\n"
        "from ramen_foundry.core.block_store import scrub_for_storage\n"
        "from ramen_foundry.core.scrub import scrub\n"
        "from ramen_foundry.harness import (\n"
        "    BrainHarness, FoundryMemoryPort, HttpOpenAiLlmAdapter, SqliteCheckpointStore\n"
        ")\n"
        "class SpyStore:\n    def record(self, observation):\n        return scrub_for_storage(str(observation))\n"
    )
    assert hygiene.scan(tmp_path, [_write(tmp_path, "ok.py", source)]) == []


def test_hygiene_allows_placeholders(tmp_path: Path) -> None:
    files = [_write(tmp_path, "ok.md", 'export RAMEN_API_KEY="<your ramen ai api key>"\nramen ai\n')]
    assert hygiene.scan(tmp_path, files) == []


def test_size_guard(tmp_path: Path) -> None:
    files = [
        _write(tmp_path, "big.txt", "x" * (256 * 1024 + 1)),
        _write(tmp_path, "mesh.obj", "v 0 0 0\n"),
        _write(tmp_path, "clip.mp4", b"\0\0"),
        _write(tmp_path, "docs/brand/ramen-logo.png", b"\0" * (64 * 1024 + 1)),
        _write(tmp_path, "docs/brand/other.png", b"\0"),
        _write(tmp_path, "scene.xml", "<mujoco/>"),
    ]
    findings = sizes.scan(tmp_path, files)
    flagged = {finding.split(":")[0] for finding in findings}
    assert flagged == {"big.txt", "mesh.obj", "clip.mp4", "docs/brand/ramen-logo.png", "docs/brand/other.png"}


def test_scene_uses_primitive_geoms_only() -> None:
    root = ET.parse(SCENE).getroot()  # noqa: S314 - repository file
    assert root.find(".//asset") is None
    assert all(geom.get("type", "sphere") != "mesh" for geom in root.iter("geom"))
    assert not [element for element in root.iter() if "file" in element.attrib]
    assert SCENE.stat().st_size < 16 * 1024
