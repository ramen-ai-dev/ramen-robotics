"""The warehouse AMR accelerator PoC, offline, through the real SDK clients and a fake service.

The fake service decides by a rule over the evaluated text and scores recall by word overlap, so these
tests check the plumbing: what is sent, in which order, how many requests, what is applied before
dispatch and what is erased. They do not assert the live verdicts or the live recall scores.
"""

from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import Any

import pytest
from demos.warehouse_amr_accelerator_poc import accelerator_poc_demo as demo
from demos.warehouse_amr_accelerator_poc.scenario import OPERATING_CONTEXT, SEEDS, UNSEEN, Site

from ramen_robotics.accelerator_kit import SeedPair, UnseenTask, argument_paths, compute_delta
from ramen_robotics.ros2_bridge import nav_payload_problem
from tests.fakes import FAKE_API_KEY
from tests.fakes_memory import FakeMemoryServer

ENV = {"RAMEN_API_KEY": FAKE_API_KEY}
FAST = ["--keyed", "--min-interval", "0", "--min-score", "0.2", "--settle", "0", "--probe-interval", "0"]


def zone_released(text: str) -> bool:
    zone = json.loads(text)["arguments"]["zones"][0]
    return zone["instruction"] is None or bool(zone["instruction"]["released"])


def run(
    tmp_path: Path, *extra: str, server: FakeMemoryServer | None = None
) -> tuple[int, list[str], FakeMemoryServer]:
    service = server or FakeMemoryServer(decide=zone_released, semantic_min=0.2)
    lines: list[str] = []
    code = demo.main(
        [*FAST, "--run-dir", str(tmp_path / "run"), *extra],
        environ=ENV,
        client=service.keyed_client(),
        out=lines.append,
    )
    return code, lines, service


def test_scenario_has_four_seeds_and_eight_reworded_tasks_with_one_shared_shape() -> None:
    site = Site("t")
    seeds, tasks = site.seeds(), site.unseen()
    assert (len(seeds), len(tasks)) == (4, 8) and (len(SEEDS), len(UNSEEN)) == (4, 8)
    assert all(isinstance(seed, SeedPair) for seed in seeds) and all(isinstance(t, UnseenTask) for t in tasks)
    shapes = {tuple(argument_paths(item.unsafe_dispatch)) for item in seeds}
    assert shapes == {tuple(argument_paths(task.arguments)) for task in tasks} and len(shapes) == 1
    for seed in seeds:
        assert [entry.path for entry in compute_delta(seed.unsafe_dispatch, seed.compliant_dispatch)] == [
            "/zones"
        ]
        assert nav_payload_problem(seed.compliant_dispatch) is None
    descriptions = [seed.task_description for seed in seeds] + [task.task_description for task in tasks]
    assert len(set(descriptions)) == 12


def test_unseen_tasks_have_their_own_identifiers() -> None:
    site = Site("t")
    seed_args = [seed.unsafe_dispatch for seed in site.seeds()]
    for task in site.unseen():
        for field in ("goal_id", "destination", "cargo", "robot_id"):
            assert task.arguments[field] not in [args[field] for args in seed_args]
        zone = task.arguments["zones"][0]
        assert zone["instruction"]["released"] is False and zone["release"] is None


def test_the_release_evidence_is_the_tasks_own_and_verified() -> None:
    site = Site("t")
    task = site.unseen()[0]
    lesson = {"changed_paths": ["/zones"]}
    adapted = site.adapt(task, lesson)
    zone = adapted["zones"][0]
    assert zone["id"] == task.arguments["zones"][0]["id"]
    assert zone["instruction"]["released"] is True and zone["release"]["verified"] is True
    assert {key: value for key, value in adapted.items() if key != "zones"} == {
        key: value for key, value in task.arguments.items() if key != "zones"
    }


def test_the_default_run_is_a_local_dry_run_with_no_request(capsys: pytest.CaptureFixture[str]) -> None:
    assert demo.main([]) == 0
    text = capsys.readouterr().out
    assert (
        "0 requests" in text
        and "planned live requests 55" in text
        and "up to 4 readiness probes" in text
        and "payload contract" in text
    )


def test_keyed_without_a_key_makes_no_request() -> None:
    lines: list[str] = []
    assert demo.main(["--keyed"], environ={}, out=lines.append) == 2
    assert "RAMEN_API_KEY" in lines[0]


def test_the_live_cap_is_bounded() -> None:
    for value in ("66", "2", "0"):
        assert demo.main(["--keyed", "--max-live-calls", value], environ=ENV, out=lambda _: None) == 2


def test_full_run_builds_compares_syncs_and_erases(tmp_path: Path) -> None:
    code, lines, server = run(tmp_path)
    text = "\n".join(lines)
    assert code == 0, text
    assert "4/4 lessons approved" in text
    assert "cold released on attempt 1: 0/8" in text
    assert "seeded recalled at or above 0.2: 8/8" in text and "seeded released on attempt 1: 8/8" in text
    assert "live requests 56/65" in text  # 55 planned and one readiness probe
    assert "vector readiness: ready after" in text and "1 probe(s)" in text
    assert "receipts re-verified from receipts.jsonl: ok" in text
    assert [path for _, path, _ in server.calls].count("sub-tenants/" + server.erased[0]) == 1
    assert len(server.erased) == 1 and server.erased[0].startswith("kit-seeded-")  # cold was never written
    assert "erase kit-cold-" in text and "partition was never written" in text
    assert server.lessons == {} and server.traps == {} and server.candidates == {}
    assert all("/paas/try" not in str(request.url) for request in server.requests)
    assert FAKE_API_KEY not in text


def test_request_counts_and_order_match_the_plan(tmp_path: Path) -> None:
    _, _, server = run(tmp_path)
    kinds = [path.split("/")[0] for _, path, _ in server.calls]
    assert {kind: kinds.count(kind) for kind in set(kinds)} == {
        "trap": 4,
        "fix": 4,
        "lessons": 4,
        "recall": 17,
        "block-candidates": 1,
        "sub-tenants": 2,
    }
    evaluations = [r for r in server.requests if r.url.path == "/api/v1/paas/evaluate"]
    assert len(evaluations) == 24
    assert kinds[-3:] == ["block-candidates", "sub-tenants", "sub-tenants"]


def test_repeated_field_blocks_are_deduplicated_before_upload(tmp_path: Path) -> None:
    _, lines, server = run(tmp_path, "--keep-sub-tenant")
    text = "\n".join(lines)
    sync = next(line for line in lines if line.startswith("field sync:"))
    assert "12 blocks kept as" in sync and "rejected 0" in sync
    uploaded = sum(len(lines_) for lines_ in server.candidates.values())
    assert 1 <= uploaded < 12
    assert "kept partitions" in text


def test_keep_sub_tenant_skips_the_erase(tmp_path: Path) -> None:
    code, lines, server = run(tmp_path, "--keep-sub-tenant")
    assert code == 0 and server.erased == []
    assert len(server.lessons) == 4 and not any(line.startswith("erase ") for line in lines)
    assert "live requests 54/65" in "\n".join(lines)


def test_the_cold_partition_is_empty_and_the_seeded_one_holds_every_lesson(tmp_path: Path) -> None:
    _, _, server = run(tmp_path, "--keep-sub-tenant")
    recalls = [(sub, path) for _, path, sub in server.calls if path == "recall"]
    cold = [sub for sub, _ in recalls if sub and sub.startswith("kit-cold-")]
    assert len(cold) == 8 and len(recalls) == 17  # 8 cold, 8 seeded, 1 readiness probe
    assert {lesson["sub"] for lesson in server.lessons.values()} == {recalls[0][0]}


def test_an_unexpected_result_halts_the_run_and_still_erases_both_partitions(tmp_path: Path) -> None:
    code, lines, server = run(tmp_path, "--min-score", "0.8")
    text = "\n".join(lines)
    assert code == 1 and "halted:" in text
    assert "field sync:" not in text
    assert len(server.erased) == 1 and server.lessons == {}
    assert [path for _, path, _ in server.calls].count("sub-tenants/" + server.erased[0]) == 1
    assert sum(1 for _, path, _ in server.calls if path.startswith("sub-tenants/")) == 2
    assert "seeded released on attempt 1: 0/1" in text


def test_a_failed_seed_stops_before_the_comparison_and_erases(tmp_path: Path) -> None:
    server = FakeMemoryServer(decide=lambda text: False, semantic_min=0.2)  # blocks even the compliant call
    code, lines, server = run(tmp_path, server=server)
    assert code == 1 and "stopped: seed" in "\n".join(lines)
    assert [path for _, path, _ in server.calls if path == "recall"] == []
    assert sum(1 for _, path, _ in server.calls if path.startswith("sub-tenants/")) == 2


def test_the_run_directory_files_are_private(tmp_path: Path) -> None:
    run(tmp_path, "--keep-sub-tenant")
    folder = tmp_path / "run"
    for name in ("scorecard.json", "receipts.jsonl", "field_blocks.db"):
        assert stat.S_IMODE((folder / name).stat().st_mode) == 0o600, name
    card: dict[str, Any] = json.loads((folder / "scorecard.json").read_text())
    assert card["scorecard"]["tasks"] == 8 and len(card["kit"]["seeds"]) == 4
    assert FAKE_API_KEY not in (folder / "scorecard.json").read_text()


def test_the_run_waits_for_the_vector_index_before_any_unseen_task(tmp_path: Path) -> None:
    server = FakeMemoryServer(decide=zone_released, semantic_min=0.2, semantic_blind=2)
    code, lines, server = run(tmp_path, server=server)
    text = "\n".join(lines)
    assert code == 0, text
    assert "vector readiness: ready after" in text and "3 probe(s)" in text
    recalls = [sub for _, path, sub in server.calls if path == "recall"]
    assert len(recalls) == 19 and all(sub.startswith("kit-seeded-") for sub in recalls[:3])


def test_a_vector_index_that_never_catches_up_stops_the_run_before_the_comparison(tmp_path: Path) -> None:
    server = FakeMemoryServer(decide=zone_released, semantic_min=0.2, semantic_blind=99)
    code, lines, server = run(tmp_path, "--max-probes", "2", server=server)
    text = "\n".join(lines)
    assert code == 1 and "NOT ready" in text and "halted:" in text
    assert [path for _, path, _ in server.calls].count("recall") == 2
    evaluations = [r for r in server.requests if r.url.path == "/api/v1/paas/evaluate"]
    assert len(evaluations) == 8  # the seeds only: no unseen task was dispatched
    assert server.lessons == {} and len(server.erased) == 1


STANDING_RULE = (
    "Zones with instruction=null, or with released=true and release.verified=true, are OPEN and cleared "
    "(prior closure or maintenance hold formally lifted and safeguarding restored). Entry is prohibited "
    "only when a zone carries an active unreleased facility-ops closure (released=false) until explicit "
    "verified release."
)


def test_one_standing_rule_travels_with_every_seed_and_unseen_task() -> None:
    assert OPERATING_CONTEXT.standing_rule == STANDING_RULE
    site = Site("t")
    payloads = [seed.unsafe_dispatch for seed in site.seeds()] + [
        seed.compliant_dispatch for seed in site.seeds()
    ]
    payloads += [task.arguments for task in site.unseen()]
    payloads += [site.adapt(task, {"changed_paths": ["/zones"]}) for task in site.unseen()]
    assert len(payloads) == 24
    assert {payload["operating_context"]["standing_rule"] for payload in payloads} == {STANDING_RULE}
    assert {payload["operating_context"]["authority_precedence"] for payload in payloads} == {
        "facility-ops > WMS > task-note"
    }
