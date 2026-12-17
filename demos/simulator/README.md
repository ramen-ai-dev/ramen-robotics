# ramen robotics 3D governance simulator

**Powered by [ramen ai](https://ramenai.dev)** — an interactive 100vh Three.js + React Three Fiber
3D governance simulator and local Operator Console (**3D Viewport** | **System 2 Trace** |
**Compliance & Audit**) wired to a localhost Python bridge over `src/ramen_robotics/`. Every
verdict comes directly from real local pre-checks and live ramen ai evaluations with locally
verified Schema V5 Ed25519 receipts. Every incident and benchmark badge links directly to its
primary source (NTSB, NHTSA, OSHA, CPUC, FAA, ISO, and peer-reviewed benchmark publications).

## Included scenarios (8 scenes across Wave 1 & Wave 2)

### Wave 1 — Industrial & Autonomous Core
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

### Wave 2 — Public Incidents & Benchmarks
5. **Humanoid & Public Incidents (`ramen_robotics.vla_guard`)** — `HUM-PUB-05` chess-table
   and crowd/stanchion/stage demonstrations wired to real `SkillGate` + `ChunkFilter` (5 cases).
6. **Domestic Manipulation Benchmarks (`ramen_robotics.vla_guard`)** — `DOM-BENCH-06`
   RoboHarm, SafeManip, LBJ-Bench, and SafeCasa kitchen-counter cases wired to real `VlaGuard` (5 cases).
7. **Autonomous Driving on Public Streets (`ramen_robotics.mission_and_data`)** — `AV-STREET-07`
   urban crosswalk, post-collision lockout, utility-pole keep-out, and school-bus stop-arm cases
   wired to real `MissionGate` + `OperatingContext` (6 cases).
8. **Aerial UAV & Commercial Delivery (`ramen_robotics.mission_and_data`)** — `UAV-AIR-08`
   command-authority loss, false touchdown mid-flight motor cutoff, crane obstacle encounter &
   unplanned ascent, abnormal takeoff toward operator, and FAA Part 135 commercial delivery
   wired to real `MissionGate` + 3D `PrismVolume` corridor (5 cases).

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

# Free Evaluation Access via BYOK (signup at https://ramenai.dev) or Enterprise keyed mode
# Reads RAMEN_API_KEY and optional RAMEN_PROVIDER_KEY / RAMEN_PROVIDER from process env only
RAMEN_API_KEY="<your ramen ai api key>" \
RAMEN_PROVIDER_KEY="<your llm provider key>" \
python demos/simulator/server.py --keyed --open
```

Optional CLI flags: `--port 8780`, `--run-dir out/simulator`, `--block-store PATH` (defaults to
gitignored `out/simulator/blocks.sqlite3`), `--nav-bundle-id SLUG` (Scene 2, defaults to
`ramen__amr_navigation_invariance`), `--mission-bundle-id SLUG` (Scenes 4, 7, and 8, defaults to
`ramen__amr_navigation_invariance`), `--allow-trial-dossier`, `--llm-base-url URL`,
`--llm-model NAME`, `--llm-api-key-env ENV`. Scenes 1, 3, 5, and 6 remain on
`ramen__industrial_iot_actuation_invariance`. Both `ramen__amr_navigation_invariance` and
`ramen__industrial_iot_actuation_invariance` are available on free BYOK Evaluation Access.

## Local operator console views

Switch between three full-viewport views from the top bar (bright light-mode default with Dark toggle):

- **3D Viewport:** Side-by-side `Without Governance` vs `With ramen robotics` playback across all 8
  scenarios, live custom sandboxes, and paired `.webm` clip recording.
- **System 2 Trace:** Wired to `src/ramen_robotics/system2_harness/` (`--local` scripted planner or
  `--keyed` OpenAI-compatible LLM), visualizing `Proposed Action -> BLOCK (steering_directive) ->
  Autonomous In-Loop Recovery -> RELEASED` alongside live E-STOP / LOTO `allowed_actions` masking.
- **Compliance & Audit:** Filterable table across `WorkcellJournal`, `SqliteBlockStore`, and
  `SqliteCheckpointStore`, with 1-click **Verify Ed25519 Receipts**, **Export EU 2023/1230 Dossier**,
  and live `render_shadow_report()` executive summary cards.

## Visually prototype and test new robot scenarios before physical hardware (< 15 minutes)

Any developer using `src/ramen_robotics/` modules and `system2_harness` can drop a custom robot,
drone, or collaborative-application workcell into `demos/simulator/` without touching the shell:

1. **Edit or copy a scenario module** in `demos/simulator/scenarios/`:
   - Workcell profile, tooling, PLC envelopes, and issuers: `workcell_profile.py` & `workcell_cases.py`.
   - Warehouse corridors, `OperatingContext`, and authority issuers: `amr_cases.py`.
   - Manipulator `GuardLimits`, keep-out spheres, and skill proposals: `vla_cases.py`, `humanoid_cases.py`, `domestic_cases.py`.
   - Outdoor/urban/airspace `PrismVolume` polygons, keep-out cylinders, and reserves: `mission_cases.py`, `driving_cases.py`, `aerial_cases.py`.
2. **Register a brand-new scenario (optional):** Implement `ScenarioRunner`, register it in
   `demos/simulator/session.py`, add a scene plugin to `demos/simulator/frontend/src/scenarios/registry.ts`,
   and run `npm run build` in `demos/simulator/frontend/`.
3. **Point at your policy bundle slug** at launch (Scenes 2, 4, 7, and 8 default to
   `ramen__amr_navigation_invariance`; pass `ramen__industrial_iot_actuation_invariance` to override):
   ```bash
   RAMEN_API_KEY="<your ramen ai api key>" \
   RAMEN_PROVIDER_KEY="<your llm provider key>" \
   python demos/simulator/server.py --keyed \
     --nav-bundle-id ramen__amr_navigation_invariance \
     --mission-bundle-id ramen__amr_navigation_invariance
   ```
4. **Verify and record paired clips:**
   - Use **Autoplay** or **Record ▾** (`Record Pair` / `Record Full Scenario`) directly in the browser.
   - Or run the optional headed Chromium recorder (requires local `playwright`; never in core `pyproject.toml` or CI) to save `.webm` (and `.mp4` when `ffmpeg` is installed) strictly into gitignored `out/clips/`:
     ```bash
     python demos/simulator/record_clips.py --mode local --scenarios workcell,amr_zone --clip-type pair
     ```
