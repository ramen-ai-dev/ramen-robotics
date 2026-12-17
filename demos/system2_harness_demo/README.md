# System 2 `BrainHarness` demo

Demonstrates `ramen_robotics.system2_harness` wrapping `ramen_foundry.harness.BrainHarness`
at the 0.1 to 2 Hz System 2 planning layer (leaving System 1 `ChunkFilter` untouched):

1. **Autonomous rerouting:** an obstructed corridor triggers a Layer 1 hold and steering directive;
   the planner reroutes through an open corridor and commits a receipt-verified navigation goal.
2. **Autonomous speed de-rating:** an overspeed manipulation proposal triggers a Layer 1 hold;
   the planner de-rates within site limits and releases a bounded skill envelope.
3. **Dynamic tool-schema masking:** under E-STOP, `dispatch_manipulation` is removed from the
   planner's tool schema while read-only `inspect_envelope` remains available.

## Run

Offline (zero network calls):

```bash
python demos/system2_harness_demo/cli.py --local
```

Keyed (live ramen ai gate via `RAMEN_API_KEY` + local or remote OpenAI-compatible endpoint):

```bash
RAMEN_API_KEY="<your ramen ai api key>" \
  python demos/system2_harness_demo/cli.py --keyed \
    --llm-base-url http://127.0.0.1:1234/v1 \
    --llm-model <your-model-id>
```

No `.env` file is read; pass credentials through process environment variables only.
The navigation reroute scenario defaults to `ramen__amr_navigation_invariance` (override with
`--nav-bundle-id`, e.g. `ramen__industrial_iot_actuation_invariance`), while the manipulation
skill scenarios remain on `ramen__industrial_iot_actuation_invariance`. Both bundles are
available on free BYOK Evaluation Access (`RAMEN_API_KEY` + `RAMEN_PROVIDER_KEY`).
