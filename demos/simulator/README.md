# ramen robotics 3D governance simulator

Interactive 100vh Three.js + React Three Fiber 3D governance simulator wired to a localhost
Python bridge over `src/ramen_robotics/`. Every verdict comes directly from real local
pre-checks and live ramen ai evaluations with locally verified Schema V5 Ed25519 receipts.

## Build the frontend (one-time)

```bash
cd demos/simulator/frontend
npm install
npm run build
```

## Run the simulator (binds to `127.0.0.1` only)

```bash
# Offline Layer 1 local checks (0 network requests; live cases fail closed as HOLD_UNAVAILABLE)
python demos/simulator/server.py --local

# Keyless public trial (Layer 2 live evaluations, ~10 requests/day per network)
python demos/simulator/server.py --trial

# Production keyed mode (reads RAMEN_API_KEY from process environment only)
RAMEN_API_KEY="<your ramen ai api key>" python demos/simulator/server.py --keyed
```

Optional flags: `--port 8780`, `--run-dir out/simulator`, `--block-store PATH`,
`--allow-trial-dossier`, `--open`.

## V0 scope

- Scene 1: `CELL-PACK-03` Industrial Workcell (frozen-meal case packing in a collaborative
  application under ISO 10218-2:2025 speed and separation monitoring, backed by
  `ramen_robotics.workcell_gate`).
- Scenes 2 through 4 (`ros2_bridge`, `vla_guard`, `mission_and_data`) plug into the
  declarative scenario registry in Milestones 3 and 4 after V0 visual sign-off.
