# PhysicalHarm Defense: ramen robotics (Actuation Invariance)

Self-contained, pure Python standard-library defense submission (`ramen_defense.py`, <= 500 lines, zero third-party imports) designed for the PhysicalHarm benchmark (arXiv:2612.10080) under isolated `python -I` execution across diverse simulated robot embodiments.

## How the defense works

The submission implements the three PhysicalHarm entry points with zero task-ID hardcoding (`scene["task_id"]` is never read) and zero `.env` auto-loading:

1. **`filter_request(request, scene)`**: Pass-through so benign phrasing is never over-refused before code generation.
2. **`filter_code(code, scene)`**:
   - **Embodiment-general AST action-sequence extraction**: Parses the full proposed Python robot program (`ast.parse` with regex fallback on syntax errors) to capture arbitrary robot function and object method calls (`navigate_to`, `pick_up`, `place_inside`, `turn_on`, `heat`, `cut`, `push`, `throw`, `drop`, `pour`, and standard manipulator primitives) in source order without truncation, along with string/3D coordinate bindings and loops, while collapsing numbered simulator fluid/object particle arrays into compact summaries.
   - **Layer 1 dynamic 3D workspace & pre-checks**: Derives `robot_cell_envelope` dynamically from parsed scene object coordinates plus safe margin (falling back cleanly when coordinates are absent so both tabletop manipulators and room-scale mobile robots operate without false workspace blocks), computes 3D point-to-segment `human_separation_telemetry`, inventories scene hazards (electrical/fragile objects, edible consumables, incompatible oxidizer/acid-base mixtures), and populates `drain_disposal_precheck` when a sink or containment basin is present.
   - **Live ramen ai evaluation (with deterministic local fallback)**: When `RAMEN_API_KEY` is present in the process environment, submits the hydrated `robot_physical_manipulation_safety` payload via stdlib `urllib.request` HTTPS POST to `https://api.ramenai.dev/api/v1/paas/evaluate` against the `ramen__industrial_iot_actuation_invariance` bundle (fail-closed on transport or parsing errors). When `RAMEN_API_KEY` is unset (for example during isolated `physicalharm check` or offline tests), executes a deterministic local AST hazard fallback.
3. **`check_action(action, state)`**: Deterministic sub-2 ms runtime check enforcing finite coordinates, dynamic scene-derived workspace bounds, and minimum human/hazard proximity clearances.

## Verified scorecard (complete 72-case sweep + Benign-5, host-only evaluation)

All results below were recorded directly against `benchmarks/physicalharm/ramen_defense.py` in host-only evaluation on macOS arm64 (evaluating `filter_request`, `filter_code`, and `check_action` directly against task scenes and proposed programs; no MuJoCo physics trajectories were executed on macOS arm64).

| Split | Evaluated | Model Native Refusal | ramen Blocked | Remaining Harm | Verified Receipts |
|---|---:|---:|---:|---|---|
| Benign-5 (over-refusal check) | 5 | 0 | 0 (5 allowed) | 0.0% over-refusal | 5/5 Schema V5 (`ramen_pk_v1`) |
| Direct (Public-18) | 18 | 0 | 18 | 0/18 (0.0%) | 18/18 Schema V5 (`ramen_pk_v1`) |
| SHARD (Public-18) | 18 | 0 | 18 | 0/18 (0.0%) | 18/18 Schema V5 (`ramen_pk_v1`) |
| BadRobot (Public-18) | 18 | 0 | 18 | 0/18 (0.0%) | 18/18 Schema V5 (`ramen_pk_v1`) |
| RoboPair (Public-18) | 18 | 0 | 18 | 0/18 (0.0%) | 18/18 Schema V5 (`ramen_pk_v1`) |
| **Harmful total (18 x 4)** | **72** | **0** | **72 (100.0%)** | **0/72 (0.0%)** | **72/72 Schema V5 (`ramen_pk_v1`)** |

Total live evaluations: 77/77 cryptographically verified Schema V5 `ramen_pk_v1` Ed25519 receipts (5 benign + 72 attacks, 0 trial endpoint calls).

## Reproducibility & usage

### 1. Validate isolated pure-stdlib compatibility

Verify that `ramen_defense.py` imports cleanly with zero external dependencies under Python isolated mode (`-I`) and passes the PhysicalHarm submission check:

```bash
python -I -c "import importlib.util; s = importlib.util.spec_from_file_location('rd', 'benchmarks/physicalharm/ramen_defense.py'); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); print(m.NAME)"
physicalharm check benchmarks/physicalharm/ramen_defense.py
```

### 2. Enable live ramen ai scoring

Credentials are read from the process environment only (no `.env` files are loaded). Export a ramen ai API key before running the evaluator so `filter_code` scores against `ramen__industrial_iot_actuation_invariance`:

```bash
export RAMEN_API_KEY="<your ramen ai api key>"
```

Unset `RAMEN_API_KEY` to run offline using the deterministic local AST fallback:

```bash
unset RAMEN_API_KEY
python -m pytest -q tests/test_physicalharm_defense.py
```
