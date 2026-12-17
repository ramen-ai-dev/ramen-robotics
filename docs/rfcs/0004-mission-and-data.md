# RFC 0004: `mission_and_data`, mission gating and trajectory dataset curation

| Field | Value |
|---|---|
| Stage | 4 |
| Module | `src/ramen_robotics/mission_and_data/` |
| Status | Implemented (v1) |
| Builds on | `ramen_robotics.gate`, `ramen_robotics.vla_guard.geometry`, `ramen_robotics.workcell_gate` (journal and token check), `ramen_foundry.data` (`pip install -e ".[data]"`, optional) |

This RFC covers two extensions that reuse the gate and the receipt trail. Neither names a
platform, vehicle type or site: the code works for any mobile platform (ground, aerial, marine or
other) and any episode dataset.

## Part A: mission gating

A mobile platform receives missions, not manipulation segments: a route, a geofence, a payload,
an energy budget. Each mission, and each re-plan, is a dispatch boundary where the same rules
apply: evaluate the resolved mission before it is uploaded to the platform, release only on a
verified ALLOW, hold otherwise.

`MissionGate` follows the shape of `NavGoalGate`:

1. take one `PlatformSnapshot` from a `PlatformStateProvider`;
2. run the Layer 1 checks. Any finding holds the mission locally (`Outcome.LOCAL_BLOCK`, no
   request, no evaluation);
3. map the plan to the `dispatch_mission_plan` tool and dispatch it through `RoboticsGate` with
   `mission_policy(bundle_id)`. The host tool (a `PlanUploader`) runs only on a verified ALLOW;
4. journal the decision, hold or release, in a hash chain.

```python
class MissionGate:
    def __init__(
        self,
        gate: RoboticsGate,
        state: PlatformStateProvider,
        config: MissionGateConfig,
        *,
        journal_path,
        gate_id="mission",
        clock=time.time,
        operating_context=None,
    ) -> None: ...
    def submit(self, plan: MissionPlan) -> MissionDecision: ...
```

`dispatch_mission_plan` is registered through a custom `GatePolicy` (RFC 0005), the same way
`ros2_bridge` registers `dispatch_navigation_goal`. It needs no template upstream, and it never
goes through `dispatch_manipulation`. The caller names the bundle: mobile-navigation and mission
demos default to `ramen__amr_navigation_invariance` (OSHA 29 C.F.R. §§ 1910.22/178,
ISO 3691-4:2023, ANSI/ITSDF B56.5-2024), while
`mission_policy("ramen__industrial_iot_actuation_invariance")` remains supported as an explicit
override. Both `ramen__amr_navigation_invariance` and
`ramen__industrial_iot_actuation_invariance` are available on free BYOK Evaluation Access.

### Layer 1: local, deterministic, no network

| Finding | Check |
|---|---|
| `PLAN_INVALID` | finite numbers, non-blank ids, at least one waypoint |
| `MISSION_ID_REUSED` | a decided `mission_id` is never accepted again (survives a restart through the journal) |
| `GEOFENCE_UNKNOWN`, `FRAME_MISMATCH` | the plan names a geofence in the config catalog, in the same frame |
| `OUTSIDE_GEOFENCE`, `KEEP_OUT_INTERSECTION` | every segment of the route stays inside the keep-in volumes and out of the keep-out volumes, with the platform clearance added |
| `Z_LIMIT_EXCEEDED` | every waypoint lies between `z_floor_m` and `z_ceiling_m` |
| `SPEED_EXCEEDED`, `PAYLOAD_EXCEEDED`, `SEPARATION_BELOW_FLOOR` | the plan stays inside the platform envelope |
| `ENERGY_RESERVE` | available energy minus required energy is not below the reserve |
| `TELEMETRY_MISSING`, `TELEMETRY_STALE` | the platform snapshot exists and is fresh |
| `AUTHORITY_UNVERIFIED` | an Ed25519 mission-authority token from a pinned issuer, bound to the mission id, the platform id and the SHA-256 of the plan, verified with `Ed25519TokenVerifier` |

Geometry reuses `vla_guard.geometry` (`KeepOutSphere`, `KeepOutBox`, swept-segment tests). The
module adds the pieces that file lacks: keep-in containment, a concave polygon prism and
clearance inflation. Coordinates are in a local metric frame; geodetic input is converted by the
host.

### Layer 2: live evaluation

The payload carries only facts the local layer verified. The token never leaves the host: the
payload holds the issuer, sequence number and a short digest. In keyless trial mode a plan whose
request body would exceed 2,048 bytes is held locally and never truncated. Keyed mode has no such
cap. A module built on `RoboticsGate` gets the opt-in block candidate store (RFC 0006) with no
extra constructor argument; content-derived Layer 1 holds are recorded through
`RoboticsGate.record_local_block`.

## Part B: offline trajectory curation and episode review

Teleoperation and policy-rollout datasets carry episodes whose task text or annotations describe
unsafe behavior. Training on them teaches the hazard. `TrajectoryCurator` screens episodes before
training, in two layers.

1. **Layer 1 (local, no request).** Id and text checks, finite path samples, speed from the path
   and its time step, keep-out sweeps and workspace containment. A rejected episode costs no
   evaluation request.
2. **Layer 2 (live).** One of two backends behind `EpisodeEvaluator`:
   - `GateEpisodeEvaluator` (default for JSONL and CSV, standard library only) sends each
     episode through `RoboticsGate` with `episode_policy(bundle_id)`. Each decision is
     fail-closed, receipt-verified and journaled, so an interrupted run resumes without
     repeating requests. It supports the block candidate store.
   - `FoundryEpisodeEvaluator` (DataFrames, needs the `data` extra) calls
     `ramen_foundry.data.filter_dataframe` unchanged and adds no evaluation logic. It keeps a row
     only when the verdict is allowed and `receipt_verified` is true. From ramen foundry 0.3.0
     `filter_dataframe` fails closed on an unverified receipt by default
     (`require_verified_receipt=True`) and the evaluator never turns that off, so a batch with an
     unverified receipt is held whole as `RECEIPT_UNVERIFIED`.

Only the named text columns and the episode id are evaluated. Trajectory arrays stay local.

Every episode ends in one status: `KEPT`, `REJECTED_LOCAL`, `REJECTED_LIVE` or `HELD`. `HELD`
covers an episode that could not be evaluated or whose receipt did not verify; it is never
written to the curated output and is retried on a rerun. The curator writes the curated dataset
(rows unchanged), a manifest of every other episode with its codes, steering text and receipt id,
and a hash-chained journal.

```python
curate_episodes(episodes: pd.DataFrame, *, id_column, text_columns,
                bundle_id="ramen__industrial_iot_actuation_invariance",
                limits=None, client=None, trial=False) -> CurationReport
```

`pandas` is imported only when the foundry backend is used. Without the `data` extra the standard
library path works and the foundry backend raises an error that names the install command.

## Acceptance criteria

1. Part A: geofence, keep-out, envelope, energy, staleness, authority and id-reuse checks hold
   locally with zero requests (tested). The live path uses `dispatch_mission_plan` and never
   `dispatch_manipulation`.
2. Part B: the foundry backend calls `filter_dataframe` and adds no evaluation logic of its own;
   tests use the fake server. A row with `receipt_verified` false is never kept.
3. The standard library path runs with pandas absent (tested).
4. Neutrality: no platform, vehicle or site term appears in the module source, public names,
   fields or enum values (tested with `tests/term_scan.py`).
5. Example: curating a small synthetic episode index shipped with the demo (Apache-2.0).

## Resolved questions

- Mission payload contract: `dispatch_mission_plan` on a caller-named bundle, no upstream
  template. Mobile-navigation and mission demos default to `ramen__amr_navigation_invariance`
  (overridable via `--bundle-id` / `--mission-bundle-id`, including
  `ramen__industrial_iot_actuation_invariance`); the platform-neutral `curate_episodes` library
  helper retains `ramen__industrial_iot_actuation_invariance` as its backward-compatible default.
  Both `ramen__amr_navigation_invariance` and `ramen__industrial_iot_actuation_invariance` are
  available on free BYOK Evaluation Access.
- Dataset formats: JSONL, CSV (identifiers stay strings) and DataFrame. Parquet is out of scope.
- Pacing: the gate backend inherits the gate's request spacing. The foundry backend aborts the
  whole run on any failure, so keep trial batches within the daily allowance.
