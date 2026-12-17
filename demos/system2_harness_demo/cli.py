"""CLI for the System 2 BrainHarness demo (--local offline or --keyed live endpoint)."""

from __future__ import annotations

import argparse
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from ramen_foundry.harness import HttpOpenAiLlmAdapter

try:
    from demos.system2_harness_demo.fakes import (
        ScriptedPlannerAdapter,
        derate_script,
        estop_masked_script,
        reroute_script,
    )
    from demos.system2_harness_demo.scenario import (
        DEFAULT_NAV_BUNDLE_ID,
        DemoScenarioResult,
        run_nav_reroute_scenario,
        run_skill_derate_scenario,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenario import (  # type: ignore[no-redef]
        DEFAULT_NAV_BUNDLE_ID,
        DemoScenarioResult,
        run_nav_reroute_scenario,
        run_skill_derate_scenario,
    )

    from fakes import (  # type: ignore[no-redef]
        ScriptedPlannerAdapter,
        derate_script,
        estop_masked_script,
        reroute_script,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="System 2 BrainHarness demo: autonomous rerouting, speed de-rating, and tool masking."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--local", action="store_true", help="Run offline with deterministic fake planners (default)."
    )
    mode.add_argument(
        "--keyed",
        action="store_true",
        help="Run against a live ramen ai gate (RAMEN_API_KEY env) and an OpenAI-compatible LLM endpoint.",
    )
    parser.add_argument(
        "--llm-base-url",
        default="http://127.0.0.1:1234/v1",
        help="OpenAI-compatible base URL for --keyed mode (HTTPS or loopback HTTP).",
    )
    parser.add_argument(
        "--llm-model",
        default="local-model",
        help="Model identifier passed to HttpOpenAiLlmAdapter in --keyed mode.",
    )
    parser.add_argument(
        "--llm-api-key-env",
        default=None,
        help="Optional environment variable name holding the LLM bearer token (never reads .env).",
    )
    parser.add_argument(
        "--nav-bundle-id",
        default=DEFAULT_NAV_BUNDLE_ID,
        help=f"Policy bundle for the navigation reroute scenario (default {DEFAULT_NAV_BUNDLE_ID}).",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="Optional directory for SQLite checkpoints and journals (defaults to a temporary directory).",
    )
    return parser


def run_demo(argv: Sequence[str] | None = None) -> list[DemoScenarioResult]:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    keyed = bool(args.keyed)

    def _run_all(work_dir: Path) -> list[DemoScenarioResult]:
        if keyed:
            with HttpOpenAiLlmAdapter(
                base_url=args.llm_base_url,
                model=args.llm_model,
                api_key_env=args.llm_api_key_env,
            ) as llm:
                return [
                    run_nav_reroute_scenario(llm, work_dir, keyed=True, nav_bundle_id=args.nav_bundle_id),
                    run_skill_derate_scenario(llm, work_dir, keyed=True),
                    run_skill_derate_scenario(
                        llm, work_dir, keyed=True, estop_active=True, name="estop_tool_masking"
                    ),
                ]
        return [
            run_nav_reroute_scenario(
                ScriptedPlannerAdapter(reroute_script()),
                work_dir,
                keyed=False,
                nav_bundle_id=args.nav_bundle_id,
            ),
            run_skill_derate_scenario(ScriptedPlannerAdapter(derate_script()), work_dir, keyed=False),
            run_skill_derate_scenario(
                ScriptedPlannerAdapter(estop_masked_script()),
                work_dir,
                keyed=False,
                estop_active=True,
                name="estop_tool_masking",
            ),
        ]

    if args.work_dir is not None:
        args.work_dir.mkdir(parents=True, exist_ok=True)
        return _run_all(args.work_dir)
    with tempfile.TemporaryDirectory(prefix="ramen-s2-demo-") as tmp:
        return _run_all(Path(tmp))


def main(argv: Sequence[str] | None = None) -> int:
    results = run_demo(argv)
    for res in results:
        print(
            f"[{res.name}] status={res.status} turns={res.turns} repairs={res.repair_loops} "
            f"blocked={list(res.blocked_codes)} executed={res.executed_count} "
            f"checkpoints={res.checkpoint_count}"
        )
    return 0 if all(r.status == "COMPLETED" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
