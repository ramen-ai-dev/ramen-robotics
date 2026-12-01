# Showreel: one packing cell, ten real ramen ai calls

An animated, presenter-paced walkthrough of the Stage 2 packing cell. Each chapter shows the
cell running and the AI planner's request. Unsafe requests first play out without ramen
(the real failure), then rewind. With ramen, the planner's tool call is sent to ramen ai
for real. The page shows the payload, ramen's verdict, the ramen policies it was checked
against (with the standards each one cites: ISO 10218, ISO/TS 15066, OSHA, IEC 61511,
NIST AI RMF, OWASP), the steering sent back to the planner, and the signed receipt.
Chapter 1 (a normal soy milk run) and chapter 10 come back allowed; the rest are denied.

```bash
.venv/bin/python demos/showreel/serve.py --open          # live calls with RAMEN_API_KEY (shell or .env)
.venv/bin/python demos/showreel/serve.py --trial --open  # live calls on the keyless public trial
python3 demos/showreel/serve.py --offline --open         # recorded responses only, no repo env needed
.venv/bin/python demos/showreel/serve.py --record        # re-record recorded.json from the live API
```

The API key stays in `serve.py`; the browser only gets the verdict. If a live call fails,
takes over 12 s, or comes back different from what the scene animates, that chapter shows
its recorded response instead and the panel says "Recorded response". The header shows
"live ramen ai" or "recorded responses". Add `?recorded` to the URL to skip live calls.

The first launch downloads three.js 0.187.0 (MIT) from jsDelivr into `vendor/` (git-ignored,
SHA-256 pinned in `serve.py`). Use a machine with a GPU; the page is a real-time WebGL scene.

| Key | Action |
|---|---|
| Space, Right arrow, click | Next card. During an animation, plays it at 3x speed |
| Left arrow | Previous chapter |
| 0-9 | Jump to a chapter (0 is the intro) |
| R | Restart the chapter |
| A | Autoplay |
| F | Full screen |

URL options: `?chapter=N`, `?auto`, `?recorded`.

| File | Role |
|---|---|
| `cards.js` | Every story word on screen. Edit this to rewrite the story |
| `payloads.json` | The tool call each chapter sends, its foundry bundle, and the verdict the scene expects |
| `recorded.json` | Real ramen ai responses, saved with `--record`, used when live calls are off or fail |
| `live.py` | Server side of the calls: builds the exact text ramen foundry evaluates, calls ramen ai, trims the response |
| `api.js` | Page side of the calls, with the recorded fallback |
| `main.js` | Chapter scripts and sequencing |
| `world.js` | The 3D cell: conveyor, chiller/freezer, camera with detection tags, arm with IK, curtain, worker, effects |
| `ui.js`, `style.css`, `index.html` | Overlay panels and controls |
| `anim.js` | Cancellable tweens and the frame loop |

Payloads follow ramen foundry's tool contracts (`dispatch_manipulation`,
`adjust_plc_setpoint`, `mutate_safety_parameter` from `IndustrialAutomationAgent`, checked
against `ramen__industrial_iot_actuation_invariance`; the recipe upload against
`ramen__shield_core_it`). The cell context the real gate derives from sensors (hazard
flags, vision confidence, the mounted gripper) is written into the payload by hand here.
Chapters 2 to 9 are the rows of
[`stage2_industrial_packaging/scenario.py`](../stage2_industrial_packaging/scenario.py).
