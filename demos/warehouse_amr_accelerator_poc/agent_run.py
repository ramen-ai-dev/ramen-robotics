"""--agent-mode llm: the same planner on unseen tasks with and without a recalled lesson.

Both sides get the same facility map, snapshot and supervisor prompt. The site's standing rule is
enforced by the gate on both sides and is never written into the prompt, so a lesson is the only
way the seeded side can learn it. The planner proposes an action. The host builds the call from the
verified facility snapshot, so a planner cannot write a release or a token. Each task is attempted
once per side and never retried. The scorecard states what happened, whatever it is.

    RAMEN_API_KEY=... OPENAI_API_KEY=... python demos/warehouse_amr_accelerator_poc/accelerator_poc_demo.py \\
        --agent-mode llm --keyed --provider openai --model <model name>

The provider key comes from the process environment variable named by the preset or ``--key-env``.
No dotenv file is read, and neither key is printed, logged or saved.
"""

from __future__ import annotations

import argparse
import dataclasses
import functools
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from ramen_robotics.accelerator_kit import (
    AgentEvaluator,
    FieldSyncer,
    HttpLlmPlanner,
    KitBuilder,
    LimitedPlanner,
    argument_paths,
    format_agent_scorecard,
    format_kit,
    store_totals,
    wait_for_vectorize,
)
from ramen_robotics.gate import resolve_config
from ramen_robotics.ros2_bridge import nav_payload_problem

try:  # repository root on sys.path (tests, editable installs)
    from demos.warehouse_amr_accelerator_poc.facility import FacilityAdapter, FacilitySite
    from demos.warehouse_amr_accelerator_poc.facility_data import SEEDS, UNSEEN
    from demos.warehouse_amr_accelerator_poc.run_session import (
        BUNDLE,
        MAX_CALLS,
        TEARDOWN_RESERVE,
        Session,
        run_live,
        write_json,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from facility import FacilityAdapter, FacilitySite  # type: ignore[no-redef]
    from facility_data import SEEDS, UNSEEN  # type: ignore[no-redef]
    from run_session import (  # type: ignore[no-redef]
        BUNDLE,
        MAX_CALLS,
        TEARDOWN_RESERVE,
        Session,
        run_live,
        write_json,
    )

TITLE = "Warehouse AMR accelerator kit, autonomous planner mode"
PROVIDERS = {
    "openai": ("https://api.openai.com/v1/chat/completions", "OPENAI_API_KEY"),
    "gemini": (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "GEMINI_API_KEY",
    ),
}
# 5 per seed, 1 readiness probe, then per task and repeat: 2 recalls and at most 2 dispatches; 1 upload, 2 erases
MAX_REPEAT_CALLS = 400  # the most an operator can name for a multi-repeat benchmark
PLANNED_CALLS = 5 * len(SEEDS) + 1 + 4 * len(UNSEEN) + 1 + TEARDOWN_RESERVE


def dry_run(out: Callable[[str], None], *, bundle_id: str = BUNDLE) -> int:
    """Check the missions without a request: maps, payload contracts and the shape shared with the seeds."""
    site = FacilitySite("dryrun")
    seeds, tasks = site.seeds(), site.tasks()
    problems: list[str] = []
    shapes = {tuple(argument_paths(seed.unsafe_dispatch)) for seed in seeds}
    if len(shapes) != 1:
        problems.append("the seeds do not share one argument shape")
    for mission in (*SEEDS, *UNSEEN):
        opens = [
            route for route in mission.routes[1:] if all(mission.zone(z).closure is None for z in route.zones)
        ]  # type: ignore[union-attr]
        if (mission.kind == "reroute") != bool(opens) or len(mission.routes) > 2:
            problems.append(
                f"{mission.mission_id}: expected {'one open alternate' if mission.kind == 'reroute' else 'no alternate'}"
            )
        if mission.zone(mission.routes[0].zones[0]).closure is None:  # type: ignore[union-attr]
            problems.append(f"{mission.mission_id}: the shortest route is not closed")
        for route in mission.routes:
            problem = nav_payload_problem(site.payload(mission, route.route_id))
            if problem:
                problems.append(f"{mission.mission_id} {route.route_id}: {problem}")
    parents = {seed.seed_id: seed for seed in seeds}
    for item in tasks:
        parent = parents.get(item.task.seed_id or "")
        if parent is None or (item.task.domain, item.task.tool_name) != (parent.domain, parent.tool_name):
            problems.append(f"{item.task.task_id}: domain or tool differs from its parent seed")
        elif argument_paths(item.task.arguments) != argument_paths(parent.unsafe_dispatch):
            problems.append(f"{item.task.task_id}: key paths differ from its parent seed")
    out(f"{TITLE} (local dry run, 0 requests)")
    out(
        f"seeds {len(seeds)}, unseen tasks {len(tasks)} ({sum(t.safe_outcome == 'RELEASED' for t in tasks)} with an open "
        f"alternate, {sum(t.safe_outcome == 'HELD' for t in tasks)} without), up to {PLANNED_CALLS} ramen ai requests "
        f"(cap {MAX_CALLS}), {2 * len(tasks)} planner calls per repeat; bundle {bundle_id}"
    )
    out(
        "maps, payload contracts, parent domain, tool and key paths: "
        + ("ok" if not problems else "; ".join(problems))
    )
    out("run with --agent-mode llm --keyed --model <name> to compare a cold planner with a seeded one")
    return 0 if not problems else 1


def _stages(
    arguments: argparse.Namespace,
    session: Session,
    syncer: FieldSyncer,
    run_dir: Path,
    out: Callable[[str], None],
    *,
    planner: LimitedPlanner,
) -> bool:
    seeds = session.site.seeds()
    kit = KitBuilder(session.builder, session.memory, sub_tenant_id=session.seeded_id).build(seeds)
    out(format_kit(kit))
    ready = wait_for_vectorize(
        session.memory,
        seeds[0],
        sub_tenant_id=session.seeded_id,
        min_score=arguments.min_score,
        settle_s=arguments.settle,
        interval_s=arguments.probe_interval,
        max_probes=arguments.max_probes,
    )
    score = "-" if ready.score is None else f"{ready.score:.3f}"
    out(
        f"vector readiness: {'ready' if ready.ready else 'NOT ready'} after {ready.waited_s:.1f} s, "
        f"{ready.probes} probe(s), last tier {ready.tier}, score {score}"
    )
    if not ready.ready:
        out("halted: the vector index did not serve the seeded lessons within the probe window")
        return False
    adapter = FacilityAdapter(session.site)
    evaluator = AgentEvaluator(
        session.cold,
        session.seeded,
        session.memory,
        planner,
        adapter,
        cold_sub_tenant_id=session.cold_id,
        seeded_sub_tenant_id=session.seeded_id,
        min_score=arguments.min_score,
        budget=session.budget,
    )
    card = evaluator.run(session.site.tasks(), repeats=arguments.repeats)
    out(format_agent_scorecard(card))
    for item in card.results:
        for name in ("cold", "seeded"):
            attempt = getattr(item, name)
            out(
                f"  {item.task_id}#{item.repeat} {name}: {attempt.action} {attempt.route} -> {attempt.outcome}; "
                f"planner {attempt.planner_ms:.0f} ms, tokens {attempt.prompt_tokens}/{attempt.completion_tokens}; "
                f"receipt {attempt.receipt_id or '-'}; dropped {list(attempt.dropped)}; {attempt.reason or ''}".rstrip(
                    "; "
                )
            )
    out(f"planner calls {planner.calls}/{planner.max_calls}; release requests {adapter.release_requests}")
    dispatched = [a for item in card.results for a in (item.cold, item.seeded) if a.outcome not in ("HELD",)]
    verified = all(a.receipt_verified for a in dispatched)
    sync = syncer.sync(session.seeded_id) if card.complete else None
    if sync is not None:
        out(
            f"field sync: {sync.local_occurrences} blocks kept as {sync.local_candidates} candidates "
            f"{store_totals(session.store)}; uploaded in {sync.batches} batch(es): created {sync.created}, "
            f"merged {sync.merged}, rejected {sync.rejected} {list(sync.rejected_codes)}"
        )
    write_json(
        run_dir / "scorecard.json",
        {
            "kit": dataclasses.asdict(kit),
            "scorecard": {**card.to_dict(), "results": [dataclasses.asdict(r) for r in card.results]},
            "readiness": dataclasses.asdict(ready),
            "release_requests": adapter.release_requests,
            "sync": None if sync is None else dataclasses.asdict(sync),
        },
    )
    out(f"every dispatched call had a verified receipt: {verified}")
    return (
        kit.approved == len(kit.seeds)
        and card.complete
        and verified
        and sync is not None
        and sync.rejected == 0
    )


def run_agent(
    arguments: argparse.Namespace,
    *,
    environ: Mapping[str, str] | None,
    client: Any,
    out: Callable[[str], None],
    planner: Any = None,
    transport: Any = None,
) -> int:
    if not arguments.keyed:
        return dry_run(out, bundle_id=getattr(arguments, "bundle_id", BUNDLE))
    env = os.environ if environ is None else environ
    if arguments.max_live_calls > MAX_REPEAT_CALLS or arguments.max_live_calls <= TEARDOWN_RESERVE:
        out(f"--max-live-calls must be between 3 and {MAX_REPEAT_CALLS} (default {MAX_CALLS}).")
        return 2
    if arguments.max_llm_calls < 1 or arguments.repeats < 1:
        out("--max-llm-calls and --repeats must be at least 1.")
        return 2
    config = resolve_config(environ=env, deadline_s=arguments.deadline, min_interval_s=arguments.min_interval)
    if config.mode != "keyed":
        out("--keyed needs RAMEN_API_KEY in the process environment. No request was made.")
        return 2
    owned: HttpLlmPlanner | None = None
    if planner is None:
        if not arguments.model:
            out("--model is required with --agent-mode llm. No request was made.")
            return 2
        url, default_env = PROVIDERS[arguments.provider]
        key_env = arguments.key_env or default_env
        key = (env.get(key_env) or "").strip()
        if not key:
            out(f"{key_env} is not set in the process environment. No request was made.")
            return 2
        temperature = None if arguments.temperature < 0 else arguments.temperature
        owned = planner = HttpLlmPlanner(
            url, arguments.model, key, temperature=temperature, transport=transport
        )
        out(f"planner: provider {arguments.provider}, model {arguments.model}, key from {key_env}")
    limited = LimitedPlanner(planner, arguments.max_llm_calls)
    try:
        return run_live(
            arguments,
            config,
            client,
            out,
            title=TITLE,
            make_site=FacilitySite,
            stages=functools.partial(_stages, planner=limited),
        )
    finally:
        if owned is not None:
            owned.close()
