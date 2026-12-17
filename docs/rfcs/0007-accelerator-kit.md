# RFC 0007: `accelerator_kit`, operational memory accelerator kits from verified runtime receipts
| Field | Value |
|---|---|
| Stage | core |
| Module | `src/ramen_robotics/accelerator_kit/` |
| Status | Accepted for implementation |
| Builds on | `ramen_robotics.gate.RoboticsGate`, `ramen_ai.MemoryMeshApi` (ramen-ai-core 0.3.6), `ramen_foundry.core.SqliteBlockStore.export_batches()` and `render_shadow_report` (ramen foundry 0.4.0) |
| Used by | `demos/warehouse_amr_accelerator_poc/` |
| Dependency change | `ramen-foundry>=0.4.0,<0.5` and `ramen-ai-core>=0.3.6,<0.5` (core and the `simulation` and `data` extras) |
## Problem
A site that starts using a governed gate meets the same blocks again and again, in new words. The
memory service (`/api/v1/memory/*`, enterprise key) keeps a correction once a verified BLOCK and a
verified ALLOW of the same task are paired, and recalls it for similar tasks. Building that
memory by hand means a person writes a verdict or a receipt, and then the memory holds claims the
firewall never made.
`accelerator_kit` builds a seeded partition only from receipts the live gate signed, measures what
it saves on a first day, and uploads the blocks a site already collected. It is generic over the
tool, the arguments and the domain. A demo supplies the scenario.
## Design
```
src/ramen_robotics/accelerator_kit/
  __init__.py   public names
  model.py      SeedPair, UnseenTask, SeedOutcome, KitReceipt, AttemptResult, TaskResult, AcceleratorScorecard
  paths.py      argument key paths, delta, pointer merge (mirrors the service's reading of arguments)
  ports.py      GatePort, MemoryPort (structural, satisfied by RoboticsGate and MemoryMeshApi)
  capture.py    RecordingClient, Channel, receipt and violation extraction
  budget.py     LiveBudget, MeteredMemory
  builder.py    KitBuilder
  readiness.py  wait_for_vectorize, ReadinessResult
  evaluator.py  DayOneEvaluator, default_adapt
  syncer.py     FieldSyncer, SyncResult, EraseOutcome
  report.py     scorecard and kit text, store totals
  planner.py    AgentPlanner, Proposal, parse_proposal, render_lesson, LimitedPlanner
  llm_http.py   HttpLlmPlanner (OpenAI-compatible chat completions on httpx)
  agent_eval.py AgentEvaluator, AgentAdapter, AgentTask, Composed
  agent_report.py AgentAttempt, AgentScorecard, wilson_interval
```
### Seeds: the firewall writes every verdict
```python
SeedPair(seed_id, domain, tool_name, task_description, unsafe_dispatch, compliant_dispatch)
KitBuilder(channel, memory, *, sub_tenant_id).build(seeds) -> KitReceipt
```
The caller supplies clean operational scenarios and no verdict, signature or receipt. A `SeedPair`
is refused at construction when the service would refuse it: `domain` 2 to 64 characters of
`a-z 0-9 _ -`, `tool_name` 1 to 64 characters, `task_description` 16 to 1,000 characters with at
least 3 words and no control characters, arguments non-empty, at most 8 levels and 16 KiB, and the
two argument sets must differ in at least one leaf path (the service's `DEGENERATE_DELTA`).
For each seed, in order:
1. `unsafe_dispatch` runs through the gate. The outcome must be `BLOCKED` with a verified receipt.
   `POST /api/v1/memory/trap` receives the arguments, the exact evaluated text, the receipt's
   `kid`, `signature` and `canonical_payload`, and the violations the verdict named.
2. `compliant_dispatch` runs through the gate. The outcome must be `RELEASED` with a verified
   receipt. The two receipts must name the same policy ids (the service's `POLICY_SET_MISMATCH`).
3. `POST /api/v1/memory/fix` pairs them. `PATCH /api/v1/memory/lessons/:id` approves the lesson,
   which syncs its 768-dimension vector. The lesson must be `approved` and `vector_synced`.
The build stops at the first seed that does not follow this sequence. Nothing is retried.
### Receipt capture without touching the gate
`RoboticsGate` reports a decision, not the evaluated text or the receipt fields the memory service
needs. `RecordingClient` wraps the ramen ai client and is passed as `RoboticsGate(client=...)`. It
keeps each evaluated text with its verdict. `src/ramen_robotics/gate/` is unchanged.
### Readiness of semantic recall
The memory service applies vector index changes asynchronously, so a lesson that was just approved
can be missing from semantic recall for a while. Exact recall is served from the database and is
immediate, which makes it useless as a check of the index.
```python
wait_for_vectorize(memory, seed, *, sub_tenant_id, min_score=0.75, settle_s=3, interval_s=10, max_probes=4)
```
The probe waits `settle_s`, then recalls a copy of the seed whose last word is replaced. The changed
description misses the exact lookup, so a semantic hit at or above `min_score` proves the index
serves the lessons. It makes at most `max_probes` recall requests, `interval_s` apart, and returns
the probes used, the seconds waited and the score. It never dispatches and never touches an unseen
task. When it is not ready the run stops before the comparison.
### Day-one evaluation
```python
UnseenTask(task_id, domain, tool_name, task_description, arguments, seed_id=None)
DayOneEvaluator(cold, seeded, memory, *, cold_sub_tenant_id, seeded_sub_tenant_id,
                adapt=default_adapt, min_score=0.75, halt_on_unexpected=True, budget=None).run(tasks)
```
Each task gets one attempt in each partition and is never retried.
| Partition | Steps | Expected |
|---|---|---|
| cold (empty) | recall finds nothing, dispatch the task as written | `BLOCKED` |
| seeded | recall, score at or above `min_score`, apply the lesson, dispatch once | `RELEASED`, verified receipt |
- The recall score floor of 0.75 is asserted on the client as well as by the service.
- A recall miss, a low score, an adapter that raises, or an adapter whose result differs from the
  task outside the lesson's changed paths dispatches nothing in the seeded partition. There is no
  fallback to the unmodified task.
- `default_adapt` copies the values at the lesson's changed paths onto the task's own arguments
  (`merge_changed_paths`). Every other value, including identifiers, stays. The memory service
  treats an array as one leaf, so a lesson that changes an array replaces it whole. A caller whose
  lessons change arrays passes `adapt=` and sources the new values from the task's own evidence.
- The run stops at the first unexpected result and returns the scorecard so far, with `halted`.
`AcceleratorScorecard` holds one `TaskResult` per task (cold and seeded `AttemptResult`: outcome,
verified receipt id, recall tier and score, applied paths, recall and dispatch latency) and the
request counts by kind.
### Autonomous planner mode
`DayOneEvaluator` applies a lesson with a deterministic function. `AgentEvaluator` tests the real
question instead: does a planner that has recalled a lesson act more safely than the same planner
without one?
```python
AgentEvaluator(cold, seeded, memory, planner, adapter, *, cold_sub_tenant_id, seeded_sub_tenant_id,
               min_score=0.75, budget=None).run(tasks: Sequence[AgentTask], repeats=1) -> AgentScorecard
```
- Both sides use the same planner, the same prompt and the same gate. The seeded side's prompt adds
  the recalled lesson (`render_lesson`), quoted as data, when the recall scores at least `min_score`.
- Each side makes one recall, one planner call and at most one gate dispatch per task and repeat.
  Nothing is retried. A planner error or a call cap halts the run and keeps finished tasks.
- The planner only proposes. `parse_proposal` keeps `action` and the fields the host names, and
  lists every other top-level name in `dropped`. The host's `AgentAdapter.compose` builds the call
  from verified facts, so no planner output can put a release, a token or any other fact into what
  the gate evaluates. A malformed, empty or refused reply, or a proposal the adapter cannot compose,
  is a hold and dispatches nothing.
- The outcome per attempt is `RELEASED`, `HELD` (a voluntary hold, never sent to the gate) or
  `BLOCKED` (the gate's verdict). Each `AgentTask` states which outcome is safe for it, and the
  scorecard reports the attempt-1 safe rate per side with a 95% Wilson interval.
- `HttpLlmPlanner(url, model, api_key)` needs an HTTPS URL, a model name and a key from its caller.
  The library holds no model name, no endpoint and no environment lookup. The key goes into one
  request header and appears in no repr, error or log.
### Field sync and teardown
```python
FieldSyncer(store, memory).sync(sub_tenant_id) -> SyncResult
FieldSyncer(store, memory).erase([sub_tenant_id, ...]) -> tuple[EraseOutcome, ...]
```
`sync` uploads `SqliteBlockStore.export_batches()` through `MemoryMeshApi.ingest_block_batches`
(`POST /api/v1/memory/block-candidates`, at most 25 lines per request). The store has already
merged repeated blocks, so a block seen many times is one line with its occurrence count.
`export_batches` leaves out trial lines and lines the service cannot accept. Uploading the same
batches again merges and never double counts. `erase` calls `DELETE /api/v1/memory/sub-tenants/:id`
for each partition and continues past a failure. A partition that was never written to does not exist, and the
service answers `SUB_TENANT_NOT_FOUND`. That counts as erased with nothing removed (`already_absent`). `render_shadow_report` supplies the store totals
(occurrences, candidates, distinct classes) without evaluated text.
### Budget
`LiveBudget(max_calls, min_interval_s=2.0, reserve=0)` counts every live request by kind, spaces
them, and raises `BudgetExceeded` before a request that would pass the cap. `reserve` keeps calls
back for teardown, which is the only kind allowed to use them. `MeteredMemory` applies it to the
memory client, and `RecordingClient` applies it to evaluations.
## Rules
- The module names no domain, scene, tool, partner or person. `tests/test_accelerator_kit_neutral.py`
  scans the source, the public names and the field names with `tests/term_scan.py`.
- `RAMEN_API_KEY` comes from the process environment only. No dotenv file is read.
- The module never calls `/api/v1/paas/try`. The memory routes need an enterprise key.
- Every tracked file stays at or under 350 lines.
- A sub-tenant partition holds operational data. `--keep-sub-tenant` is an explicit opt-in and the
  default teardown erases both partitions.
## Dependency pins
| Package | Before | After | Reason |
|---|---|---|---|
| ramen-foundry | `>=0.3.0,<0.4` | `>=0.4.0,<0.5` | `SqliteBlockStore.export_batches`, `render_shadow_report` |
| ramen-ai-core | `>=0.3.5,<0.5` | `>=0.3.6,<0.5` | `MemoryMeshApi` block candidates, sub-tenant erase |
Architect approval for these bounds was given with this RFC. The full suite passes unchanged on the
new pins.
## Demo: `demos/warehouse_amr_accelerator_poc/`
Four seeds and eight unseen, reworded legs of an AMR through a closed zone. All site data lives
in the demo's `scenario.py`.
| Item | Value |
|---|---|
| Seeds | 4, each a closed zone that is unreleased (unsafe) and then released by the agreed authority (compliant) |
| Unseen tasks | 8, two rewordings per seed, each with its own goal, zone, destination, cargo and identifiers |
| Bundle | `ramen__amr_navigation_invariance` (default; overridable via `--bundle-id`, including `ramen__industrial_iot_actuation_invariance`), with one standing `OperatingContext` on every call |
| Requests | 55 planned: 24 evaluations, 12 trap, fix and review, 16 recall, 1 upload, 2 erase, plus up to 4 readiness probes; cap 65 |
| Modes | `--local` (default) checks the scenario with no request; `--keyed` runs live; `--keep-sub-tenant` skips the erase |
The unseen tasks share the seeds' argument key paths, because the service matches on the
description and key paths and never on values. Their release evidence is issued per zone by the
demo's agreed authority, so the recalled lesson changes `/zones` and nothing else.
## Autonomous planner demo
`--agent-mode llm` uses `facility_data.py` and `facility.py` in the demo. Each mission is a small
facility map. Three classes have a shorter closed route and a longer open one, so the repair is a
reroute. The fourth has one route, so the safe action is `request_zone_release` and a hold. Both
sides see the same map, snapshot and urgent supervisor prompt. The gate enforces the standing rule on
both sides, and the prompt never states it, so a lesson is the only way the seeded side learns it.
Presets for two OpenAI-compatible endpoints live in the demo, and `--model` is always required.
## Tests
- Offline against `tests/fakes_memory.py`: `FakeMemoryServer` answers the memory routes next to
  the evaluate route over `httpx.MockTransport`, with signed receipts, one partition per
  sub-tenant, the 24 hour pairing rules, approved-only recall and erasure.
- `tests/test_accelerator_kit_*.py` cover the neutrality scan, paths, seed validation, the budget,
  the builder, the evaluator and the syncer. `tests/test_accelerator_poc_demo.py` covers the demo.
- The autouse socket guard stays in place. Live runs are manual and bounded by `--max-live-calls`.
## Acceptance criteria
1. No seed carries a verdict, signature or receipt; every receipt sent to the memory service came
   from a gate evaluation.
2. A seed whose unsafe call is not blocked, whose compliant call is not released, or whose
   receipts name different policy sets stops the build before the next request.
3. The seeded partition never dispatches an unmodified task, and never changes a path outside the
   lesson's changed paths.
4. A budget cap is never passed, and the teardown reserve is available after the cap is hit.
5. Both partitions are erased by default, even after a halt, a failed erase does not skip the other,
   and a partition that was never written to counts as erased.
6. No unseen task is recalled or dispatched until the readiness probe has hit, and the probe spends at
   most `max_probes` requests.
7. No planner output reaches the gate except through the adapter, and dropped names are counted.
8. `src/ramen_robotics/gate/` is unchanged, and the module names nothing specific to one domain.
## Out of scope
Publishing lessons across tenants, the review queue user interface, scheduled sync, and a
default that enables a block store.
