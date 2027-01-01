# RFC 0005: gate policies, custom bundles and tool sets for `RoboticsGate`

| Field | Value |
|---|---|
| Stage | core |
| Module | `src/ramen_robotics/gate/` (`policy.py`, `engine.py`) |
| Status | Accepted for implementation |
| Builds on | `ramen_foundry.RamenToolNode`, `ramen_robotics.gate.RoboticsGate` |
| Used by | RFC 0003 (`ros2_bridge`), RFC 0002 multi-bundle routing, RFC 0004 mission gating |

## Problem

`RoboticsGate` composes `IndustrialAutomationAgent`, which fixes one bundle
(`ramen__industrial_iot_actuation_invariance`) and three tool names. Every module that needs a
different resolved tool call, such as a navigation goal, or a different policy bundle, would
have to copy the gate. RFCs 0002, 0003 and 0004 each name this as the missing core change.

## Design

A gate policy names the bundles that evaluate a call and the tools the host may register.

```python
Validator = Callable[[Mapping[str, Any]], str | None]  # field-level problem, never values

@dataclass(frozen=True)
class ToolSpec:
    name: str
    validator: Validator | None = None

@dataclass(frozen=True)
class GatePolicy:
    name: str
    bundle_ids: tuple[str, ...]      # at least one; the keyless trial needs exactly one
    tools: tuple[ToolSpec, ...]
    @classmethod
    def for_bundle(cls, bundle_id: str, tools: Iterable[str | ToolSpec], *, name: str = "custom") -> GatePolicy: ...
    @classmethod
    def industrial(cls) -> GatePolicy: ...

class RoboticsGate:
    def __init__(self, tools, *, config, ..., policy: GatePolicy | None = None) -> None: ...
```

### Engines

- `policy=None` (and `GatePolicy.industrial()`) keeps today's `IndustrialAutomationAgent` path
  unchanged, including its local `ManipulationDispatchPayload` check.
- Any other policy runs through `RamenToolNode` built directly:
  `bundle_ids` from the policy, `public_keys` passed explicitly, `llm_node=END` and
  `shadow_mode=False`. The explicit boolean wins over `RAMEN_SHADOW_MODE`, so a BLOCK is never
  turned into a pass.

### Order of checks for a custom policy

1. The tool must be registered. Otherwise `LOCAL_BLOCK`, no request. `RamenToolNode` would
   evaluate first and only then discover the missing tool.
2. The tool's validator runs. A returned problem, or an exception, is `LOCAL_BLOCK` with no
   request. Problem text is scrubbed before it is recorded.
3. The live evaluation, the independent Schema V5 receipt check, the deadline check and the
   release guard run exactly as for the default policy. Only `Outcome.RELEASED` runs the host tool.

A trial configuration with more than one bundle raises `GateConfigError` at construction, not
a hold on every call.

### Records

`GateDecision` gains a trailing optional `bundle_ids` field. Audit lines gain `bundle_ids` and
`policy` for every policy, default included. Both changes are additive: `verify_audit_file`
ignores unknown keys and no existing field changes.

### Out of scope

Per-tool bundle routing (`ToolSpec` can gain a `bundle_ids` override later) and any change to
receipt verification.

### Addendum: BYOK provider key pass-through

Free Evaluation Access and Starter/Professional tiers allow callers to pair `RAMEN_API_KEY`
with their own LLM provider key (`X-Provider-Key`, plus optional `X-Provider`). `GateConfig`
and `resolve_config()` accept optional `provider_key` (`repr=False`) and `provider_name` read
strictly from `RAMEN_PROVIDER_KEY` and `RAMEN_PROVIDER` in keyed mode only (rejected in trial
and local modes). `RoboticsGate` adds `provider_key` to `self._secrets` so it is scrubbed from
reasons, logs, audit lines, and `SqliteBlockStore` entries, and forwards both fields to
`IndustrialAutomationAgent` and `RamenToolNode` via `build_engine()`.

### Addendum: Audit parity, symlink-safe I/O, and identifier scrubbing

`AuditTrail.append()` creates parent directories with mode `0o700`, opens audit files with
`O_NOFOLLOW` and `O_BINARY` where supported, and enforces `fchmod(fd, 0o600)`.
`verify_audit_file()` enforces global uniqueness of `receipt.id`, rejects unevaluated records
claiming `RELEASED` or `executed=true`, and verifies record-to-receipt parity across `outcome`,
`executed`, `receipt_id`, `kid`, `receipt_class`, `receipt_verified`, and `tool_name`.
`RoboticsGate` scrubs `tool_call_id` and all hold reasons consistently across decisions, logs,
and JSONL audit records.

## Acceptance criteria

1. The existing test suite passes unchanged with `policy=None`.
2. A custom policy sends its bundle ids in the evaluation request and records them in the audit
   line and the decision.
3. An unregistered tool, a validator problem and a validator exception hold with zero requests.
4. `RAMEN_SHADOW_MODE=1` plus a BLOCK verdict does not run the host tool.
5. A receipt signed by another key, a replayed BLOCK receipt and a wrong payload hash hold as
   `HOLD_UNVERIFIED`. A late verified ALLOW is `HOLD_TIMEOUT`. Credentials never appear in a
   reason, a repr, a log record or an audit line.
6. A trial configuration with two bundles raises `GateConfigError`.

## Open questions

- Per-tool bundle routing for `WorkcellGate` (`ramen__shield_core_it` for data egress).
- Whether the default policy should move to the `RamenToolNode` engine in a later release.
