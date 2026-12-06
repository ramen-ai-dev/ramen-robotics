# ramen robotics 3D governance simulator

Interactive 100vh Three.js + React Three Fiber 3D governance simulator wired to a localhost
Python bridge over `src/ramen_robotics/`. Every verdict comes directly from real local
pre-checks and live ramen ai evaluations with locally verified Schema V5 Ed25519 receipts.

## Included scenarios

1. **Industrial Workcell (`ramen_robotics.workcell_gate`)** — `CELL-PACK-03` lateral
   case-packing cell in a collaborative application (ISO 10218-2:2025 speed and separation
   monitoring), 6 Layer 1 local checks (`< 2 ms`) and 3 Layer 2 live cases + dossier export.
2. **Warehouse AMR Zone Gate (`ramen_robotics.ros2_bridge`)** — `AMR-SIM-01` navigating
   shared `aisle-C` under 5 `NavGoalGate` conditions + Live Custom Sandbox.
3. **Dual-System VLA Manipulation (`ramen_robotics.vla_guard`)** — `ARM-VLA-02` System 2
   `SkillGate` (60 s interactive `SkillEnvelope`) + System 1 `< 0.2 ms` `ChunkFilter`
   (`PASS`, `HOLD`/`CLAMP`, `KEEP_OUT`, `FORCE_EXCEEDED`, `ENVELOPE_EXPIRED`) + Live Custom Sandbox.
4. **Autonomous Mission & Curation (`ramen_robotics.mission_and_data`)** — `PLAT-G1` concave
   `PrismVolume` `MissionGate` (5 cases) + `TrajectoryCurator` screening synthetic episodes.

## Build and launch (binds strictly to `127.0.0.1`)

```bash
cd demos/simulator/frontend
npm install
npm run build
cd ../../..

# Offline Layer 1 local checks (0 network requests; live cases fail closed as HOLD_UNAVAILABLE)
python demos/simulator/server.py --local --open

# Keyless public trial (~10 live requests/day per network)
python demos/simulator/server.py --trial --open

# Production keyed mode (reads RAMEN_API_KEY from process environment only; never .env)
RAMEN_API_KEY="<your ramen ai api key>" python demos/simulator/server.py --keyed --open
```

Optional CLI flags: `--port 8780`, `--run-dir out/simulator`, `--block-store PATH`,
`--nav-bundle-id SLUG`, `--mission-bundle-id SLUG`, `--allow-trial-dossier`.

## Customising a scenario for your deployment (< 15 minutes)

Integrators and robotics engineering teams can adapt any scenario to a new site or policy
bundle without changing the simulator shell:

1. **Edit site geometry, limits, or rules** in `demos/simulator/scenarios/`:
   - Workcell profile, tooling, PLC envelopes, and issuers: `workcell_profile.py` & `workcell_cases.py`.
   - Warehouse corridors, `OperatingContext`, and authority issuers: `amr_cases.py`.
   - Manipulator `GuardLimits`, keep-out spheres, and skill proposals: `vla_cases.py`.
   - Outdoor concave `PrismVolume` polygons, energy reserves, and synthetic episodes: `mission_cases.py`.
2. **Point at your policy bundle slug** at launch:
   ```bash
   RAMEN_API_KEY="<your ramen ai api key>" python demos/simulator/server.py --keyed \
     --nav-bundle-id ramen__industrial_iot_actuation_invariance \
     --mission-bundle-id ramen__industrial_iot_actuation_invariance \
     --block-store out/simulator/blocks.sqlite3
   ```
3. **Verify and record paired clips**:
   - Use **Autoplay Scenario** to step sequentially through `Without Governance` → `With ramen robotics` (trial mode asks for confirmation before spending daily requests).
   - Use **Record Pair** (~8 s) or **Record Full** to download a 2D-composited `.webm` clip with a live title and status badge directly to your browser Downloads folder (outside git).
   - Open **Audit** to inspect locally verified Schema V5 Ed25519 receipts, hash-chained journals, and tamper-evident workcell dossiers.
