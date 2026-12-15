# RFC 0008: System 2 `BrainHarness` integration

| Field | Value |
|---|---|
| Status | Accepted |
| Module | `src/ramen_robotics/system2_harness/` |
| Demo | `demos/system2_harness_demo/` |
| Dependency change | `ramen-foundry>=0.5.0,<0.6` (core, `simulation`, and `data` extras) |
| Thin core (`gate/`) | Unchanged |

## 1. Goal

Integrate `ramen_foundry.harness.BrainHarness` strictly at the 0.1 to 2 Hz System 2 task-planning layer
so autonomous planners can recover from policy or local-safety holds inside the planning loop instead of
terminating on the first `BLOCK`. When a planner proposes an unsafe navigation goal, workcell action, or
manipulation skill, `BrainHarness` intercepts the hold, returns the steering directive as a tool message,
masks disallowed tools during interlock or emergency-stop states, and prevents duplicate side effects
through `SqliteCheckpointStore.has_executed()`.

## 2. Non-goals and hard boundaries

- **System 1 stays untouched:** `src/ramen_robotics/vla_guard/chunk_filter.py` remains pure standard-library
  Python (< 0.2 ms motor loop) with zero harness, LLM, or network involvement.
- **Thin core stays untouched:** `src/ramen_robotics/gate/` is not modified. Each adapter wraps its
  existing gate (`NavGoalGate`, `WorkcellGate`, `SkillGate`) with a deferred host sink so authorization
  and execution remain cleanly separated without altering `RoboticsGate`.
- **Single-shot evaluation stays untouched:** `src/ramen_robotics/accelerator_kit/agent_eval.py` stays
  single-shot (cold vs seeded without retries).
- **Zero copied harness code:** `BrainHarness`, `SqliteCheckpointStore`, `HttpOpenAiLlmAdapter`, and
  `FoundryMemoryPort` are imported directly from `ramen_foundry.harness`. `.github/scripts/check_hygiene.py`
  bans re-defining them inside this repository.
- **No safety-parameter mutation tool:** `WorkcellDomainModule.tool_specs()` omits `mutate_safety_parameter`
  so an autonomous planner is never exposed a tool that alters physical safety interlocks.
- **Opt-in memory:** `FoundryMemoryPort` is opt-in (`memory=None` default), matching `block_store=None`.
- **Scene neutrality:** `src/ramen_robotics/system2_harness/` names no site, zone kind, or industry
  (enforced by `tests/test_system2_harness_neutral.py`). No `.env` auto-loading; credentials come from
  the process environment only.

## 3. Architecture

`src/ramen_robotics/system2_harness/` provides three `DomainModule` adapters and one `ExecutionGateway`:

1. `DeferredHostSink` + `RoboticsExecutionGateway` (`gateway.py`):
   - During `DomainModule.authorize()`, the underlying gate validates and dispatches through `RoboticsGate`
     into a deferred sink that records the verified `GateDecision` without actuating hardware.
   - Only after `BrainHarness` re-hydrates state and verifies `fresh.state_hash == receipt.state_hash`
     does `RoboticsExecutionGateway.execute()` invoke the real host callback (or confirm envelope release)
     and record a digest-only checkpoint in `SqliteCheckpointStore`.
2. `NavGoalDomainModule` (`nav_module.py`):
   - Wraps `NavGoalGate` and `ZoneStateProvider`.
   - `hydrate()` hashes the canonical `ZoneSnapshot` and dynamically masks `dispatch_navigation_goal`
     when every candidate zone is obstructed or locked (leaving read-only `inspect_zones` available).
   - `validate()` runs Layer 1 `check_goal()`; `authorize()` submits through `NavGoalGate` and maps
     `Outcome.RELEASED` with a verified receipt to `PolicyDecision(allowed=True, ...)`.
3. `WorkcellDomainModule` (`workcell_module.py`):
   - Wraps `WorkcellGate` and `StateProvider`.
   - `hydrate()` hashes `CellSnapshot` and masks all write tools (`dispatch_manipulation`,
     `adjust_plc_setpoint`) whenever `loto_active` is true, any safeguard in `safeguards_ok` is false,
     or `mode == "maintenance"`, leaving read-only `inspect_cell` available.
   - Exposes only collaborative-application compliant operational tools; never exposes
     `mutate_safety_parameter`.
4. `SkillDomainModule` (`skill_module.py`):
   - Wraps `SkillGate` and `EnvelopeSlot`.
   - `hydrate()` hashes the active sensor/interlock snapshot and masks `dispatch_manipulation` during
     emergency stop, interlock trip, or missing human-separation evidence, leaving read-only
     `inspect_envelope` available.
   - `validate()` checks `GuardLimits` locally (speed/force/separation) and emits actionable steering so
     a planner can de-rate speed or force; `authorize()` delegates to `SkillGate.release_skill()`.

## 4. Dependency update

| Package | Old | New | Reason |
|---|---|---|---|
| `ramen-foundry` | `>=0.4.0,<0.5` | `>=0.5.0,<0.6` | `ramen_foundry.harness` (`BrainHarness`, `SqliteCheckpointStore`, `HttpOpenAiLlmAdapter`, `FoundryMemoryPort`) |

`ramen-foundry` 0.5.0 is additive: `ramen_foundry.harness` is lazy-loaded and does not import LangGraph,
while `core`, `templates`, `trial`, and `ramen-ai-core>=0.3.6,<0.5.0` remain unchanged.

## 5. Demo and verification

`demos/system2_harness_demo/cli.py` provides:
- `--local` (default): offline deterministic fake planner showing autonomous rerouting, speed de-rating,
  interlock tool masking, and checkpoint replay idempotency.
- `--keyed`: live OpenAI-compatible endpoint via `HttpOpenAiLlmAdapter` configured through CLI flags
  (`--llm-base-url`, `--llm-model`, `--llm-api-key-env`) with zero `.env` loading.

Offline tests cover Python 3.10 to 3.13 under the repository's autouse socket guard, `ruff`, `mypy --strict`,
`check_hygiene.py`, `check_file_sizes.py`, and `tests/term_scan.py`.
