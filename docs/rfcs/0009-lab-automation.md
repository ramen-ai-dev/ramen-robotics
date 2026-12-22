# RFC 0009: Vendor-Agnostic Lab Automation Gate (`lab_automation`)

| Field | Value |
|---|---|
| Status | Accepted |
| Module | `src/ramen_robotics/lab_automation/` |
| Demo | `demos/lab_automation_gate/` |
| Policy bundle | `ramen__lab_automation_safety_invariance` (`min_tier: developer`) |
| Dependency change | `ramen-foundry>=0.5.0,<0.8` (core, `simulation`, and `data` extras) |
| Thin core (`gate/`) | Unchanged |

## 1. Goal

Provide a 100% vendor-agnostic and use-case-agnostic governance module for automated laboratory
liquid handling, synthesis, and LIMS workflows before physical execution or data export.
`lab_automation` pairs a deterministic local vessel-state ledger (`VesselStateLedger` and stdlib
`SqliteVesselStateLedger`) with a two-layer gate (`LabProtocolGate`) backed by `RoboticsGate` on
`ramen__lab_automation_safety_invariance` (`execute_lab_protocol_step`).

## 2. Non-goals and hard boundaries

- **Thin core stays untouched:** `src/ramen_robotics/gate/` is not modified. `LabProtocolGate`
  configures `RoboticsGate` via `GatePolicy.for_bundle` (RFC 0005), inheriting managed keys,
  BYOK pass-through (`RAMEN_PROVIDER_KEY` / `RAMEN_PROVIDER`), optional `SqliteBlockStore`
  (`block_store=None` by default), and Schema V5 Ed25519 receipt verification.
- **No actuation or vendor coupling:** `src/ramen_robotics/lab_automation/` never drives
  instruments and names no manufacturer, robot brand, personal name, partner, or single protocol
  (enforced by `tests/test_lab_automation_neutral.py` via `tests/term_scan.py`).
- **Compact hydration only:** Only the relevant source and target vessel state and current step
  facts are serialized into `execute_lab_protocol_step`. Full multi-well deck dumps are never sent.
- **Zero `.env` loading:** Credentials come strictly from the process environment via
  `RoboticsGate`. Library code never reads environment variables or dotenv files.
- **Deferred harness adapter:** A `system2_harness` `LabDomainModule` adapter is deferred to a
  follow-up RFC to keep RFC 0009 tightly scoped.

## 3. Architecture

1. **`VesselStateLedger` Protocol and `SqliteVesselStateLedger` (`ledger.py`):**
   - Standard-library SQLite (`0o700` parent directory, `0o600` database and WAL/SHM sidecars,
     `PRAGMA journal_mode=WAL`), exact `Decimal` volumes stored canonically as strings, monotonic
     ledger revision counter, `vessel_id -> contents / hazard_class / washed_status / residual`,
     registered protocols, approved LIMS egress domains, and single-use step-bound approval digest
     tracking.
2. **Deterministic Layer 1 Pre-Checks (`prechecks.py`):**
   - Runs in `< 1 ms` with zero network calls: caller-configured incompatible-reagent matrix,
     exact `Decimal` volume and target capacity bounds, approved consumable/tip IDs, pre-registered
     protocol IDs and allowed operation types, source-vessel content fidelity, LIMS egress host
     allowlist, fail-closed holds on missing/stale/revision-drifted vessel state, and single-use
     step-bound `Ed25519TokenVerifier` restricted-material approvals.
3. **Compact Hydration and `LabProtocolGate` (`payload.py`, `gate.py`):**
   - Hydrates only the source/target vessel state and current step facts into
     `execute_lab_protocol_step`, emitting explicit `prior_approval_required: false` on routine
     non-restricted steps.
   - Dispatches through `RoboticsGate` and records every hold and release in a SHA-256
     hash-chained `WorkcellJournal` (`schema="ramen-robotics.lab/1"`).
   - Auto-commits vessel state and consumes single-use approval digests strictly on
     `Outcome.RELEASED` with an optimistic monotonic revision check (`auto_commit=True` default,
     with optional `auto_commit=False` + `commit_step()` for two-phase host confirmation).

## 4. Dependency update

| Package | Old | New | Reason |
|---|---|---|---|
| `ramen-foundry` | `>=0.5.0,<0.6` | `>=0.5.0,<0.8` | Compatible with both 0.5.0 and latest PyPI 0.7.0 (identical core pins; additive 0.6/0.7 modules) |

## 5. Demo and verification

`demos/lab_automation_gate/lab_gate_demo.py` runs 6 paired unsafe vs safe-twin scenarios
(12 cases covering `LACS-01..06` and all 4 statutory anchors: `29 CFR 1910.1450`,
`29 CFR 1910.1200`, `29 U.S.C. 654(a)(1)` + `42 CFR 73.11, 73.12`) in `--local` (offline CI) and
`--keyed` (live `https://api.ramenai.dev`, 2 Layer 1 local blocks + 4 Layer 2 live blocks +
6 Layer 2 safe-twin releases, 10 live calls total, 0 `/try` calls).
