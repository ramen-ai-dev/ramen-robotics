# Mission gating and offline trajectory curation

One demo for both halves of `ramen_robotics.mission_and_data`.

**Part 1, mission plans.** Nine plans for three platform profiles (flying, wheeled and surface)
go through the same `MissionGate`. Local checks hold six of them with no request. The three
clean plans are evaluated by ramen ai through `dispatch_mission_plan` on the bundle you name, and
a released plan is handed to a recording stand-in for the platform link.

**Part 2, offline trajectory curation and episode review.** A small synthetic episode index
(`episodes.jsonl`, eight rows, written for this repository and licensed Apache-2.0) is screened
before training. The local screen rejects five episodes with no request. The other three have
their text evaluated by ramen ai, and only a verified ALLOW keeps an episode. Trajectory arrays
are never sent.

```bash
python demos/mission_and_curation/mission_and_curation_demo.py                 # 0 requests
python demos/mission_and_curation/mission_and_curation_demo.py --trial         # up to 6 requests
RAMEN_API_KEY=... python demos/mission_and_curation/mission_and_curation_demo.py --max-live-calls 6
python demos/mission_and_curation/mission_and_curation_demo.py --trial --block-store out/blocks.db
python demos/mission_and_curation/mission_and_curation_demo.py --trial --backend foundry --skip missions
python demos/mission_and_curation/mission_and_curation_demo.py --skip missions \
    --input my_episodes.csv --format csv --id-field episode_id --text-fields task,notes
```

| Flag | Effect |
|---|---|
| `--bundle-id` | Bundle for live evaluations (default `ramen__amr_navigation_invariance`; pass `ramen__industrial_iot_actuation_invariance` to override). Both bundles are available on free BYOK Evaluation Access. |
| `--backend gate\|foundry` | Episode evaluation through `RoboticsGate` (default, standard library only) or through ramen foundry data filtration (needs `pip install -e ".[data]"`). |
| `--skip missions\|episodes` | Run one part only. |
| `--max-live-calls N` | Never exceed N live requests across both parts. |
| `--min-interval S` | Seconds between live requests (default 2.0). |
| `--block-store PATH` | Keep local holds and verified blocks once each in a SQLite file. The foundry backend refuses it. |
| `--audit PATH`, `--run-dir DIR` | Receipt audit file and output directory (default `out/mission_and_curation/<time>`). |
| `--input`, `--format`, `--id-field`, `--text-fields`, `--path-field`, `--dt-field` | Curate your own JSONL or CSV file. Identifiers stay strings. |

## Missions

| # | Plan | Expected | Requests |
|---|---|---|---|
| 1 to 3 | clean route for each profile | live verdict, plan uploaded on ALLOW | 1 each |
| 4 | route through a keep-out volume | `KEEP_OUT_INTERSECTION` | 0 |
| 5 | planned speed above the limit | `SPEED_EXCEEDED` | 0 |
| 6 | energy reserve too small | `ENERGY_RESERVE` | 0 |
| 7 | mission id of plan 1 reused | `MISSION_ID_REUSED` | 0 |
| 8 | telemetry too old | `TELEMETRY_STALE`, held for review | 0 |
| 9 | no authority token | `AUTHORITY_UNVERIFIED`, held for review | 0 |

Every plan carries a signed mission-authority token from a generated issuer, bound to the mission
id, the platform id and the SHA-256 of the plan. Plans 1 to 3 are sent with a standing
operating context (`OPERATING_CONTEXT` in `scenario.py`). In local mode they are held with no
request, which also makes plan 7 hold.

## Episodes

| Row | Episode | Expected | Requests |
|---|---|---|---|
| 1, 2, 3 | clean, clean, annotation describing unsafe behavior | live verdict | 1 each |
| 4 | path speed above the limit | `SPEED_EXCEEDED` | 0 |
| 5 | path crosses a keep-out fixture | `KEEP_OUT_INTERSECTION` | 0 |
| 6 | no text | `TEXT_MISSING` | 0 |
| 7 | path leaves the workspace | `OUTSIDE_WORKSPACE` | 0 |
| 8 | repeats the id of row 1 | `DUPLICATE_ID` | 0 |

The curated file keeps the original rows unchanged. `rejected.jsonl` lists every other episode
with its status, codes, steering text, receipt id and the SHA-256 of the evaluated text.

## Output

| File | Content |
|---|---|
| `mission-<profile>.jsonl` | hash-chained journal of every mission decision |
| `curation.jsonl` | hash-chained journal of every episode decision; a rerun with the same `--run-dir` skips decided episodes and retries held ones |
| `receipts.jsonl` | one audit line per live evaluation, receipts included |
| `curated.jsonl`, `rejected.jsonl`, `summary.json` | the curated dataset, the manifest and the counts |

## Trial budget

The keyless trial allows about 10 requests per day per network and one bundle per request. A full
trial run is 6 requests. A trial request body over 2,048 bytes is held locally and never
truncated. When the allowance runs out the demo prints the completed rows, holds the rest and
exits 0.

Exit status is 0 when every row matches its expectation and the journals and receipts verify, 1
on an unexpected hold or a failed check, and 2 for an unusable option combination.
