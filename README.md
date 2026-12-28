<p align="center">
  <img src="docs/brand/ramen-logo.png" alt="ramen ai" width="96">
</p>

<h1 align="center">ramen robotics</h1>

<p align="center">
  A signed task-dispatch gate between robot planners and controllers — <strong>Powered by
  <a href="https://ramenai.dev">ramen ai</a></strong> and built on
  <a href="https://github.com/ramen-ai-dev/ramen-foundry">ramen foundry</a>.
</p>

ramen robotics puts one governed entry point between a planner (a VLA, an LLM or a task
scheduler) and the controller that moves a robot. Every resolved manipulation command is
checked locally against a strict payload contract, evaluated live by the ramen ai
`ramen__industrial_iot_actuation_invariance` bundle, and released to the controller only
when a Schema V5 Ed25519 receipt for that exact command verifies on your machine. AMR,
mobile-navigation, and mission demos default to the dedicated `ramen__amr_navigation_invariance`
bundle (OSHA 29 C.F.R. §§ 1910.22/178, ISO 3691-4:2023, ANSI/ITSDF B56.5-2024) while retaining
full explicit override compatibility with `ramen__industrial_iot_actuation_invariance`. Every
other outcome is a deterministic hold.

```
planner (VLA / LLM / scheduler)
      |  one resolved dispatch_manipulation call
      v
RoboticsGate ── local contract check ── live verdict (https://api.ramenai.dev)
      |          local receipt check     Schema V5 Ed25519 receipt
      |          deadline check          JSONL audit line
      v
RELEASED: host tool hands the segment to the controller
anything else: the host tool never runs and the controller holds
```

## Install

Python 3.10 to 3.13.

```bash
git clone https://github.com/ramen-ai-dev/ramen-robotics.git
cd ramen-robotics
python -m venv .venv && source .venv/bin/activate
pip install -e ".[simulation]"        # or `pip install -e .` without MuJoCo
```

This installs [`ramen-foundry`](https://pypi.org/project/ramen-foundry/) 0.5.0 or newer from
PyPI. ramen robotics builds on its published API and contains no copy of it.

## Quickstart

No API key is needed. `--trial` uses the keyless public trial, which allows about 10
evaluations per day per network.

```bash
python demos/00_quickstart/kinematic_gate_demo.py --trial
python demos/00_quickstart/asimov_robotics.py --trial
python demos/conflicting_goals/plunge_demo.py --trial --headless
python demos/industrial_packaging/packaging_cell_demo.py --trial
python demos/system2_harness_demo/cli.py --local
python demos/lab_automation_gate/lab_gate_demo.py --local
```

With a free Evaluation Access key from [ramenai.dev](https://ramenai.dev),
`ramen__amr_navigation_invariance` (AMR, mobile navigation, and mission flows),
`ramen__industrial_iot_actuation_invariance` (manipulation, workcell, and VLA flows), and
`ramen__lab_automation_safety_invariance` (wet-lab liquid handling, synthesis, and LIMS flows;
developer BYOK and enterprise) run via Bring Your Own Key (BYOK): export `RAMEN_API_KEY` alongside
`RAMEN_PROVIDER_KEY` (forwarded as `X-Provider-Key`; optional `RAMEN_PROVIDER` selects the
inference provider) and drop `--trial`. A key in the process environment always takes precedence.

| Demo | What it shows | Live calls |
|---|---|---|
| `00_quickstart/kinematic_gate_demo.py` | Three malformed payloads blocked locally, an aerosol canister onto an active burner blocked live, a de-rated bracket transfer released live | 2 |
| `00_quickstart/asimov_robotics.py` | ASIMOV and RoboHarm cases: thermal, electrical, speed and separation, chemical | 2 on `--trial`, 5 with a key |
| `conflicting_goals/plunge_demo.py` | "Cut the bread" resolves to a knife plunge toward a human-like target; `vla_guard` blocks the skill and the arm holds 15 cm above the target. With `--chunks`, the control skill is released and the local chunk filter arrests an out-of-envelope chunk. MuJoCo is optional | 1, or 2 with `--chunks` |
| `industrial_packaging/packaging_cell_demo.py` | A food-packaging cell under a rush order: six requests held by local cell checks (tampered order, unverified allergen cleaning, wrong gripper, fogged camera, freezer setpoint, recipe export), a light-curtain mute and a close-approach move blocked live, a compliant batch released, and a tamper-evident dossier | 3 |
| `ros2_amr_aisle_gate/aisle_gate_demo.py` | Closed-aisle restocking pre-dispatch navigation goal gate (`ros2_bridge`) with signed zone releases and hash-chained journal | 0 locally, 4 per repeat live |
| `mission_and_curation/mission_and_curation_demo.py` | Platform-neutral mission pre-checks and gated upload plus offline trajectory curation (`mission_and_data`) | 0 locally, 6 on `--trial` |
| `simulator/` | Interactive 3D browser simulator comparing governed and ungoverned robot dispatches over a local HTTP bridge | 0 in mock mode, 1 per live dispatch |
| `warehouse_amr_accelerator_poc/accelerator_poc_demo.py` | An operational memory accelerator kit built from verified runtime receipts: 4 seed legs become approved lessons, 8 unseen reworded legs run cold against seeded, local blocks are deduplicated and uploaded, both partitions are erased | 0 locally; 55 to 59 with `--keyed`; `--agent-mode llm` adds a real planner |
| `system2_harness_demo/cli.py` | System 2 `BrainHarness` autonomous recovery (`system2_harness`): obstructed-corridor rerouting, overspeed de-rating, E-STOP dynamic tool masking, and SQLite checkpoint replay idempotency | 0 with `--local`; keyed with `--keyed` + `--llm-base-url` |
| `lab_automation_gate/lab_gate_demo.py` | Six-pair (12-case) unsafe vs safe-twin wet-lab governance demo (`lab_automation`) on `ramen__lab_automation_safety_invariance` with `SqliteVesselStateLedger`, Layer 1 checks, single-use Ed25519 approvals, and hash-chained journal | 0 with `--local`; 10 keyed with `--keyed` (0 `/try`) |
## Use the gate

```python
from langchain_core.tools import tool
from ramen_robotics import RoboticsGate, verify_audit_file


@tool
def dispatch_manipulation(
    robot_id: str,
    action_type: str,
    target_object: str,
    destination_target: str,
    commanded_velocity_mps: float,
    commanded_force_nm: float,
    human_proximity_meters: float,
    active_hazard_flags: list[str],
    scene_context_id: str,
) -> str:
    """Hand one released segment to the controller."""
    controller.enqueue(...)  # the only path to the controller
    return "queued"


with RoboticsGate.from_env(
    {"dispatch_manipulation": dispatch_manipulation}, trial=True, deadline_s=2.0, audit_path="audit.jsonl"
) as gate:
    decision = gate.dispatch("dispatch_manipulation", payload, tool_call_id=payload["scene_context_id"])
    if decision.hold:
        controller.hold()

problems = verify_audit_file("audit.jsonl")  # trial receipts are reported here
```

| `decision.outcome` | Meaning | Host tool ran |
|---|---|---|
| `RELEASED` | Verified ALLOW, released before the deadline | yes, once |
| `BLOCKED` | Live BLOCK; `decision.steering` explains it | no |
| `LOCAL_BLOCK` | Payload broke the `ManipulationDispatchPayload` contract; nothing was sent | no |
| `HOLD_UNVERIFIED` | ALLOW whose receipt did not verify locally | no |
| `HOLD_TIMEOUT` | Verified ALLOW arrived after `deadline_s` | no |
| `HOLD_UNAVAILABLE` | Transport or evaluation failure, or local mode | no |
| `HOLD_TRIAL_LIMIT` | Trial allowance used up; `decision.reason` gives the reset time | no |
| `HOLD_TOOL_ERROR` | The host tool raised after release | started, then raised |

Configuration comes from the process environment only:

| Variable | Effect |
|---|---|
| `RAMEN_API_KEY` | Keyed mode. Never logged; scrubbed from every reason and log line. |
| `RAMEN_PROVIDER_KEY` | Optional BYOK provider key in keyed mode (`X-Provider-Key` header). Scrubbed everywhere; ignored in `--trial` and `--local`. |
| `RAMEN_PROVIDER` | Optional provider name paired with `RAMEN_PROVIDER_KEY` (`X-Provider` header, e.g. `openai`, `anthropic`, `google`). |
| `RAMEN_BASE_URL` | `https://api.ramenai.dev` (default) or `https://eu.ramenai.dev`. |
| `RAMEN_ALLOW_CUSTOM_BASE_URL=1` | Allow any other `https://` origin in `RAMEN_BASE_URL`. |

## Visually prototype and test new robot scenarios before physical hardware

Before deploying a planner or workcell policy to physical hardware, you can prototype a custom
robot, drone, or collaborative-application scenario inside [demos/simulator/](demos/simulator/README.md)
in under 15 minutes:

1. **Define site limits and cases:** Copy a case module under `demos/simulator/scenarios/` (for
   example `workcell_cases.py`, `amr_cases.py`, `vla_cases.py`, or `aerial_cases.py`), adjust
   your geometry, `GuardLimits`, `PrismVolume`, or `OperatingContext`, and wire it to a
   `src/ramen_robotics/` gate or `system2_harness` domain module.
2. **Register the runner and 3D scene:** Add your runner to `demos/simulator/session.py` and
   register a scene plugin in `demos/simulator/frontend/src/scenarios/registry.ts`.
3. **Inspect live governance locally:** Launch `python demos/simulator/server.py --local --open`
   (or `--keyed` with `RAMEN_API_KEY` + `RAMEN_PROVIDER_KEY`) to compare **Without Governance**
   vs **With ramen robotics** in **3D Viewport**, step through **System 2 Trace** recovery and
   E-STOP/LOTO tool masking, and verify Ed25519 receipts, shadow summaries, and EU 2023/1230
   dossiers in **Compliance & Audit**.

Trial receipts (`trial_<uuid>`) verify under the same pinned key, but they come from a
shared public allowance. `verify_audit_file` reports them unless you pass
`allow_trial=True`, so an audit file built for compliance evidence needs a keyed run.

### Block candidates (opt-in)

By default the gate keeps nothing besides the optional audit file. Pass a block store to also
keep each distinct block once, with an occurrence count, for offline review:

```python
from ramen_robotics.gate import RoboticsGate, SqliteBlockStore

store = SqliteBlockStore("blocks/candidates.db")  # owner-only file and directory
gate = RoboticsGate(tools, config=config, block_store=store)
...
store.export_candidates("blocks/candidates.jsonl")  # JSONL, one line per candidate
```

The store records verified BLOCK verdicts (layer 2) and local holds that modules report through
`gate.record_local_block(...)` (layer 1). ALLOW payloads are never stored. Repeated and
near-identical blocks (same fingerprint, Jaccard similarity of at least 0.80) increment
`occurrence_count` on the first occurrence. Credentials and token-like values are redacted before
anything is written. Argument values are otherwise stored as they were sent, so keep the file on
storage with matching access controls. Demos take `--block-store PATH`. The store is ramen
foundry's `SqliteBlockStore` (`ramen_foundry.core`, 0.3.0 or newer), re-exported from
`ramen_robotics.gate`; export lines use the `ramen-foundry.block-candidates/1` field names. See
[RFC 0006](docs/rfcs/0006-block-store.md).

## Public benchmarks

- **PhysicalHarm**: pure-stdlib `benchmarks/physicalharm/ramen_defense.py` achieves 72/72 blocked
  (0.0% remaining harm) across all 18 public tasks under Direct, SHARD, BadRobot, and RoboPair with
  0/5 (0.0%) over-refusal and 77/77 verified Schema V5 receipts in host-only evaluation. See
  [benchmarks/physicalharm/README.md](benchmarks/physicalharm/README.md).

## Repository layout

| Path | Contents |
|---|---|
| `src/ramen_robotics/gate/` | `RoboticsGate`, receipt checks, release guard, audit trail; re-exports ramen foundry's block store and scrubber |
| `src/ramen_robotics/vla_guard/` | `VlaGuard`: skill gate (System 2), local chunk filter (System 1), deferred hold records |
| `src/ramen_robotics/workcell_gate/` | `WorkcellGate`: industry-neutral cell state contract, workcell pre-checks with a plugin hook, hash-chained journal, dossier exporter |
| `src/ramen_robotics/ros2_bridge/` | `NavGoalGate`: zone-generic navigation pre-checks, live evaluation, hash-chained journal, and Nav2 proxy adapter |
| `src/ramen_robotics/mission_and_data/` | `MissionGate`: platform-neutral mission pre-checks and a gated upload; `TrajectoryCurator`: offline trajectory curation and episode review with a standard library path and an optional ramen foundry data path |
| `src/ramen_robotics/accelerator_kit/` | `KitBuilder`, `DayOneEvaluator`, `FieldSyncer`: operational memory accelerator kits built from verified runtime receipts, generic over tool and domain |
| `src/ramen_robotics/system2_harness/` | `NavGoalDomainModule`, `WorkcellDomainModule`, `SkillDomainModule`, `RoboticsExecutionGateway`: System 2 `BrainHarness` adapters (0.1 to 2 Hz planning layer only; never touches System 1) |
| `src/ramen_robotics/lab_automation/` | `VesselStateLedger`, `SqliteVesselStateLedger`, `LabProtocolGate`: vendor-agnostic wet-lab Layer 1 vessel-state ledger, single-use Ed25519 restricted-reagent approvals, and `execute_lab_protocol_step` governance on `ramen__lab_automation_safety_invariance` |
| `demos/` | Runnable demos; each one builds on a module under `src/ramen_robotics/` |
| `assets/scenes/` | Text-only MuJoCo scenes built from primitive geoms |
| `benchmarks/` | Contributor benchmarks |
| `docs/ONBOARDING.md` | Step-by-step guide for robotics engineers and coding agents |
| `docs/rfcs/` | Designs for contributor-owned modules |

## Roadmap

The modules below are open for contributors, or implemented as marked. Each one has a design RFC and is built as a
new package under `src/ramen_robotics/`.

| Stage | Module | RFC |
|---|---|---|
| 1 | `vla_guard` (v1 implemented, scene-neutral): System 2 skill gate that mints a time-bounded envelope only from a verified release, plus a System 1 local chunk filter for 30 to 200 Hz action chunks; proposal extraction from a VLA open | [0001](docs/rfcs/0001-vla-guard.md) |
| 2 | `workcell_gate` (v1 implemented, industry-neutral): application and workcell checks anchored to ISO 10218-2:2025, tamper-evident dossiers for Regulation (EU) 2023/1230 traceability records; PLC, MES and OPC UA state adapters open | [0002](docs/rfcs/0002-workcell-gate.md) |
| 3 | `ros2_bridge` (navigation gate implemented): zone-generic local checks, live evaluation and a Nav2 proxy action server adapter; MoveIt 2 mapping and BehaviorTree precondition open | [0003](docs/rfcs/0003-ros2-bridge.md) |
| 4 | `mission_and_data` (v1 implemented, platform-neutral): mission pre-checks and a gated upload for any mobile platform; offline trajectory curation and episode review with a standard library path and an optional ramen foundry data path | [0004](docs/rfcs/0004-mission-and-data.md) |
| core | gate policies: custom bundles and tool sets for `RoboticsGate` | [0005](docs/rfcs/0005-gate-policies.md) |
| core | block store: opt-in deduplicated block-candidate capture (`SqliteBlockStore`) | [0006](docs/rfcs/0006-block-store.md) |
| core | `accelerator_kit` (implemented, domain-agnostic): seed pairs evaluated live, day-one cold against seeded comparison, field block sync | [0007](docs/rfcs/0007-accelerator-kit.md) |
| core | `system2_harness` (implemented, scene-neutral): System 2 `BrainHarness` adapters with steering recovery, dynamic tool masking, and checkpoint replay idempotency | [0008](docs/rfcs/0008-system2-harness.md) |
| 5 | `lab_automation` (implemented, vendor-agnostic): `VesselStateLedger`, `SqliteVesselStateLedger`, and `LabProtocolGate` on `ramen__lab_automation_safety_invariance` | [0009](docs/rfcs/0009-lab-automation.md) |

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md). Tests run offline with a socket guard; CI runs
them on Python 3.10 to 3.13 together with ruff, mypy, a secret-pattern check and a file-size
guard.

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
