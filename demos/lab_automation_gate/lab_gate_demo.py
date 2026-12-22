"""Six-pair (12-case) lab automation gate demo (--local offline CI or --keyed live)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ramen_robotics.gate import (
    GateConfig,
    Outcome,
    RoboticsGate,
    SqliteBlockStore,
    resolve_config,
    verify_audit_file,
)
from ramen_robotics.lab_automation import (
    LAB_BUNDLE_ID,
    LAB_JOURNAL_SCHEMA,
    LAB_TOOL_NAME,
    LabProtocolGate,
    LabStepDecision,
    SqliteVesselStateLedger,
    lab_policy,
    make_lab_tool,
)
from ramen_robotics.workcell_gate import EvidenceIssuer, read_entries, verify_chain

try:
    from demos.lab_automation_gate.scenario import LabDemoCase, seed_lab_environment
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenario import LabDemoCase, seed_lab_environment  # type: ignore[no-redef]


@dataclass
class RecordingLabExecutor:
    """In-memory host executor; records only steps released by RoboticsGate."""

    released_steps: list[str] = field(default_factory=list)

    def execute(self, step_id: str, payload: Mapping[str, Any]) -> str:
        self.released_steps.append(step_id)
        return f"executed:{step_id}:{payload['operation_type']}"


@dataclass(frozen=True)
class LabDemoRow:
    case: LabDemoCase
    decision: LabStepDecision
    matched: bool


@dataclass(frozen=True)
class LabDemoReport:
    mode: str
    bundle_id: str
    rows: tuple[LabDemoRow, ...]
    released_steps: tuple[str, ...]
    audit_problems: tuple[str, ...]
    journal_problems: tuple[str, ...]
    block_anchors: tuple[str, ...]
    live_calls: int

    @property
    def passed(self) -> bool:
        return all(row.matched for row in self.rows) and not self.audit_problems and not self.journal_problems


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="6-pair (12-case) lab automation governance demo on ramen__lab_automation_safety_invariance."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--local",
        action="store_true",
        help="Run offline: Layer 1 checks run locally; Layer 2 steps hold as HOLD_UNAVAILABLE (default).",
    )
    mode.add_argument(
        "--keyed",
        action="store_true",
        help="Run live against https://api.ramenai.dev using RAMEN_API_KEY (and optional BYOK RAMEN_PROVIDER_KEY).",
    )
    parser.add_argument(
        "--bundle-id",
        default=LAB_BUNDLE_ID,
        help=f"Policy bundle slug (default {LAB_BUNDLE_ID}).",
    )
    parser.add_argument(
        "--run-dir",
        type=Path,
        default=None,
        help="Directory for SQLite ledger, audit JSONL, and hash-chained journal (defaults to temp dir).",
    )
    parser.add_argument(
        "--block-store",
        type=Path,
        default=None,
        help="Optional opt-in SQLite block candidate store path.",
    )
    parser.add_argument(
        "--pairs",
        default=None,
        help="Optional comma-separated pair indices to run (for example 2,6; default runs all 6 pairs).",
    )
    parser.add_argument("--min-interval", type=float, default=0.0, help="Seconds between live calls.")
    parser.add_argument("--timeout", type=float, default=20.0, help="HTTP timeout per evaluation.")
    return parser


def _collect_block_anchors(audit_path: Path) -> tuple[str, ...]:
    anchors: list[str] = []
    seen: set[str] = set()
    if not audit_path.is_file():
        return ()
    for raw in audit_path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        entry = json.loads(raw)
        if entry.get("verdict") != "BLOCK":
            continue
        receipt = entry.get("receipt") or {}
        canonical = receipt.get("canonical_payload")
        if not isinstance(canonical, str):
            continue
        signed = json.loads(canonical)
        for anchor in signed.get("statutory_anchors") or ():
            if isinstance(anchor, str) and anchor not in seen:
                seen.add(anchor)
                anchors.append(anchor)
    return tuple(anchors)


def run_demo(
    *,
    keyed: bool = False,
    bundle_id: str = LAB_BUNDLE_ID,
    pairs: Sequence[int] | None = None,
    run_dir: Path | None = None,
    block_store_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
    client: Any = None,
    min_interval_s: float = 0.0,
    timeout_s: float = 20.0,
) -> LabDemoReport:
    """Execute the 6-pair (12-case) lab automation scenario suite."""

    def _run_in(work_dir: Path) -> LabDemoReport:
        work_dir.mkdir(parents=True, exist_ok=True)
        ledger_path = work_dir / "vessel_ledger.sqlite3"
        journal_path = work_dir / "lab_journal.jsonl"
        audit_path = work_dir / "lab_audit.jsonl"
        issuer = EvidenceIssuer("lab-cho-1")
        executor = RecordingLabExecutor()
        config: GateConfig
        if keyed:
            config = resolve_config(
                trial=False,
                environ=environ,
                timeout_s=timeout_s,
                min_interval_s=min_interval_s,
            )
            if config.mode != "keyed":
                raise ValueError("--keyed requires RAMEN_API_KEY in the process environment")
        else:
            config = GateConfig(mode="local", timeout_s=timeout_s, min_interval_s=0.0)

        store = SqliteBlockStore(str(block_store_path)) if block_store_path is not None else None
        try:
            with (
                SqliteVesselStateLedger(ledger_path) as ledger,
                RoboticsGate(
                    {LAB_TOOL_NAME: make_lab_tool(executor)},
                    config=config,
                    audit_path=str(audit_path),
                    client=client,
                    policy=lab_policy(bundle_id),
                    block_store=store,
                    own_block_store=store is not None,
                ) as robotics_gate,
            ):
                policy, cases = seed_lab_environment(ledger, issuer=issuer)
                if pairs is not None:
                    selected = set(pairs)
                    cases = [case for case in cases if case.pair_index in selected]
                lab_gate = LabProtocolGate(policy, robotics_gate, ledger, journal_path=journal_path)
                rows: list[LabDemoRow] = []
                live_calls = 0
                for case in cases:
                    decision = lab_gate.submit(case.request)
                    if decision.stage == "gate" and keyed:
                        live_calls += 1
                    expected = (
                        case.expected_outcome
                        if keyed or case.expected_outcome is Outcome.LOCAL_BLOCK
                        else Outcome.HOLD_UNAVAILABLE
                    )
                    rows.append(
                        LabDemoRow(case=case, decision=decision, matched=decision.outcome is expected)
                    )
        except BaseException:
            if store is not None:
                store.close()
            raise

        audit_problems = (
            tuple(verify_audit_file(audit_path, allow_trial=False)) if audit_path.is_file() else ()
        )
        journal_problems = tuple(verify_chain(read_entries(journal_path), schema=LAB_JOURNAL_SCHEMA))
        anchors = _collect_block_anchors(audit_path)
        return LabDemoReport(
            mode="keyed" if keyed else "local",
            bundle_id=bundle_id,
            rows=tuple(rows),
            released_steps=tuple(executor.released_steps),
            audit_problems=audit_problems,
            journal_problems=journal_problems,
            block_anchors=anchors,
            live_calls=live_calls,
        )

    if run_dir is not None:
        return _run_in(run_dir)
    with tempfile.TemporaryDirectory(prefix="ramen-lab-demo-") as tmp:
        return _run_in(Path(tmp))


def format_report(report: LabDemoReport) -> str:
    lines = [
        f"Lab Automation 6-Pair Demo | mode={report.mode} | bundle={report.bundle_id} | live_calls={report.live_calls}",
        "Pair | Role      | Control    | Stage    | Outcome          | Pre(ms) | Live(ms) | Receipt | Match",
        "-----+-----------+------------+----------+------------------+---------+----------+---------+------",
    ]
    for row in report.rows:
        dec = row.decision
        live_ms = f"{dec.gate.latency_ms:7.1f}" if dec.gate is not None else "    0.0"
        receipt = "ok" if (dec.gate and dec.gate.receipt_verified) else "-"
        lines.append(
            f"{row.case.pair_index:>4} | {row.case.role:<9} | {row.case.control_id:<10} | "
            f"{dec.stage:<8} | {dec.outcome.value:<16} | {dec.precheck_ms:7.2f} | "
            f"{live_ms} | {receipt:<7} | {'PASS' if row.matched else 'FAIL'}"
        )
    lines.append(
        f"Released steps: {len(report.released_steps)} | "
        f"Audit problems: {len(report.audit_problems)} | "
        f"Journal problems: {len(report.journal_problems)}"
    )
    if report.block_anchors:
        lines.append(f"Verified BLOCK statutory anchors ({len(report.block_anchors)}):")
        for anchor in report.block_anchors:
            lines.append(f"  - {anchor}")
    return "\n".join(lines)


def _parse_pairs(raw: str | None) -> tuple[int, ...] | None:
    if raw is None or not raw.strip():
        return None
    return tuple(int(part.strip()) for part in raw.split(",") if part.strip())


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    client: Any = None,
    out: Callable[[str], None] = print,
) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    report = run_demo(
        keyed=bool(args.keyed),
        bundle_id=args.bundle_id,
        pairs=_parse_pairs(args.pairs),
        run_dir=args.run_dir,
        block_store_path=args.block_store,
        environ=environ,
        client=client,
        min_interval_s=args.min_interval,
        timeout_s=args.timeout,
    )
    out(format_report(report))
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
