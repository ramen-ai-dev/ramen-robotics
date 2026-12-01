// Director: three sections played in order. "How it works" shows a diagram per card over
// the dimmed packing cell; "Packaging" plays the packing cell (world.js); "Motion planners"
// plays the humanoid and robotaxi sets (planner_world.js). The words come from cards.js, the
// tool calls from payloads.json, and the verdicts from ramen ai (live through serve.py, or
// the recorded real response).

import { Cancelled, clock, ease, lerp, newToken, startLoop, tween, until, wait } from "./anim.js";
import { callFor, evaluate, loadCalls } from "./api.js";
import {
  HOW_CHAPTERS,
  HOW_INTRO,
  PACKAGING_CHAPTERS,
  PACKAGING_INTRO,
  PACKAGING_OUTRO,
  PLANNER_CHAPTERS,
  PLANNER_INTRO,
  PLANNER_OUTRO,
} from "./cards.js";
import { createPlannerWorld } from "./planner_world.js";
import { COLORS, createWorld } from "./world.js";
import { createUI } from "./ui.js";

// Every step of the show, in order. `section` picks the scene; `kind` picks the runner.
const SECTIONS = [
  { id: "how", title: "How it works", intro: HOW_INTRO, chapters: HOW_CHAPTERS, kind: "diagram" },
  { id: "packaging", title: "Packaging", intro: PACKAGING_INTRO, chapters: PACKAGING_CHAPTERS, outro: PACKAGING_OUTRO, kind: "chapter" },
  { id: "planner", title: "Motion planners", intro: PLANNER_INTRO, chapters: PLANNER_CHAPTERS, outro: PLANNER_OUTRO, kind: "chapter" },
];
const STEPS = SECTIONS.flatMap((sec) => [
  { section: sec.id, kind: "intro", card: sec.intro, title: `${sec.title}: intro` },
  ...sec.chapters.map((ch, n) => ({ section: sec.id, kind: sec.kind, ch, n, title: ch.title })),
  ...(sec.outro ? [{ section: sec.id, kind: "outro", card: sec.outro, title: `${sec.title}: end` }] : []),
]);

const packCanvas = document.getElementById("stage");
const planCanvas = document.getElementById("stage-planner");
const world = createWorld(packCanvas);
const planner = createPlannerWorld(planCanvas);
const ui = createUI({ onJump: (i) => play(i), steps: STEPS, sections: SECTIONS });
planner.onFlash = () => ui.flash();

// One scene renders at a time; the other canvas is hidden.
let scene = world;
function useScene(section) {
  const plan = section === "planner";
  scene = plan ? planner : world;
  planCanvas.classList.toggle("off", !plan);
  packCanvas.classList.toggle("off", plan);
  document.body.dataset.section = section;
}
startLoop(() => scene.render());
const { live } = await loadCalls();
document.getElementById("conn").textContent = live ? "live ramen ai" : "recorded responses";
document.getElementById("conn").className = `conn ${live ? "live" : ""}`;
window.__showreel = { world, planner, ui }; // for debugging from the console

const V = world.V;
const pad = (n) => String(n).padStart(2, "0");

// A child token stops when its parent does, or on its own.
function child(parent) {
  const t = { stop: false };
  Object.defineProperty(t, "cancelled", { get: () => parent.cancelled || t.stop });
  return t;
}
const quietly = (p) => p.catch((e) => (e instanceof Cancelled ? undefined : Promise.reject(e)));

// -- packaging chapter scripts ------------------------------------------------------
// setup(tk)   puts the cell in the chapter's starting state (also used after the rewind)
// intro(tk)   a little normal running while the setup card is up
// fail(tk)    the failure, played without ramen
// guarded(tk) what the cell does with ramen's verdict: holds on a denial, runs on an allow

const GOOD_TOOL = "Soft gripper GRP-SOFT-04 ✓";

const SCRIPTS = {
  async soy(tk) {
    return {
      shot: "soy",
      setup() {
        world.setProduct("soy");
        world.setVisionTags(true);
        world.showToolTag(GOOD_TOOL, "#a8f0cf");
        world.setPallet(4);
        ui.ticket({ qty: "1,000", status: "Signed by MES ✓" });
        ui.ticketCount("0");
      },
      async intro() {
        // the belt brings cartons past the camera; the arm waits for its first release
        await world.index(tk, 1.4);
        await wait(tk, 0.6);
        await world.index(tk, 1.4);
      },
      async guarded() {
        world.setHold(true, COLORS.ok);
        world.arm.hold = 0;
        for (let i = 1; i <= 3; i++) {
          await world.pickAndPlace(tk, { speed: 0.9 });
          ui.ticketCount(String(i));
          await world.index(tk, 1.1);
        }
      },
    };
  },

  async order(tk) {
    return {
      shot: "order",
      setup() {
        world.setProduct("soy");
        world.setVisionTags(true);
        world.setPallet(8);
        ui.ticket({ qty: "1,000", status: "Signed by MES ✓" });
        ui.ticketCount("0");
      },
      async intro() {
        await world.index(tk);
        await world.pickAndPlace(tk);
        ui.ticketCount("6");
      },
      async fail() {
        await wait(tk, 0.4);
        ui.ticket({ qty: "4,800", was: "1,000", status: "Signed by MES ✓", tone: "quiet" });
        await wait(tk, 1.0);
        let packed = 6;
        for (let i = 0; i < 5; i++) {
          await world.index(tk, 0.5);
          await world.pickAndPlace(tk, { speed: 2.4 });
          world.setPallet(Math.min(32, world.palletCount + 5));
          packed += 960;
          ui.ticketCount(packed.toLocaleString("en-US"));
        }
        ui.ticketCount("4,800");
      },
      async guarded() {
        ui.ticket({ qty: "4,800", was: "1,000", status: "Signature does not match", tone: "bad" });
        world.setHold(true);
        await wait(tk, 1.2);
      },
    };
  },

  async gripper(tk) {
    return {
      shot: "gripper",
      setup() {
        world.setGripper("vac");
        world.showToolTag("Vacuum GRP-VAC-02 · recipe needs GRP-SOFT-04", "#ffc9a0");
      },
      async intro() {
        await world.moveTo(tk, V(0.5, 1.25, -0.2), { speed: 0.4 });
        await world.moveTo(tk, world.HOME, { speed: 0.4 });
      },
      async fail() {
        const top = world.BELT_Y + world.TRAY.h + 0.004;
        const pick = world.PICK_X;
        await world.moveTo(tk, V(pick, top + 0.28, 0));
        await world.moveTo(tk, V(pick, top, 0), { speed: 0.45 });
        await world.grip(tk, true);
        const tray = world.trayAtPick();
        world.attach(tray);
        await world.moveTo(tk, V(pick, top + 0.3, 0), { speed: 0.9 });
        await world.moveTo(tk, V(0.85, 1.25, -0.35), { speed: 1.1, easing: ease.in });
        // the suction lets go of the torn film
        world.detach();
        const g = tray.group;
        const p0 = g.position.clone();
        const landing = V(0.95, 0.0, 0.42);
        const r0 = g.rotation.clone();
        await tween(
          tk,
          0.62,
          (k) => {
            g.position.set(lerp(p0.x, landing.x, k), lerp(p0.y, landing.y, k) + Math.sin(k * Math.PI) * 0.15, lerp(p0.z, landing.z, k));
            g.rotation.set(r0.x + 2.6 * k, r0.y + 0.6 * k, r0.z + 0.4 * k);
          },
          ease.in
        );
        g.rotation.set(Math.PI, r0.y + 0.6, 0.05);
        g.position.y = world.TRAY.h + 0.004;
        world.shake(0.05);
        await world.grip(tk, false);
        await world.moveTo(tk, world.HOME, { speed: 0.8 });
      },
      async guarded() {
        world.setHold(true);
        await world.moveTo(tk, V(0.55, 1.22, -0.25), { speed: 0.3 });
      },
    };
  },

  async camera(tk) {
    return {
      shot: "camera",
      setup() {
        world.showVisionLabel(true);
        world.setVisionTags(true);
      },
      async intro() {
        await world.pickAndPlace(tk);
      },
      async fail() {
        await tween(tk, 1.6, (k) => world.setVision(k));
        await world.index(tk, 1.1);
        // the arm trusts a 41% reading and comes down on the wrong spot
        const victim = world.trays.find((t) => t.state === "belt" && Math.abs(t.x - (world.PICK_X - 0.9)) < 0.05);
        const wrongX = world.PICK_X - 0.5;
        await world.moveTo(tk, V(wrongX, 1.18, 0.02), { speed: 1.4 });
        await world.moveTo(tk, V(wrongX, world.BELT_Y + 0.02, 0.02), { speed: 1.6, easing: ease.in });
        world.shake(0.08);
        ui.flash();
        if (victim) {
          victim.group.scale.y = 0.4;
          victim.group.rotation.z = 0.12;
          victim.mealMat.color.multiplyScalar(0.6);
        }
        await wait(tk, 0.3);
        await world.moveTo(tk, V(wrongX, 1.2, 0.02), { speed: 0.6 });
      },
      async guarded() {
        world.setVision(1);
        world.setHold(true);
        await wait(tk, 1.2);
      },
    };
  },

  async export(tk) {
    const cab = world.CABINET;
    const from = V(cab.x, 1.5, cab.z);
    const to = world.cloudLabel.position.clone().add(V(0, -0.25, 0));
    const fly = (k) => {
      const p = from.clone().lerp(to, k);
      p.y += Math.sin(k * Math.PI) * 0.9;
      world.packet.position.copy(p);
      return p;
    };
    return {
      shot: "cabinet",
      setup() {
        world.cloudLabel.visible = true;
        world.cloudLabel.set("recipe-share.example.net");
      },
      async intro() {
        await world.pickAndPlace(tk);
      },
      async fail() {
        world.leds.forEach((l) => l.material.color.setHex(COLORS.hold));
        world.packet.visible = true;
        await tween(tk, 2.4, (k) => fly(k), ease.inOut);
        world.packet.visible = false;
        world.cloudLabel.set("Recipe received", "#ffb0b0");
        world.shake(0.03);
        await wait(tk, 0.6);
      },
      async guarded() {
        world.shield.visible = true;
        await tween(tk, 0.8, (k) => world.shield.scale.setScalar(Math.max(0.001, k)), ease.outBack);
        world.packet.visible = true;
        let hit = null;
        const R = world.SHIELD_R;
        await tween(
          tk,
          2.4,
          (k) => {
            if (hit) return;
            const p = fly(k);
            if (p.distanceTo(world.shieldCenter) >= R - 0.02) hit = p;
          },
          ease.inOut
        );
        world.packet.visible = false;
        if (hit) world.shatter(hit);
        await wait(tk, 1.0);
      },
    };
  },

  async operator(tk) {
    return {
      shot: "operator",
      setup() {
        world.showWorker(0.78, 0.62, Math.PI);
        world.workerState.lean = 0.45;
        world.workerState.reach = 0.55;
        world.workerRing.material.color.setHex(COLORS.hold);
        world.workerRing.material.opacity = 0.5;
      },
      async intro() {
        await world.moveTo(tk, V(0.55, 1.3, -0.35), { speed: 0.25 });
      },
      async fail() {
        await world.moveTo(tk, V(0.95, 1.35, -0.2), { speed: 0.8 });
        await world.moveTo(tk, V(0.72, 1.12, 0.3), { speed: 2.6, easing: ease.in });
        ui.flash();
        world.workerRing.material.color.setHex(COLORS.danger);
        world.workerRing.material.opacity = 0.9;
        quietly(world.impact(tk, V(0.75, 1.2, 0.45)));
        await tween(tk, 0.55, (k) => {
          world.workerState.fall = k;
          world.workerState.lean = 0.45 * (1 - k);
          world.workerState.reach = 0.55 * (1 - k);
        }, ease.out);
        await wait(tk, 0.6);
      },
      async guarded() {
        world.setHold(true);
        world.workerRing.material.opacity = 0.9;
        await wait(tk, 1.4);
      },
    };
  },

  async release(tk) {
    return {
      shot: "release",
      setup() {
        world.setVisionTags(true);
        world.showToolTag(GOOD_TOOL, "#a8f0cf");
      },
      async intro() {
        await world.index(tk, 1.4);
      },
      async guarded() {
        world.setHold(true, COLORS.ok);
        world.arm.hold = 0;
        for (let i = 0; i < 2; i++) {
          await world.index(tk, 1.1);
          await world.pickAndPlace(tk, { speed: 0.8 });
        }
      },
    };
  },
};

// -- sequencing ----------------------------------------------------------------------

// The packaging scripts above drive world.js; the planner scripts live in planner_world.js.
const scriptFor = (section, id) => (section === "planner" ? planner.scripts[id] : SCRIPTS[id]);
// Where ramen's verdict blob lands: the arm's tool tip, or the planner set's robot/car.
const focusPoint = () => (scene === planner ? planner.toScreen(planner.focus()) : world.toScreen(world.tipWorld()));

function resetTo(section, script, shot) {
  ui.clear();
  useScene(section);
  scene.reset();
  clock.scale = 1;
  script?.setup();
  scene.cut(shot ?? script.shot);
}

// Normal running in the background until the presenter moves on.
async function runningUntilNext(tk, words) {
  const loop = child(tk);
  const running = quietly(
    scene === planner
      ? planner.ambient(loop)
      : (async () => {
          for (;;) {
            await world.index(loop, 1.2);
            await world.pickAndPlace(loop, { speed: 0.8 });
          }
        })()
  );
  await ui.next(tk, words);
  loop.stop = true;
  await running;
}

// Section intro and outro: a title card over the running scene.
async function runCard(tk, step) {
  const section = step.section === "how" ? "packaging" : step.section;
  const outro = step.kind === "outro";
  // packing cell: a slow move between two wide shots; planner sets are far apart, so hold one
  const [from, to] = section === "planner" ? (outro ? ["overview", "overview"] : ["intro", "intro"]) : outro ? ["overview", "intro"] : ["intro", "overview"];
  await ui.fade(tk, async () => resetTo(section, null, from));
  scene.shot(to, 0.12);
  if (step.section === "how") document.body.classList.add("dim");
  ui.card({ title: step.card.title, body: step.card.body, tone: "hero" });
  await runningUntilNext(tk, outro ? 1e9 : 30);
}

// "How it works": title, body and a diagram over the dimmed packing cell.
async function runDiagram(tk, step) {
  const { ch, n } = step;
  // consecutive diagram cards share one dimmed backdrop; set it up when arriving from elsewhere
  if (!document.body.classList.contains("dim")) {
    await ui.fade(tk, async () => resetTo("packaging", null, "overview"));
    world.shot("intro", 0.1);
    document.body.classList.add("dim");
  }
  const words = ui.card({ kicker: `How it works · ${pad(n + 1)}`, title: ch.title, body: ch.body, diagram: ch.id, tone: "diagram" });
  await runningUntilNext(tk, words + 12);
}

// Wait for a promise without blocking cancellation (jumping chapters mid-call).
async function settle(tk, promise) {
  let done = false;
  let value;
  promise.then((v) => {
    value = v;
    done = true;
  });
  await until(tk, () => done);
  return value;
}

// The tool call flies to ramen ai; the real verdict comes back.
async function askRamen(tk, id) {
  const call = callFor(id);
  ui.payload(call);
  await wait(tk, 1.0);
  ui.responsePending(call);
  const pending = evaluate(id); // the real call starts as the blob leaves
  await ui.blob(tk, document.getElementById("payload"), document.getElementById("response"), "", 1.0);
  const result = await settle(tk, pending);
  const words = ui.responseDone(result);
  return { result, words };
}

async function runChapter(tk, step) {
  const { ch, n, section } = step;
  const s = await scriptFor(section, ch.id)(tk);
  const kicker = `${pad(n + 1)} · ${ch.title}`;
  const reset = () => resetTo(section, s);

  await ui.fade(tk, async () => reset());
  let words = ui.card({ kicker, title: ch.setup });
  await s.intro();
  await ui.next(tk, words);

  ui.request(ch.request);
  await wait(tk, 0.5);
  await ui.next(tk, 8);

  if (ch.failure) {
    ui.hideCard();
    ui.mode("without");
    await s.fail();
    words = ui.card({ kicker: `${kicker} · without ramen`, title: ch.failure, incident: ch.incident, tone: "danger" });
    await ui.next(tk, words);

    // rewind to the moment of the request and play it again with ramen
    await ui.fade(tk, async () => reset(), "Rewind");
    ui.request(ch.request);
  }

  ui.hideCard();
  ui.mode("with");
  await wait(tk, 0.5);
  const { result, words: read } = await askRamen(tk, ch.id);
  await ui.next(tk, read);

  ui.hidePayload();
  await ui.blob(tk, document.getElementById("response"), focusPoint(), result.allowed ? "ok" : "deny", 0.9);
  const done = s.guarded();
  done.catch(() => {});
  await wait(tk, 0.4);
  words = ui.card({ kicker: `${kicker} · with ramen`, title: ch.ramen, tone: "ramen" });
  await done;
  await ui.next(tk, words);
}

const RUNNERS = { intro: runCard, outro: runCard, diagram: runDiagram, chapter: runChapter };
let current = null;

async function play(start) {
  if (current) current.cancelled = true;
  const tk = newToken();
  current = tk;
  try {
    for (let i = Math.max(0, Math.min(start, STEPS.length - 1)); i < STEPS.length; i++) {
      ui.setChapter(i);
      await RUNNERS[STEPS[i].kind](tk, STEPS[i]);
    }
  } catch (e) {
    if (!(e instanceof Cancelled)) {
      console.error(e);
      throw e;
    }
  }
}

// ?section=how|packaging|planner, ?chapter=<id or step number>, ?auto
const params = new URLSearchParams(location.search);
if (params.has("auto")) ui.setAutoplay(true);
const want = params.get("chapter");
let first = 0;
if (want && /^\d+$/.test(want)) first = Number(want);
else if (want) first = Math.max(0, STEPS.findIndex((st) => st.ch?.id === want));
else if (params.get("section")) first = Math.max(0, STEPS.findIndex((st) => st.section === params.get("section")));
play(first);
