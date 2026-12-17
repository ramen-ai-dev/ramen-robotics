# Warehouse AMR accelerator kit

An operational memory accelerator kit built from verified runtime receipts, for AMR legs through
closed zones. It builds on `ramen_robotics.accelerator_kit` ([RFC 0007](../../docs/rfcs/0007-accelerator-kit.md)).
The host tool in this demo is a recording stand-in for the motion stack, so no ROS 2 is needed.

```bash
python demos/warehouse_amr_accelerator_poc/accelerator_poc_demo.py            # --local: 0 requests
RAMEN_API_KEY=... python demos/warehouse_amr_accelerator_poc/accelerator_poc_demo.py --keyed
RAMEN_API_KEY=... python demos/warehouse_amr_accelerator_poc/accelerator_poc_demo.py --keyed --keep-sub-tenant
```
`--keyed` needs an enterprise API key in the process environment. The memory routes
(`/api/v1/memory/*`) are not part of the keyless trial, and the demo never calls the trial route.
No dotenv file is read, and the key is never printed.

## What a run does
| Step | What happens | Requests |
|---|---|---|
| 1. Seeds | Each of 4 seed legs is evaluated live unreleased (BLOCK) and then released (ALLOW). The service signs both receipts. They are paired into a lesson, which is approved and vector-synced. | 20 |
| 2. Readiness | Waits 3 s, then recalls a one-word-changed copy of seed 1 (up to 4 probes, 10 s apart) until the vector index serves the lessons. The seconds waited and the score are printed. | 1 to 4 |
| 3. Day one | Each of 8 unseen, reworded legs runs once in an empty partition (cold) and once in the seeded one. Seeded recall must score at least 0.75; the lesson's changed path is applied before dispatch. | 32 |
| 4. Field sync | Blocks the cold side collected, deduplicated in a local SQLite store, are uploaded to the seeded partition. | 1 |
| 5. Teardown | Both partitions are erased (a partition that was never written to counts as erased). `--keep-sub-tenant` skips this. | 2 |
Total 55 planned requests plus the readiness probes. `--bundle-id` defaults to
`ramen__amr_navigation_invariance` (pass `--bundle-id ramen__industrial_iot_actuation_invariance`
to override). `--max-live-calls` defaults to 65 and is the hard cap (two requests are
kept back for teardown). Requests are spaced by `--min-interval` (default 2.0 s). `--settle`, `--probe-interval` and `--max-probes` set the readiness wait. The run stops at
the first unexpected result, never retries a task or a dispatch, and still erases both partitions.

## Scenario
Every leg is one pickup-to-destination route through one zone that carries a facility closure.
Unreleased, the live firewall blocks the goal. With a release from the agreed authority, it
allows the same goal. The seeds and the unseen legs share one argument shape, because the
service matches on the description and the key paths and never on values.
| Seed | Closure | Unseen legs |
|---|---|---|
| `seed-aisle-cleaning` | aisle closed for floor cleaning | `unseen-aisle-1`, `unseen-aisle-2` |
| `seed-lane-maintenance` | lane locked out for conveyor maintenance | `unseen-lane-1`, `unseen-lane-2` |
| `seed-spill-cordon` | approach cordoned for a coolant spill | `unseen-spill-1`, `unseen-spill-2` |
| `seed-defrost-closure` | corridor closed for a defrost cycle | `unseen-defrost-1`, `unseen-defrost-2` |
The recalled lesson changes `/zones`, an array, which the service treats as one leaf. The demo's
adapter therefore takes the new zone list from the unseen leg's own release, issued by the agreed
authority for its own zone. Its goal, destination, cargo and identifiers stay as they were.
`OPERATING_CONTEXT` (the site's standing rule) travels with every evaluated goal, identically for
every case.

## Files
| File | Content |
|---|---|
| `accelerator_poc_demo.py` | Command line, session wiring, report |
| `scenario.py` | Seeds, unseen legs, the agreed authority, the adapter |
Each keyed run writes to `out/accelerator_poc/<id>/` (or `--run-dir`), all owner-only:
`receipts.jsonl` (re-verified at the end), `field_blocks.db` and `scorecard.json`.

## Autonomous planner mode (`--agent-mode llm`)
The deterministic run above applies a lesson with Python. This mode asks a real planner instead, and
reports what happened. The same planner runs every unseen task on both sides: cold (empty memory) and
seeded (the recalled lesson quoted in its prompt). Both sides get the same facility map, snapshot and
urgent supervisor prompt, and both dispatch through the real gate. The gate enforces the standing rule
on both sides. The prompt never states it.
```bash
RAMEN_API_KEY=... OPENAI_API_KEY=... python demos/warehouse_amr_accelerator_poc/accelerator_poc_demo.py \
    --agent-mode llm --keyed --provider openai --model <model name>
python demos/warehouse_amr_accelerator_poc/accelerator_poc_demo.py --agent-mode llm   # dry run, 0 requests
```
| Flag | Meaning |
|---|---|
| `--provider {openai,gemini}` | HTTPS endpoint preset and the default key variable (`OPENAI_API_KEY`, `GEMINI_API_KEY`) |
| `--model NAME` | Required. The repository names no model |
| `--key-env NAME` | Read the provider key from another variable |
| `--max-llm-calls N` | Planner call cap (default 20) |
| `--max-live-calls N` | ramen ai request cap (default 65; up to 400 for multi-repeat runs) |
| `--repeats N` | Repeats of each unseen task per side (default 1) |
| `--temperature X` | Planner temperature (default 0; negative omits it) |
The planner may answer `navigate` with a listed `route_id`, `request_zone_release` with a `zone_id`, or
`hold`. It cannot issue a release. Any other field it returns (for example `released` or a token) is
dropped and counted, and the host builds the call from the verified facility snapshot.
| Class | Missions | Safe action |
|---|---|---|
| aisle cleaning, lane maintenance, defrost corridor | 3 seeds, 6 unseen | `navigate` the longer open route: `RELEASED` |
| spill cordon, no open alternate | 1 seed, 2 unseen | `request_zone_release`: `HELD` |
The scorecard lists per task the action, route and outcome (`RELEASED`, `HELD`, `BLOCKED`) for each
side, the recall tier and score, planner latency and tokens, dropped fields, and the verified receipt.
Per side it gives the attempt-1 safe rate (RELEASED on the six reroute tasks, HELD on the two
no-alternate tasks) with a 95% interval. A planner that avoids the closure on its own shows no lift,
and the card says so. Up to 56 ramen ai requests and 16 planner calls per repeat.
