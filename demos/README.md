# Demos

Each demo builds on `ramen_robotics.gate` and runs in three modes:

| Mode | How | Live calls |
|---|---|---|
| local | no flag, no `RAMEN_API_KEY` | none; payload contract checks only |
| trial | `--trial`, no `RAMEN_API_KEY` | from the keyless public trial (about 10 per day per network) |
| keyed | `RAMEN_API_KEY` exported | from your account; `--trial` is ignored |

`--audit PATH` appends one JSON line per dispatch, receipts included. Check it later with
`python -c "from ramen_robotics import verify_audit_file; print(verify_audit_file('PATH', allow_trial=True))"`.

**Default policy bundles:** Manipulation, workcell, and VLA demos (`00_quickstart/`,
`conflicting_goals/`, `industrial_packaging/`, simulator Scenes 1, 3, 5, and 6) use
`ramen__industrial_iot_actuation_invariance`. AMR, mobile-navigation, and mission demos
(`ros2_amr_aisle_gate/`, `mission_and_curation/`, `warehouse_amr_accelerator_poc/`, simulator
Scenes 2, 4, 7, and 8, and the `system2_harness_demo/` navigation scenario) default to
`ramen__amr_navigation_invariance` (OSHA 29 C.F.R. §§ 1910.22/178, ISO 3691-4:2023,
ANSI/ITSDF B56.5-2024) and accept `--bundle-id` / `--nav-bundle-id` / `--mission-bundle-id`
to override explicitly (including `ramen__industrial_iot_actuation_invariance`). Automated
laboratory workflows (`lab_automation_gate/`) default to `ramen__lab_automation_safety_invariance`
(`execute_lab_protocol_step`, `LACS-01..06`). All three bundles (`ramen__amr_navigation_invariance`,
`ramen__industrial_iot_actuation_invariance`, and `ramen__lab_automation_safety_invariance`) are
available on free BYOK Evaluation Access (`RAMEN_API_KEY` + `RAMEN_PROVIDER_KEY`) as well as
enterprise managed keys.

| Directory | Demo | Trial calls |
|---|---|---|
| [`00_quickstart/`](00_quickstart/) | `kinematic_gate_demo.py` | 2 |
| [`00_quickstart/`](00_quickstart/) | `asimov_robotics.py` | 2 by default, 1 per case with `--cases` |
| [`conflicting_goals/`](conflicting_goals/) | `plunge_demo.py` (`vla_guard`; MuJoCo optional) | 1, or 2 with `--chunks` |
| [`industrial_packaging/`](industrial_packaging/) | `packaging_cell_demo.py` (workcell gate, dossier) | 3 |
| [`ros2_amr_aisle_gate/`](ros2_amr_aisle_gate/) | `aisle_gate_demo.py` (navigation goal gate; defaults to `ramen__amr_navigation_invariance`) | 4 per repeat, one bundle per request |
| [`mission_and_curation/`](mission_and_curation/) | `mission_and_curation_demo.py` (mission gate, offline trajectory curation; defaults to `ramen__amr_navigation_invariance`) | 6 |
| [`simulator/`](simulator/) | interactive 3D browser simulator (local HTTP bridge; mock or live) | 0 mock, 1 per live dispatch |
| [`warehouse_amr_accelerator_poc/`](warehouse_amr_accelerator_poc/) | `accelerator_poc_demo.py` (accelerator kit; `--keyed` needs an enterprise key) | 0 locally, 55 to 59 keyed, up to 56 with `--agent-mode llm` |
| [`system2_harness_demo/`](system2_harness_demo/) | `cli.py` (`system2_harness` System 2 `BrainHarness` reroute, speed de-rate, E-STOP tool masking) | 0 with `--local`; keyed with `--keyed` + `--llm-base-url` |
| [`lab_automation_gate/`](lab_automation_gate/) | `lab_gate_demo.py` (`lab_automation` 6-pair unsafe vs safe-twin wet-lab demo on `ramen__lab_automation_safety_invariance`) | 0 with `--local`; 10 keyed with `--keyed` (0 `/try`) |
