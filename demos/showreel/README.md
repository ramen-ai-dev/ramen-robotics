# Showreel: one packaging cell, nine moments

An animated, presenter-paced walkthrough of the Stage 2 food-packaging cell. Each chapter
shows the cell running, the AI planner's request, the real failure without ramen, then a
rewind and the same request caught by a plain-language policy.

```bash
python demos/showreel/serve.py --open
```

The first launch downloads three.js 0.187.0 (MIT) from jsDelivr into `vendor/` (git-ignored,
SHA-256 pinned in `serve.py`). After that it runs offline. Use a machine with a GPU; the
page is a real-time WebGL scene.

| Key | Action |
|---|---|
| Space, Right arrow, click | Next card. During an animation, plays it at 3x speed |
| Left arrow | Previous chapter |
| 0-9 | Jump to a chapter (0 is the intro) |
| R | Restart the chapter |
| A | Autoplay |
| F | Full screen |

URL options: `?chapter=N`, `?auto`.

| File | Role |
|---|---|
| `cards.js` | Every word on screen. Edit this to rewrite the story |
| `main.js` | Chapter scripts and sequencing |
| `world.js` | The 3D cell: conveyor, freezer, camera, arm with IK, curtain, worker, effects |
| `ui.js`, `style.css`, `index.html` | Overlay cards and controls |
| `anim.js` | Cancellable tweens and the frame loop |

The chapters are the nine rows of
[`stage2_industrial_packaging/scenario.py`](../stage2_industrial_packaging/scenario.py).
The animation is scripted: it does not call the gate or ramen ai.
