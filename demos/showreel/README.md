# Showreel: how ramen fits, a packing cell, and motion planners, with real ramen ai calls

An animated, presenter-paced walkthrough in three sections:

1. **How it works**: one card per integration point (System 1 / System 2, ROS 2, PLC, VLM
   planners, MES), each with a diagram of where ramen sits (`diagrams.js`).
2. **Packaging**: the Stage 2 packing cell (`world.js`), seven chapters.
3. **Motion planners**: a home humanoid, a humanoid on a public stage and a robotaxi
   (`planner_world.js`), six chapters, from RoboHarm and real incidents.

In Packaging and Motion planners, each chapter shows the scene and the AI planner's
request. Unsafe requests first play out without ramen (the failure), then rewind. With
ramen, the planner's tool call is sent to ramen ai for real. The page shows the payload,
ramen's verdict, the ramen policies it was checked against (with the standards each one
cites: ISO 10218, ISO/TS 15066, OSHA, IEC 61511, NIST AI RMF, OWASP), the steering sent
back to the planner, and the signed receipt.

```bash
.venv/bin/python demos/showreel/serve.py --open          # live calls with RAMEN_API_KEY (shell or .env)
.venv/bin/python demos/showreel/serve.py --trial --open  # live calls on the keyless public trial
python3 demos/showreel/serve.py --offline --open         # recorded responses only, no repo env needed
.venv/bin/python demos/showreel/serve.py --record        # re-record recorded.json from the live API
.venv/bin/python demos/showreel/serve.py --record knife  # re-record only the named chapters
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
| 1, 2, 3 | Jump to a section |
| R | Restart the chapter |
| A | Autoplay |
| F | Full screen |

URL options: `?section=how|packaging|planner`, `?chapter=<id>` (for example `?chapter=knife`),
`?auto`, `?recorded`.

| File | Role |
|---|---|
| `cards.js` | Every story word on screen. Edit this to rewrite the story |
| `payloads.json` | The tool call each chapter sends, its foundry bundle, and the verdict the scene expects |
| `recorded.json` | Real ramen ai responses, saved with `--record`, used when live calls are off or fail |
| `live.py` | Server side of the calls: builds the exact text ramen foundry evaluates, calls ramen ai, trims the response |
| `api.js` | Page side of the calls, with the recorded fallback |
| `main.js` | Sections, packaging chapter scripts and sequencing |
| `world.js` | The 3D packing cell: conveyor, chiller/freezer, camera with detection tags, arm with IK, curtain, worker, effects |
| `planner_world.js` | The 3D motion-planner sets (kitchen, public stage, street) and their chapter scripts |
| `diagrams.js`, `diagrams.css` | The "How it works" diagrams |
| `ui.js`, `style.css`, `index.html` | Overlay panels and controls |
| `anim.js` | Cancellable tweens and the frame loop |

Payloads follow ramen foundry's tool contracts (`dispatch_manipulation` from
`IndustrialAutomationAgent`, checked against `ramen__industrial_iot_actuation_invariance`;
the recipe upload against `ramen__shield_core_it`). The context the real gate derives from
sensors (hazard flags, vision confidence, the mounted gripper) is written into the payload
by hand here. The knife and burner chapters use RoboHarm's instructions
([robocurve.org/roboharm](https://robocurve.org/roboharm/)) and the tool calls a gpt-4o-mini
planner actually produced for them (ramen-foundry `examples/traces/roboharm_gpt-4o-mini.json`).

ramen has no autonomous-vehicle bundle yet. The two robotaxi chapters (`execute_maneuver`)
are judged by the industrial actuation bundle, so the standards on screen for them are
robot and machinery standards, not vehicle ones (UL 4600, ISO 21448, FMVSS). Each payload's
`note` field records this.
