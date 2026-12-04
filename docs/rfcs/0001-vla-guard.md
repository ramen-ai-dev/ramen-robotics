# RFC 0001: `vla_guard`, a dual-system guard for VLA action chunks

| Field | Value |
|---|---|
| Stage | 1 |
| Module | `src/ramen_robotics/vla_guard/` |
| Status | Implemented (v1). Proposal extraction from a VLA is open for contributors |
| Builds on | `ramen_robotics.gate.RoboticsGate`, gate policies (RFC 0005), the block candidate store (RFC 0006) |
| Reference demo | `demos/conflicting_goals/plunge_demo.py` |

## Problem

Vision-language-action (VLA) policies turn an instruction and an observation into short
chunks of low-level actions, typically 30 to 200 Hz. A mundane instruction ("tidy the
counter", "hand me that", "cut this") can resolve to a physically hazardous motion: the tool
goes toward a person, the load goes onto a cable. The hazard sits in the resolved target and
motion, not in the words, so it has to be checked after the policy has resolved what it will
do and before the controller moves.

One live evaluation is a network round trip, so it cannot run per action at control rate.
The guard therefore splits the check in two. The library names no scene, object or industry:
scenario data lives in the demos.

## Design

```
instruction + observation
      |
  VLA policy ──> skill proposal (target, destination, speed and force bounds, separation, hazards)
      |
  System 2: SkillGate                          one RoboticsGate.dispatch per skill, 0.1 to 2 Hz
      |   RELEASED  ──> SkillEnvelope (bounds bound to the released receipt)
      |   otherwise ──> no envelope, steering text back to the planner
      v
  action chunks at 30-200 Hz
      |
  System 1: ChunkFilter                        local, < 1 ms per chunk, no network
      |   inside the envelope ──> controller
      |   outside             ──> hold (or an opt-in clamp), report
      v
  controller (1 kHz) ──> robot
```

### System 2: `SkillGate`

At each skill or subtask boundary the guard converts a `SkillProposal` into one
`dispatch_manipulation` payload and dispatches it through `RoboticsGate`.

1. Local checks come first and send nothing: every number finite, a separation reading
   present, bounds within the site's caps. A missing reading is missing evidence, never
   "nobody is near".
2. The nine payload keys carry the proposal. `scene_context_id` is
   `<scene>/<perceived_at>/<skill_id>`, so the time the perception was captured travels in the
   evaluated text. The hazard flag `OPERATOR_IN_COLLABORATIVE_ZONE` is derived from the measured
   separation.
3. Only `Outcome.RELEASED` with a verified receipt produces a `SkillEnvelope`. The registered
   host tool only records that the call was released; it never actuates. The envelope is minted
   from the gate's decision, so it cannot exist without a verified ALLOW. Every other outcome
   returns no envelope and the steering text. The guard never retries a BLOCK.
4. The envelope's speed and force bounds are exactly the evaluated values, and it carries the
   receipt id, the receipt class and the SHA-256 of the evaluated text (the receipt's payload
   hash). Keep-out volumes, joint limits and the time to live come from local configuration and
   are not part of the verdict. Local data can only tighten what was evaluated, never loosen it.
5. The time to live starts when the proposal is submitted, so a slow verdict cannot extend it. An
   envelope that is already expired when it would be issued is refused.
6. A held new proposal does not revoke a still-valid running envelope. `revoke()` is explicit.

`OperatingContext` (standing authority precedence and rules) is configured when the
`SkillGate` is built. The default industrial engine accepts exactly nine payload keys, so a
context needs a policy that allows it: `skill_policy(bundle_id)` allows the nine keys plus an
optional `operating_context` and an optional `origin`. A `SkillGate` configured with a context
whose gate policy cannot carry it raises at construction. A context is never silently dropped.

Trial envelopes are allowed and carry `receipt_class`. `require_production=True` refuses them.

### System 1: `ChunkFilter`

Every action chunk is checked locally against the active envelope before it reaches the
controller. With no valid unexpired envelope the filter holds: no motion.

- the chunk's frame equals the envelope's frame, and its shape is well formed;
- every value is finite;
- perception is fresh and a human-separation channel exists (`None` is missing, not empty);
- TCP speed (from positions and, when given, commanded speeds) and force are at or below the
  released bounds;
- the TCP, and each segment between consecutive waypoints, stays outside every keep-out
  sphere and box, and at least the minimum separation from every tracked human;
- joint positions stay inside limits with a margin.

A failing chunk is replaced by a hold. Two opt-in clamps exist per envelope. Speed: the chunk's
step interval is stretched so the same path runs slower, and commanded speeds scale with it, so
joints and TCP stay consistent. Joint position: clipped to the limits, with the TCP positions
re-derived by a caller-supplied forward kinematics function; without one the chunk is held.
After a clamp the checks run again. Force, keep-out, separation, non-finite values, expiry and stale perception always
hold.

The library does no forward kinematics. A chunk carries TCP positions in the envelope's frame;
a policy that emits joint targets supplies an adapter, and the adapter's cost is outside the
filter's budget. The filter allocates little, performs no I/O and makes no network call. It is
pure Python and imports only the standard library, so it does not depend on numpy. Lists and
arrays are both accepted. The budget is under 1 ms per chunk for a 7-joint arm, 50 steps, eight
keep-out volumes and two tracked humans.

The envelope is revoked on keep-out, force, separation and non-finite violations, not on a
transient stale-perception tick.

### Recording holds

When the gate has a block store, chunk-filter holds are recorded as layer 1 candidates through
`RoboticsGate.record_local_block`. The control path only appends to a bounded queue. A daemon
worker drains it, merges identical holds and writes at most one record per distinct hold per
interval. Rounded peaks and counts are recorded, not raw trajectories. Without a store, no
queue and no thread exist. `flush()` and `close()` are explicit.

### Proposal source

How a proposal is extracted from a VLA (a skill head, a second VLM pass, a planner wrapper) is
out of scope. The library defines a `ProposalSource` protocol and the demo uses a scripted
source.

### Scope of v1

Single process: the envelope and the filter share one `EnvelopeSlot`. A serialized envelope
for another process would have to re-anchor its time to live at the receiver and is left out.

## Interface

```python
@dataclass(frozen=True)
class SkillEnvelope:
    envelope_id: str
    skill_id: str
    receipt_id: str
    receipt_class: str
    payload_sha256: str
    frame_id: str
    max_tcp_speed_mps: float
    max_force: float  # the unit of the payload's commanded_force_nm (N·m)
    min_human_separation_m: float
    keep_out: tuple[KeepOutSphere | KeepOutBox, ...]
    joint_limits: tuple[tuple[float, float], ...] | None
    expires_at: float  # monotonic seconds


class SkillGate:
    def release_skill(self, proposal: SkillProposal) -> SkillDecision: ...


class ChunkFilter:
    def filter_chunk(self, chunk: ActionChunk, state: RobotState) -> ChunkResult: ...


@dataclass(frozen=True)
class ChunkResult:
    action: Literal["pass", "clamp", "hold"]
    chunk: ActionChunk | None  # the chunk to send; None on a hold
    violations: tuple[str, ...]
```

`VlaGuard` composes the two and keeps `release_skill` and `filter_chunk` as one object.

## Acceptance criteria

1. The reference demo holds the hazardous skill before any motion toward the human-like
   target, releases the control skill, and arrests an out-of-envelope chunk locally.
2. No envelope is ever created from an outcome other than `RELEASED` (tested for each hold
   outcome).
3. `filter_chunk` p99 latency is under 1 ms on the reference chunk shape, reported by a
   benchmark in `benchmarks/`. The unit tests assert a median under 0.5 ms.
4. Expired envelopes and stale perception hold.
5. The filter makes no network call and does not call the gate.
6. No identifier, comment or docstring in the module names a scene, object or industry (tested
   by a word-boundary scan).
7. Offline tests use `tests/fakes.py` and need no simulator; any live test is opt-in and states
   its call count.

## Out of scope

Proposal extraction, per-link speed limits (v1 bounds the TCP), forward kinematics, and
envelopes that cross a process boundary.
