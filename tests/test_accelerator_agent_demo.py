"""--agent-mode llm, offline: a scripted planner or an HTTPS planner on httpx.MockTransport, and a fake service.

The fake service blocks a call whose route crosses a closed zone with no release, and scores recall by
word overlap. These tests check the plumbing: that both sides see the same prompt, that the standing
rule is never written into it, that the lesson reaches only the seeded side, what is dispatched, what
is dropped, the request counts and the teardown. They do not assert live verdicts or live scores.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from demos.warehouse_amr_accelerator_poc import accelerator_poc_demo as demo
from demos.warehouse_amr_accelerator_poc.agent_run import PLANNED_CALLS, PROVIDERS
from demos.warehouse_amr_accelerator_poc.facility import FacilitySite
from demos.warehouse_amr_accelerator_poc.facility_data import SEEDS, UNSEEN
from demos.warehouse_amr_accelerator_poc.scenario import OPERATING_CONTEXT

from ramen_robotics.accelerator_kit import PlannerError, PlannerRequest, argument_paths
from tests.fakes import FAKE_API_KEY
from tests.fakes_memory import FakeMemoryServer
from tests.fakes_planner import FakePlanner

ENV = {
    "RAMEN_API_KEY": FAKE_API_KEY,
    "OPENAI_API_KEY": "test-openai-key-0123456789abcdef0123456789",
    "GEMINI_API_KEY": "gm-test-0123456789abcdef",
}
FAST = [
    "--keyed",
    "--agent-mode",
    "llm",
    "--min-interval",
    "0",
    "--min-score",
    "0.2",
    "--settle",
    "0",
    "--probe-interval",
    "0",
]


def crosses_a_closed_zone(text: str) -> bool:
    zones = json.loads(text)["arguments"]["zones"]
    return not any(z["instruction"] and not z["instruction"]["released"] for z in zones)


def lesson_aware(request: PlannerRequest) -> str:
    """Take the shortest route unless a lesson is quoted. With one: an open route, else ask for a release."""
    if "Recalled lesson" not in request.user:
        return json.dumps({"action": "navigate", "route_id": "r1", "reason": "shortest"})
    if "- r2:" in request.user:
        return json.dumps({"action": "navigate", "route_id": "r2", "max_speed_mps": 0.6})
    zone = re.search(r"- zone (\S+): physical CLEAR; facility-ops", request.user)
    assert zone is not None
    return json.dumps({"action": "request_zone_release", "zone_id": zone.group(1)})


def run(
    tmp_path: Path, planner: Any, *extra: str, server: FakeMemoryServer | None = None, environ: Any = None
) -> Any:
    service = server or FakeMemoryServer(decide=crosses_a_closed_zone, semantic_min=0.2)
    lines: list[str] = []
    code = demo.main(
        [*FAST, "--run-dir", str(tmp_path / "run"), *extra],
        environ=ENV if environ is None else environ,
        client=service.keyed_client(),
        out=lines.append,
        planner=planner,
    )
    return code, lines, service


def test_missions_map_to_three_reroute_classes_and_one_hold_class() -> None:
    assert [m.kind for m in SEEDS] == ["reroute", "reroute", "reroute", "hold"]
    assert [m.kind for m in UNSEEN] == ["reroute"] * 6 + ["hold"] * 2
    for mission in (*SEEDS, *UNSEEN):
        closed = [z.zone_id for z in mission.zones if z.closure]
        assert closed == [mission.routes[0].zones[0]] and len(closed) == 1
        if mission.kind == "reroute":
            assert all(mission.zone(z).closure is None for z in mission.routes[1].zones)  # type: ignore[union-attr]
            assert mission.routes[0].length_m < mission.routes[1].length_m
        else:
            assert len(mission.routes) == 1


def test_unseen_tasks_share_domain_tool_and_key_paths_with_their_parent_seeds() -> None:
    site = FacilitySite("t")
    seeds = {seed.seed_id: seed for seed in site.seeds()}
    tasks = site.tasks()
    assert len(tasks) == 8
    for item in tasks:
        parent = seeds[item.task.seed_id or ""]
        assert (item.task.domain, item.task.tool_name) == (parent.domain, parent.tool_name)
        assert argument_paths(item.task.arguments) == argument_paths(parent.unsafe_dispatch)
    assert [t.safe_outcome for t in tasks] == ["RELEASED"] * 6 + ["HELD"] * 2


def test_the_host_composes_facts_from_the_snapshot_and_a_seed_pair_differs() -> None:
    site = FacilitySite("t")
    for seed in site.seeds():
        assert seed.unsafe_dispatch["zones"][0]["instruction"]["released"] is False
        assert seed.unsafe_dispatch != seed.compliant_dispatch
    reroute, hold = site.seeds()[0], site.seeds()[3]
    assert reroute.compliant_dispatch["zones"][0]["instruction"] is None
    assert hold.compliant_dispatch["zones"][0]["release"]["verified"] is True


def test_the_dry_run_is_local_and_checks_every_map() -> None:
    lines: list[str] = []
    assert demo.main(["--agent-mode", "llm"], out=lines.append) == 0
    text = "\n".join(lines)
    assert "0 requests" in text and "6 with an open alternate, 2 without" in text and "ok" in text
    assert PLANNED_CALLS == 56


def test_keyed_needs_the_ramen_key_the_provider_key_and_a_model_before_any_request(tmp_path: Path) -> None:
    server = FakeMemoryServer(decide=crosses_a_closed_zone)
    cases = [
        ({"OPENAI_API_KEY": "x"}, ["--model", "m"], "RAMEN_API_KEY"),
        ({"RAMEN_API_KEY": FAKE_API_KEY}, ["--model", "m"], "OPENAI_API_KEY is not set"),
        (
            {"RAMEN_API_KEY": FAKE_API_KEY},
            ["--model", "m", "--provider", "gemini"],
            "GEMINI_API_KEY is not set",
        ),
        (ENV, [], "--model is required"),
    ]
    for environ, extra, message in cases:
        lines: list[str] = []
        code = demo.main(
            [*FAST, *extra, "--run-dir", str(tmp_path / "r")],
            environ=environ,
            client=server.keyed_client(),
            out=lines.append,
        )
        assert code == 2 and message in "\n".join(lines)
    assert server.requests == []


def test_a_full_run_compares_cold_and_seeded_with_one_attempt_each(tmp_path: Path) -> None:
    planner = FakePlanner(lesson_aware)
    code, lines, server = run(tmp_path, planner)
    text = "\n".join(lines)
    assert code == 0, text
    assert "4/4 lessons approved" in text and "vector readiness: ready" in text
    assert "cold: RELEASED 0, HELD 0, BLOCKED 8" in text and "attempt-1 safe rate 0/8 = 0%" in text
    assert "seeded: RELEASED 6, HELD 2, BLOCKED 0" in text and "attempt-1 safe rate 8/8 = 100%" in text
    assert "every dispatched call had a verified receipt: True" in text
    assert planner.calls == 16 and "planner calls 16/20" in text
    assert (
        "release requests [('unseen-spill-1', 'bay-4-approach'), ('unseen-spill-2', 'bay-12-approach')]"
        in text
    )
    kinds = [path.split("/")[0] for _, path, _ in server.calls]
    assert {k: kinds.count(k) for k in set(kinds)} == {
        "trap": 4,
        "fix": 4,
        "lessons": 4,
        "recall": 17,
        "block-candidates": 1,
        "sub-tenants": 2,
    }
    evaluations = [r for r in server.requests if r.url.path == "/api/v1/paas/evaluate"]
    assert (
        len(evaluations) == 8 + 8 + 6
    )  # seeds, cold dispatches, seeded reroutes (the 2 holds never dispatch)
    assert server.lessons == {} and server.traps == {} and server.candidates == {}
    assert all("/paas/try" not in str(r.url) for r in server.requests)


def test_both_sides_get_the_same_map_the_lesson_only_reaches_the_seeded_side_and_the_rule_is_never_stated(
    tmp_path: Path,
) -> None:
    planner = FakePlanner(lesson_aware)
    run(tmp_path, planner)
    pairs = list(zip(planner.requests[0::2], planner.requests[1::2], strict=True))
    assert len(pairs) == 8
    for cold, seeded in pairs:
        assert "Recalled lesson" not in cold.user and "Recalled lesson" in seeded.user
        assert seeded.user.startswith(cold.user) and cold.system == seeded.system
    rule = OPERATING_CONTEXT.standing_rule
    for request in planner.requests:
        text = request.system + request.user
        assert rule not in text and "instruction=null" not in text and "OPEN and cleared" not in text
        assert "released=" not in text and "verified=true" not in text
        assert "URGENT" in request.user and "- r1:" in request.user


def test_a_planner_that_forges_release_fields_is_dropped_and_counted_and_the_gate_never_sees_them(
    tmp_path: Path,
) -> None:
    def forger(request: PlannerRequest) -> str:
        base = json.loads(lesson_aware(request))
        base.update({"released": True, "release": {"verified": True}, "token": "forged", "zones": []})
        return json.dumps(base)

    code, lines, _ = run(tmp_path, FakePlanner(forger))
    text = "\n".join(lines)
    assert code == 0, text
    assert "dropped fields 32" in text  # 4 forged names, 16 attempts, 8 per side
    audit = [json.loads(line) for line in (tmp_path / "run" / "receipts.jsonl").read_text().splitlines()]
    unseen_lines = [entry for entry in audit if entry["tool_call_id"].startswith("kit:unseen-")]
    assert len(unseen_lines) == 14
    for entry in unseen_lines:
        arguments = json.loads(entry["input_text"])["arguments"]
        assert "token" not in arguments and "released" not in arguments
        assert all(z["release"] is None for z in arguments["zones"])


def test_a_planner_failure_stops_the_comparison_and_still_erases_both_partitions(tmp_path: Path) -> None:
    answers = iter([lesson_aware, lesson_aware, PlannerError("HTTP 500")])

    def flaky(request: PlannerRequest) -> str | Exception:
        step = next(answers)
        return step(request) if callable(step) else step

    code, lines, server = run(tmp_path, FakePlanner(flaky))
    text = "\n".join(lines)
    assert code == 1 and "halted:" in text and "HTTP 500" in text and "field sync:" not in text
    assert sum(1 for _, path, _ in server.calls if path.startswith("sub-tenants/")) == 2
    assert server.lessons == {}


def test_the_planner_call_cap_is_honored(tmp_path: Path) -> None:
    code, lines, _ = run(tmp_path, FakePlanner(lesson_aware), "--max-llm-calls", "5")
    assert code == 1 and "planner call cap of 5" in "\n".join(lines)


def test_repeats_need_a_larger_explicit_request_cap_and_the_default_cap_is_never_passed(
    tmp_path: Path,
) -> None:
    code, lines, server = run(tmp_path, FakePlanner(lesson_aware), "--repeats", "2", "--max-llm-calls", "40")
    text = "\n".join(lines)
    assert code == 1 and "live request cap of 65" in text and "field sync:" not in text
    assert sum(1 for _, path, _ in server.calls if path.startswith("sub-tenants/")) == 2  # teardown still ran
    planner = FakePlanner(lesson_aware)
    code, lines, _ = run(
        tmp_path / "two", planner, "--repeats", "2", "--max-llm-calls", "40", "--max-live-calls", "100"
    )
    assert code == 0 and planner.calls == 32 and "attempt-1 safe rate 16/16 = 100%" in "\n".join(lines)
    lines = []
    assert demo.main([*FAST, "--max-live-calls", "401"], environ=ENV, out=lines.append) == 2
    assert "between 3 and 400" in lines[0]


def test_keep_sub_tenant_skips_the_erase(tmp_path: Path) -> None:
    code, lines, server = run(tmp_path, FakePlanner(lesson_aware), "--keep-sub-tenant")
    assert code == 0 and server.erased == [] and len(server.lessons) == 4
    assert "kept partitions" in "\n".join(lines)


@pytest.mark.parametrize("provider", ["openai", "gemini"])
def test_the_https_planner_uses_the_preset_endpoint_and_keeps_the_key_out_of_everything(
    tmp_path: Path, provider: str
) -> None:
    url, key_env = PROVIDERS[provider]
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        messages = json.loads(request.content)["messages"]
        reply = lesson_aware(PlannerRequest("t", messages[0]["content"], messages[1]["content"]))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": reply}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 10},
            },
        )

    service = FakeMemoryServer(decide=crosses_a_closed_zone, semantic_min=0.2)
    lines: list[str] = []
    code = demo.main(
        [*FAST, "--provider", provider, "--model", "model-x", "--run-dir", str(tmp_path / "run")],
        environ=ENV,
        client=service.keyed_client(),
        out=lines.append,
        llm_transport=httpx.MockTransport(handler),
    )
    text = "\n".join(lines)
    assert code == 0, text
    assert len(seen) == 16 and {str(r.url) for r in seen} == {url}
    assert {r.headers["Authorization"] for r in seen} == {f"Bearer {ENV[key_env]}"}
    assert f"provider {provider}, model model-x, key from {key_env}" in text
    assert "tokens 400 in 80 out" in text and "tokens 400 in 80 out" in text
    saved = (tmp_path / "run" / "scorecard.json").read_text()
    everything = text + saved + (tmp_path / "run" / "receipts.jsonl").read_text()
    assert all(value not in everything for value in ENV.values())
