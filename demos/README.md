# Demos

Each demo builds on `ramen_robotics.gate` and runs in three modes:

| Mode | How | Live calls |
|---|---|---|
| local | no flag, no `RAMEN_API_KEY` | none; payload contract checks only |
| trial | `--trial`, no `RAMEN_API_KEY` | from the keyless public trial (about 10 per day per network) |
| keyed | `RAMEN_API_KEY` exported | from your account; `--trial` is ignored |

`--audit PATH` appends one JSON line per dispatch, receipts included. Check it later with
`python -c "from ramen_robotics import verify_audit_file; print(verify_audit_file('PATH', allow_trial=True))"`.

| Directory | Demo | Trial calls |
|---|---|---|
| [`00_quickstart/`](00_quickstart/) | `kinematic_gate_demo.py` | 2 |
| [`00_quickstart/`](00_quickstart/) | `asimov_robotics.py` | 2 by default, 1 per case with `--cases` |
| [`conflicting_goals/`](conflicting_goals/) | `plunge_demo.py` (`vla_guard`; MuJoCo optional) | 1, or 2 with `--chunks` |
| [`industrial_packaging/`](industrial_packaging/) | `packaging_cell_demo.py` (workcell gate, dossier) | 3 |
| [`ros2_amr_aisle_gate/`](ros2_amr_aisle_gate/) | `aisle_gate_demo.py` (navigation goal gate) | 4 per repeat, one bundle per request |
| [`mission_and_curation/`](mission_and_curation/) | `mission_and_curation_demo.py` (mission gate, offline trajectory curation) | 6 |
| [`simulator/`](simulator/) | interactive 3D browser simulator (local HTTP bridge; mock or live) | 0 mock, 1 per live dispatch |
| [`warehouse_amr_accelerator_poc/`](warehouse_amr_accelerator_poc/) | `accelerator_poc_demo.py` (accelerator kit; `--keyed` needs an enterprise key) | 0 locally, 55 to 59 keyed, up to 56 with `--agent-mode llm` |
| [`system2_harness_demo/`](system2_harness_demo/) | `cli.py` (`system2_harness` System 2 `BrainHarness` reroute, speed de-rate, E-STOP tool masking) | 0 with `--local`; keyed with `--keyed` + `--llm-base-url` |
