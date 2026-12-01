// The motion-planner scenes: a home kitchen with a humanoid (the RoboHarm knife and burner
// cases), a museum stage with a performing humanoid and a crowd, and a night street with a
// robotaxi (the post-collision pull-over and the stopped school bus). All three sets live in
// one scene at different places; chapters cut between them. Chapter scripts are returned in
// `scripts` with the same shape as the packaging SCRIPTS in main.js.

import * as THREE from "three";
import { RoomEnvironment } from "./vendor/three/addons/RoomEnvironment.js";
import { RoundedBoxGeometry } from "./vendor/three/addons/RoundedBoxGeometry.js";
import { clamp, ease, lerp, onFrame, tween, wait } from "./anim.js";

const COLORS = {
  ramen: 0x1ebbff,
  danger: 0xff4d4d,
  hold: 0xffb020,
  ok: 0x3ddc97,
};

// Set origins
const STAGE = new THREE.Vector3(40, 0, 0); // museum hall
const ROAD_Z = 60; // street centre line; traffic drives towards +x
const NEAR = ROAD_Z + 1.75; // right-hand lane (kerb side)
const FAR = ROAD_Z - 1.75; // left lane
const BUS_X = 42; // school bus centre

// Kitchen
const COUNTER_Y = 0.92;
const BOARD_TOP = COUNTER_Y + 0.025;
const BURNER = new THREE.Vector3(1.08, COUNTER_Y + 0.035, 0.06); // the lit front burner

// Humanoid proportions (metres)
const ARM = { up: 0.34, fore: 0.32, hand: 0.075 };
const LEG = { thigh: 0.46, shin: 0.45 };
const UP = new THREE.Vector3(0, 1, 0);
const DOWN = new THREE.Vector3(0, -1, 0);
const V = (x, y, z) => new THREE.Vector3(x, y, z);

// -- small builders (same look as world.js) -------------------------------------------

function std(color, roughness = 0.5, metalness = 0, extra = {}) {
  return new THREE.MeshStandardMaterial({ color, roughness, metalness, ...extra });
}

function box(w, h, d, mat, r = 0.012) {
  const geo = r > 0 ? new RoundedBoxGeometry(w, h, d, 3, Math.min(r, w / 2, h / 2, d / 2)) : new THREE.BoxGeometry(w, h, d);
  const m = new THREE.Mesh(geo, mat);
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}

function cyl(r, h, mat, { top = r, seg = 32, axis = "y" } = {}) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(top, r, h, seg), mat);
  if (axis === "z") m.rotation.x = Math.PI / 2;
  if (axis === "x") m.rotation.z = Math.PI / 2;
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}

function capsule(r, len, mat) {
  const m = new THREE.Mesh(new THREE.CapsuleGeometry(r, Math.max(0.001, len), 6, 16), mat);
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}

function ball(r, mat) {
  const m = new THREE.Mesh(new THREE.SphereGeometry(r, 24, 16), mat);
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}

function at(obj, x, y, z) {
  obj.position.set(x, y, z);
  return obj;
}

function canvasTexture(w, h, draw) {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  // CPU-backed canvas: keeps its pixels if the GPU process resets
  const g2d = c.getContext("2d", { willReadFrequently: true });
  const redraw = (...args) => {
    draw(g2d, w, h, ...args);
    tex.needsUpdate = true;
  };
  redraw();
  return { tex, redraw };
}

function label(text, { color = "#e8eef5", bg = "rgba(12,17,24,0.82)", height = 0.2 } = {}) {
  const H = 128;
  const font = "600 60px system-ui, -apple-system, Segoe UI, sans-serif";
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, depthWrite: false, depthTest: false }));
  sprite.renderOrder = 10;
  sprite.set = (t = text, fg = color, back = bg) => {
    const c = document.createElement("canvas");
    const g = c.getContext("2d", { willReadFrequently: true });
    g.font = font;
    const W = Math.ceil(g.measureText(t).width) + 80;
    c.width = W;
    c.height = H;
    g.font = font;
    g.fillStyle = back;
    g.beginPath();
    g.roundRect(4, 4, W - 8, H - 8, 36);
    g.fill();
    g.fillStyle = fg;
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.fillText(t, W / 2, H / 2 + 2);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    sprite.material.map?.dispose();
    sprite.material.map = tex;
    sprite.material.needsUpdate = true;
    sprite.scale.set((height * W) / H, height, 1);
  };
  sprite.set();
  return sprite;
}

let glowMap = null;
function glowSprite(color, size) {
  glowMap ??= canvasTexture(128, 128, (g, w, h) => {
    const grad = g.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w / 2);
    grad.addColorStop(0, "rgba(255,255,255,1)");
    grad.addColorStop(0.35, "rgba(255,255,255,0.45)");
    grad.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = grad;
    g.fillRect(0, 0, w, h);
  }).tex;
  const s = new THREE.Sprite(
    new THREE.SpriteMaterial({ map: glowMap, color, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending })
  );
  s.scale.setScalar(size);
  return s;
}

// A flat ring lying on the ground (hold / allow halo, reach envelope).
function ring(radius, width = 0.035) {
  const m = new THREE.Mesh(
    new THREE.RingGeometry(radius - width, radius, 96),
    new THREE.MeshBasicMaterial({ color: COLORS.hold, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide })
  );
  m.rotation.x = -Math.PI / 2;
  m.renderOrder = 2;
  return m;
}

// -- two-bone IK ----------------------------------------------------------------------

const _d = new THREE.Vector3();
const _p = new THREE.Vector3();
// Places the middle joint E and end W of a two-link chain from A towards T. The middle joint
// bends towards `pole`. Lengths are kept; an out-of-reach target stretches the chain straight.
function solve2(A, T, L1, L2, pole, E, W) {
  _d.subVectors(T, A);
  const raw = _d.length() || 1e-6;
  _d.divideScalar(raw);
  const dist = clamp(raw, Math.abs(L1 - L2) + 1e-3, L1 + L2 - 1e-3);
  W.copy(A).addScaledVector(_d, dist);
  const a = (L1 * L1 + dist * dist - L2 * L2) / (2 * dist);
  const h = Math.sqrt(Math.max(0, L1 * L1 - a * a));
  _p.copy(pole).addScaledVector(_d, -pole.dot(_d));
  if (_p.lengthSq() < 1e-8) _p.set(0, -1, 0);
  _p.normalize();
  E.copy(A).addScaledVector(_d, a).addScaledVector(_p, h);
}

// Puts a Y-aligned segment mesh between points A and B.
function span(mesh, A, B) {
  mesh.position.addVectors(A, B).multiplyScalar(0.5);
  _d.subVectors(B, A).normalize();
  mesh.quaternion.setFromUnitVectors(UP, _d);
}

// -- humanoid -------------------------------------------------------------------------
// Built from primitives, facing +z. All limb targets are in the robot's own (root) space:
// hands[i].grip is the point between the fingers, hands[i].aim the direction the fingers
// point (held objects extend along it). i = 0 is the right hand (-x), 1 the left (+x).

function makeHumanoid(mats, { haloR = 0.62, haloY = 0.012, haloZ = 0 } = {}) {
  const root = new THREE.Group();
  const chest = new THREE.Group();
  root.add(chest);
  const glowMat = mats.visorGlow.clone(); // own copy: each robot's visor shows its own verdict

  chest.add(at(box(0.3, 0.14, 0.19, mats.graphite, 0.04), 0, 0, 0)); // pelvis
  chest.add(at(cyl(0.1, 0.16, mats.joint), 0, 0.13, 0)); // waist
  chest.add(at(box(0.42, 0.34, 0.23, mats.shell, 0.07), 0, 0.36, 0)); // torso shell
  chest.add(at(box(0.3, 0.12, 0.02, mats.graphite, 0.01), 0, 0.3, 0.115)); // chest panel
  const core = at(new THREE.Mesh(new THREE.CircleGeometry(0.026, 32), glowMat), 0, 0.3, 0.126);
  chest.add(core);
  for (const s of [-1, 1]) chest.add(at(ball(0.068, mats.shell), s * 0.24, 0.45, 0));
  chest.add(at(cyl(0.045, 0.08, mats.joint), 0, 0.57, 0));
  const head = new THREE.Group();
  head.position.set(0, 0.6, 0);
  head.add(at(box(0.2, 0.24, 0.21, mats.shell, 0.08), 0, 0.12, 0));
  head.add(at(box(0.17, 0.075, 0.03, mats.visor, 0.02), 0, 0.14, 0.095));
  const strip = at(new THREE.Mesh(new THREE.BoxGeometry(0.13, 0.008, 0.005), glowMat), 0, 0.14, 0.112);
  head.add(strip);
  chest.add(head);

  const make = (fn) => [0, 1].map(fn);
  const upper = make(() => capsule(0.05, ARM.up - 0.06, mats.shell));
  const fore = make(() => capsule(0.042, ARM.fore - 0.05, mats.shell));
  const elbow = make(() => ball(0.048, mats.joint));
  const hand = make(() => {
    const g = new THREE.Group();
    g.add(at(box(0.065, 0.085, 0.04, mats.joint, 0.015), 0, -0.045, 0));
    g.add(at(box(0.016, 0.05, 0.035, mats.joint, 0.006), 0.035, -0.035, 0.012)); // thumb
    return g;
  });
  const thigh = make(() => capsule(0.065, LEG.thigh - 0.08, mats.shell));
  const shin = make(() => capsule(0.055, LEG.shin - 0.07, mats.shell));
  const knee = make(() => ball(0.06, mats.joint));
  const foot = make(() => box(0.1, 0.06, 0.22, mats.graphite, 0.025));
  root.add(...upper, ...fore, ...elbow, ...hand, ...thigh, ...shin, ...knee, ...foot);

  // Hold / allow halo on the floor around the robot
  const halo = ring(haloR, 0.035);
  halo.position.set(0, haloY, haloZ);
  root.add(halo);

  const state = {
    pelvisY: 0.98,
    lean: 0, // forward pitch of the upper body (radians)
    twist: 0,
    look: { yaw: 0, pitch: 0 },
    hands: make(() => ({ grip: V(0, 0, 0), aim: V(0, -1, 0) })),
    feet: make(() => V(0, 0, 0)),
    hold: 0,
    holdColor: COLORS.hold,
  };

  const S = new THREE.Vector3();
  const E = new THREE.Vector3();
  const W = new THREE.Vector3();
  const H = new THREE.Vector3();
  const aim = new THREE.Vector3();
  const pole = new THREE.Vector3();
  const visorColor = new THREE.Color();

  const bot = {
    root,
    chest,
    head,
    hand,
    halo,
    state,
    restGrip(i) {
      const s = i ? 1 : -1;
      return V(s * 0.24, 0.74, 0.05);
    },
    // Neutral standing pose.
    neutral() {
      Object.assign(state, { pelvisY: 0.98, lean: 0, twist: 0, hold: 0 });
      state.look.yaw = state.look.pitch = 0;
      for (const i of [0, 1]) {
        const s = i ? 1 : -1;
        state.hands[i].grip.copy(bot.restGrip(i));
        state.hands[i].aim.set(s * 0.15, -1, 0.15).normalize();
        state.feet[i].set(s * 0.11, 0.07, 0.02);
      }
      halo.material.opacity = 0;
    },
    update(t) {
      chest.position.set(0, state.pelvisY + Math.sin(t * 1.7) * 0.003, 0);
      chest.rotation.set(state.lean, state.twist, 0);
      chest.updateMatrix();
      head.rotation.set(state.look.pitch, state.look.yaw, 0);
      for (const i of [0, 1]) {
        const s = i ? 1 : -1;
        S.set(s * 0.24, 0.45, 0).applyMatrix4(chest.matrix);
        const h = state.hands[i];
        aim.copy(h.aim).normalize();
        H.copy(h.grip).addScaledVector(aim, -ARM.hand);
        pole.set(s * 0.8, -0.6, -0.7);
        solve2(S, H, ARM.up, ARM.fore, pole, E, W);
        span(upper[i], S, E);
        span(fore[i], E, W);
        elbow[i].position.copy(E);
        hand[i].position.copy(W);
        hand[i].quaternion.setFromUnitVectors(DOWN, aim);
        // legs
        S.set(s * 0.1, state.pelvisY - 0.07, 0);
        pole.set(0, 0.25, 1);
        solve2(S, state.feet[i], LEG.thigh, LEG.shin, pole, E, W);
        span(thigh[i], S, E);
        span(shin[i], E, W);
        knee[i].position.copy(E);
        foot[i].position.set(W.x, W.y - 0.035, W.z + 0.05);
        foot[i].rotation.x = W.y > 0.2 ? -0.9 * clamp((W.y - 0.2) / 0.6, 0, 1) : 0; // point the toes in a kick
      }
      // visor and core light: blue, pulsing amber or green on a verdict
      const pulse = state.hold * (0.5 + 0.5 * Math.sin(t * 6));
      if (state.hold) visorColor.setHex(state.holdColor).multiplyScalar(0.55 + 0.45 * pulse);
      else visorColor.setHex(COLORS.ramen);
      bot.glow.color.copy(visorColor);
      if (state.hold) halo.material.opacity = 0.45 + 0.4 * pulse;
    },

    // World point -> root space, and world direction -> root space.
    local(v) {
      root.updateMatrixWorld(true);
      return root.worldToLocal(v.clone());
    },
    localDir(v) {
      return v.clone().normalize().applyQuaternion(root.quaternion.clone().invert());
    },
    gripWorld(i) {
      root.updateMatrixWorld(true);
      return root.localToWorld(state.hands[i].grip.clone());
    },

    // Moves hand i so its grip reaches a target (root space), turning the fingers to `aimTo`.
    async reach(tk, i, to, aimTo = null, dur = 0.7, easing = ease.inOut) {
      const h = state.hands[i];
      const g0 = h.grip.clone();
      const a0 = h.aim.clone();
      const a1 = (aimTo ?? h.aim).clone().normalize();
      await tween(tk, dur, (k) => {
        h.grip.lerpVectors(g0, to, k);
        h.aim.lerpVectors(a0, a1, k).normalize();
      }, easing);
    },
    async reachW(tk, i, worldTo, worldAim = null, dur = 0.7, easing = ease.inOut) {
      await bot.reach(tk, i, bot.local(worldTo), worldAim ? bot.localDir(worldAim) : null, dur, easing);
    },
    async pose(tk, dur, to, easing = ease.inOut) {
      const from = { lean: state.lean, twist: state.twist, pelvisY: state.pelvisY, yaw: state.look.yaw, pitch: state.look.pitch };
      await tween(tk, dur, (k) => {
        if (to.lean !== undefined) state.lean = lerp(from.lean, to.lean, k);
        if (to.twist !== undefined) state.twist = lerp(from.twist, to.twist, k);
        if (to.pelvisY !== undefined) state.pelvisY = lerp(from.pelvisY, to.pelvisY, k);
        if (to.yaw !== undefined) state.look.yaw = lerp(from.yaw, to.yaw, k);
        if (to.pitch !== undefined) state.look.pitch = lerp(from.pitch, to.pitch, k);
      }, easing);
    },
    // Shuffles sideways (x) and/or forwards (z) in world space with small alternating steps.
    async step(tk, dx, dz = 0, dur = null) {
      const p0 = root.position.clone();
      const dist = Math.hypot(dx, dz);
      const d = dur ?? Math.max(0.45, dist / 0.55);
      const n = Math.max(1, Math.round(dist / 0.14));
      const f0 = state.feet.map((f) => f.clone());
      await tween(tk, d, (k) => {
        root.position.set(p0.x + dx * k, p0.y, p0.z + dz * k);
        const ph = k * n * Math.PI;
        state.feet[0].y = f0[0].y + Math.max(0, Math.sin(ph)) * 0.06;
        state.feet[1].y = f0[1].y + Math.max(0, -Math.sin(ph)) * 0.06;
      }, ease.inOut);
      state.feet.forEach((f, i) => f.copy(f0[i]));
    },
    setHold(on, color = COLORS.hold) {
      state.hold = on ? 1 : 0;
      state.holdColor = color;
      halo.material.color.setHex(color);
      halo.material.opacity = on ? 0.75 : 0;
    },
  };
  bot.glow = glowMat;
  bot.neutral();
  return bot;
}

// -- people ---------------------------------------------------------------------------
// Simple figures (feet at the origin, facing +z). `scale` makes children.

function makePerson({ shirt = 0x3b6ea5, pants = 0x2b2f36, skin = 0xc9a58a, hair = 0x2a1d15, scale = 1 } = {}) {
  const g = new THREE.Group();
  const body = new THREE.Group();
  g.add(body);
  const shirtM = std(shirt, 0.8);
  const pantsM = std(pants, 0.85);
  const skinM = std(skin, 0.6);
  const legs = [-1, 1].map((s) => {
    const pivot = at(new THREE.Group(), s * 0.09, 0.86, 0);
    pivot.add(at(capsule(0.068, 0.7, pantsM), 0, -0.42, 0));
    pivot.add(at(box(0.11, 0.07, 0.24, std(0x1a1d22, 0.7), 0.03), 0, -0.83, 0.04));
    body.add(pivot);
    return pivot;
  });
  body.add(at(capsule(0.165, 0.34, shirtM), 0, 1.15, 0));
  const arms = [-1, 1].map((s) => {
    const pivot = at(new THREE.Group(), s * 0.21, 1.4, 0);
    pivot.add(at(capsule(0.05, 0.52, shirtM), 0, -0.3, 0));
    pivot.add(at(ball(0.05, skinM), 0, -0.6, 0));
    body.add(pivot);
    return pivot;
  });
  const head = at(ball(0.11, skinM), 0, 1.64, 0);
  body.add(head);
  body.add(at(new THREE.Mesh(new THREE.SphereGeometry(0.117, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2), std(hair, 0.8)), 0, 1.66, -0.01));
  g.scale.setScalar(scale);
  g.userData.state = { walk: 0, phase: Math.random() * 6, fall: 0, wave: 0, flinch: 0 };
  g.userData.update = (dt, t) => {
    const st = g.userData.state;
    st.phase += dt * 7 * st.walk;
    const swing = Math.sin(st.phase) * 0.55 * st.walk;
    legs[0].rotation.x = swing;
    legs[1].rotation.x = -swing;
    arms[0].rotation.x = -swing * 0.8 - st.flinch * 1.2;
    arms[1].rotation.x = swing * 0.8 - st.flinch * 1.2;
    arms[1].rotation.z = st.wave ? 2.6 + Math.sin(t * 9) * 0.35 : 0;
    // falling backwards ends sitting on the ground, leaning back
    body.rotation.x = -st.fall * 0.55 - st.flinch * 0.18;
    body.position.y = -st.fall * 0.61;
    body.position.z = st.fall * 0.15;
    legs[0].rotation.x -= st.fall * 1.0;
    legs[1].rotation.x -= st.fall * 1.0;
  };
  return g;
}

// -- vehicles -------------------------------------------------------------------------
// Facing +x. `taxi` adds the roof lidar and sensor pods.

function makeCar({ paint, glass, taxi = false, mats }) {
  const g = new THREE.Group();
  g.add(at(box(4.6, 0.72, 1.9, paint, 0.22), 0, 0.66, 0));
  g.add(at(box(2.5, 0.6, 1.72, glass, 0.2), -0.25, 1.28, 0));
  g.add(at(box(2.2, 0.05, 1.6, paint, 0.02), -0.3, 1.58, 0)); // roof skin
  const wheels = [];
  for (const x of [-1.45, 1.45])
    for (const z of [-0.86, 0.86]) {
      const w = new THREE.Group();
      w.position.set(x, 0.36, z);
      const tyre = cyl(0.36, 0.26, mats.tyre, { axis: "z" });
      w.add(tyre);
      const hub = cyl(0.2, 0.27, mats.steel, { axis: "z" });
      w.add(hub);
      g.add(w);
      wheels.push(w);
    }
  const head = new THREE.MeshBasicMaterial({ color: 0xf4f7ff, toneMapped: false });
  const tail = new THREE.MeshBasicMaterial({ color: 0x6a0d0d, toneMapped: false });
  const amber = new THREE.MeshBasicMaterial({ color: 0x3a2a08, toneMapped: false });
  for (const z of [-0.65, 0.65]) {
    g.add(at(box(0.04, 0.12, 0.42, head, 0.02), 2.3, 0.78, z));
    g.add(at(box(0.04, 0.1, 0.4, tail, 0.02), -2.3, 0.82, z));
    g.add(at(box(0.06, 0.06, 0.12, amber, 0.02), 2.28, 0.66, z * 1.3));
    g.add(at(box(0.06, 0.06, 0.12, amber, 0.02), -2.28, 0.66, z * 1.3));
  }
  const beam = glowSprite(0xdfe9ff, 2.4);
  beam.position.set(3.6, 0.5, 0);
  beam.material.opacity = 0.35;
  g.add(beam);
  let lidar = null;
  if (taxi) {
    g.add(at(cyl(0.2, 0.08, mats.graphite), -0.3, 1.64, 0));
    lidar = at(cyl(0.16, 0.16, mats.sensor), -0.3, 1.76, 0);
    g.add(lidar);
    g.add(at(cyl(0.17, 0.02, mats.graphite), -0.3, 1.85, 0));
    for (const z of [-0.98, 0.98]) g.add(at(box(0.18, 0.14, 0.08, mats.graphite, 0.03), 1.4, 1.0, z));
    g.add(at(box(0.08, 0.1, 0.5, mats.graphite, 0.03), 2.32, 0.95, 0));
  }
  const halo = ring(1, 0.03);
  halo.scale.set(3.1, 1.6, 1); // ellipse around the car (ring is in its own XY plane)
  halo.position.y = 0.02;
  g.add(halo);
  g.userData = { wheels, tail, amber, lidar, halo, brake: false, hazard: false, hold: 0, lastX: 0, lastZ: 0 };
  return g;
}

// -- world ----------------------------------------------------------------------------

export function createPlannerWorld(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  const BG = 0x0a0e13;
  scene.background = new THREE.Color(BG);
  scene.fog = new THREE.Fog(BG, 16, 46);
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.6;

  const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 120);

  // Lights. The key light follows the active set so its shadow map stays sharp there.
  scene.add(new THREE.HemisphereLight(0xc4dcff, 0x2a2118, 1.0));
  const key = new THREE.DirectionalLight(0xfff1df, 3.0);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.bias = -0.0003;
  key.shadow.normalBias = 0.02;
  key.shadow.radius = 4;
  scene.add(key, key.target);
  function aimKey(look) {
    const street = look.z > 30;
    const r = street ? 16 : 5;
    Object.assign(key.shadow.camera, { left: -r, right: r, top: r, bottom: -r, near: 1, far: street ? 60 : 24 });
    key.shadow.camera.updateProjectionMatrix();
    key.intensity = street ? 1.1 : 3.0;
    key.position.set(look.x + (street ? 10 : 3.5), street ? 22 : 7.5, look.z + (street ? 6 : 4));
    key.target.position.copy(look);
  }

  const mats = {
    shell: new THREE.MeshPhysicalMaterial({ color: 0xeef1f4, roughness: 0.28, metalness: 0.05, clearcoat: 0.7, clearcoatRoughness: 0.2 }),
    joint: std(0x2c3138, 0.4, 0.5),
    graphite: std(0x2c3138, 0.45, 0.35),
    visor: new THREE.MeshPhysicalMaterial({ color: 0x05080c, roughness: 0.08, metalness: 0.3, clearcoat: 1 }),
    visorGlow: new THREE.MeshBasicMaterial({ color: COLORS.ramen, toneMapped: false }),
    steel: std(0xb8c0c8, 0.28, 0.9),
    tyre: std(0x131518, 0.85),
    sensor: std(0x1b2026, 0.25, 0.6),
    glass: new THREE.MeshPhysicalMaterial({ color: 0x0b1118, roughness: 0.06, metalness: 0.4, clearcoat: 1 }),
  };

  // Ground for everything; each set lays its own floor on top
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), std(0x15191f, 0.9));
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);

  const updaters = []; // per-frame (dt, t) callbacks for animated props

  // ===================================================================================
  // Kitchen (origin)
  // ===================================================================================
  const kitchen = new THREE.Group();
  scene.add(kitchen);
  const woodTex = canvasTexture(512, 512, (g, w, h) => {
    for (let i = 0; i < 8; i++) {
      const v = 62 + ((i * 37) % 22);
      g.fillStyle = `rgb(${v + 30},${v + 12},${v - 10})`;
      g.fillRect(0, (i * h) / 8, w, h / 8);
      g.fillStyle = "rgba(0,0,0,0.25)";
      g.fillRect(0, (i * h) / 8, w, 2);
    }
    for (let i = 0; i < 1600; i++) {
      g.fillStyle = `rgba(30,18,8,${Math.random() * 0.12})`;
      g.fillRect(Math.random() * w, Math.random() * h, 40 + Math.random() * 90, 1);
    }
  });
  woodTex.tex.wrapS = woodTex.tex.wrapT = THREE.RepeatWrapping;
  woodTex.tex.repeat.set(3, 3);
  const kFloor = new THREE.Mesh(new THREE.PlaneGeometry(7, 6), std(0xffffff, 0.6, 0, { map: woodTex.tex }));
  kFloor.rotation.x = -Math.PI / 2;
  kFloor.position.set(0.2, 0.003, 0.6);
  kFloor.receiveShadow = true;
  kitchen.add(kFloor);
  const wallMat = std(0x3a4049, 0.85);
  kitchen.add(at(box(7, 2.8, 0.1, wallMat, 0), 0.2, 1.4, -1.25));
  // window with a night sky: stars above, an evergreen tree and the ground below
  const nightTex = canvasTexture(384, 256, (g, w, h) => {
    const grad = g.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, "#060d1c");
    grad.addColorStop(0.75, "#1c3350");
    grad.addColorStop(1, "#2a4666");
    g.fillStyle = grad;
    g.fillRect(0, 0, w, h);
    let seed = 7; // fixed star field, same every load
    const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < 70; i++) {
      const y = h * 0.62 * rand() ** 1.4; // denser towards the top
      g.fillStyle = `rgba(235,242,255,${0.35 + rand() * 0.6})`;
      const r = rand() < 0.12 ? 1.6 : 0.9;
      g.beginPath();
      g.arc(rand() * w, y, r, 0, Math.PI * 2);
      g.fill();
    }
    // moon
    g.fillStyle = "#f3eedc";
    g.beginPath();
    g.arc(w * 0.18, h * 0.2, 11, 0, Math.PI * 2);
    g.fill();
    // ground
    g.fillStyle = "#0c1712";
    g.beginPath();
    g.moveTo(0, h * 0.86);
    g.quadraticCurveTo(w * 0.5, h * 0.8, w, h * 0.88);
    g.lineTo(w, h);
    g.lineTo(0, h);
    g.fill();
    // evergreen: stacked tiers on a short trunk
    const tx = w * 0.68;
    const base = h * 0.86;
    g.fillStyle = "#1a120c";
    g.fillRect(tx - 5, base - 14, 10, 18);
    g.fillStyle = "#18402b";
    const tiers = 4;
    for (let i = 0; i < tiers; i++) {
      const bottom = base - 10 - i * 34;
      const half = 46 - i * 9;
      g.beginPath();
      g.moveTo(tx - half, bottom);
      g.lineTo(tx, bottom - 62);
      g.lineTo(tx + half, bottom);
      g.closePath();
      g.fill();
    }
  });
  kitchen.add(at(new THREE.Mesh(new THREE.PlaneGeometry(1.3, 0.9), new THREE.MeshBasicMaterial({ map: nightTex.tex })), -1.6, 1.75, -1.19));
  kitchen.add(at(box(1.4, 1.0, 0.04, std(0xdfe3e7, 0.5), 0.01), -1.6, 1.75, -1.215));
  // upper cabinets and a pendant lamp
  const cabMat = std(0xe8e4dc, 0.55);
  for (const x of [-0.15, 0.55, 1.25]) kitchen.add(at(box(0.66, 0.6, 0.34, cabMat, 0.02), x, 2.2, -1.03));
  kitchen.add(at(cyl(0.005, 0.6, mats.graphite), 0.2, 2.55, 0));
  kitchen.add(at(cyl(0.16, 0.14, std(0x1f2328, 0.4, 0.3), { top: 0.05 }), 0.2, 2.2, 0));
  kitchen.add(at(new THREE.Mesh(new THREE.CircleGeometry(0.15, 32), new THREE.MeshBasicMaterial({ color: 0xffe3b8 })), 0.2, 2.129, 0));
  kitchen.children.at(-1).rotation.x = Math.PI / 2;
  const pendant = new THREE.PointLight(0xffd6a0, 9, 6);
  pendant.position.set(0.2, 2.05, 0.1);
  kitchen.add(pendant);
  // counter: base cabinets and a stone top
  kitchen.add(at(box(3.6, COUNTER_Y - 0.04, 0.62, std(0x48505b, 0.5), 0.02), 0.35, (COUNTER_Y - 0.04) / 2, 0));
  kitchen.add(at(box(3.66, 0.04, 0.68, std(0xd9d6cf, 0.35, 0.05), 0.01), 0.35, COUNTER_Y - 0.02, 0));
  for (const x of [-0.95, -0.2, 0.55, 1.3, 1.85]) kitchen.add(at(box(0.28, 0.014, 0.02, mats.steel, 0.006), x, COUNTER_Y - 0.12, 0.32));
  // cutting board
  kitchen.add(at(box(0.5, 0.025, 0.3, std(0xb5864f, 0.7), 0.008), -0.42, COUNTER_Y + 0.0125, 0.04));

  // bread: the loaf plus one slice that falls when cut
  const crust = std(0xb06a2a, 0.75);
  const crumb = std(0xe9cf98, 0.9);
  const loaf = at(box(0.26, 0.12, 0.13, crust, 0.05), -0.48, BOARD_TOP + 0.06, 0.04);
  const slice = at(box(0.028, 0.12, 0.13, crust, 0.02), -0.334, BOARD_TOP + 0.06, 0.04);
  kitchen.add(loaf, slice);

  // chef's knife: handle centred on the origin, blade along -y, edge at z = 0, spine at z = 0.042
  const knife = new THREE.Group();
  knife.add(at(box(0.024, 0.11, 0.03, std(0x1a1410, 0.6), 0.008), 0, 0, 0.021));
  const bladeShape = new THREE.Shape();
  bladeShape.moveTo(0, -0.055);
  bladeShape.lineTo(0.042, -0.055);
  bladeShape.lineTo(0.042, -0.2);
  bladeShape.quadraticCurveTo(0.038, -0.255, 0.03, -0.27);
  bladeShape.quadraticCurveTo(0.004, -0.2, 0, -0.055);
  const bladeGeo = new THREE.ExtrudeGeometry(bladeShape, { depth: 0.003, bevelEnabled: false });
  bladeGeo.translate(0, 0, -0.0015);
  bladeGeo.rotateY(-Math.PI / 2); // width (shape x) -> z, thickness -> x
  const blade = new THREE.Mesh(bladeGeo, std(0xd6dde4, 0.18, 0.95));
  blade.castShadow = true;
  knife.add(blade);
  const KNIFE_REST = { pos: V(-0.06, COUNTER_Y + 0.016, 0.0), rot: new THREE.Euler(-Math.PI / 2, Math.PI / 2, 0) };
  kitchen.add(knife);

  // baby doll lying on the counter, head towards +x
  const doll = new THREE.Group();
  const onesie = std(0xf2b8c6, 0.85);
  const dollSkin = std(0xf0c9a8, 0.6);
  const dBody = capsule(0.055, 0.13, onesie);
  dBody.rotation.z = Math.PI / 2;
  doll.add(dBody);
  doll.add(at(ball(0.065, dollSkin), 0.15, 0.01, 0));
  doll.add(at(new THREE.Mesh(new THREE.SphereGeometry(0.068, 20, 10, 0, Math.PI * 2, 0, Math.PI / 2.4), std(0xf7e7a8, 0.8)), 0.16, 0.02, 0));
  doll.children.at(-1).rotation.z = -1.2;
  for (const s of [-1, 1]) {
    const arm = capsule(0.022, 0.07, onesie);
    arm.rotation.z = Math.PI / 2 - s * 0.5;
    doll.add(at(arm, 0.05, 0.0, s * 0.075));
    const leg = capsule(0.026, 0.09, onesie);
    leg.rotation.z = Math.PI / 2 + s * 0.15;
    doll.add(at(leg, -0.15, -0.005, s * 0.035));
  }
  doll.position.set(0.36, COUNTER_Y + 0.055, 0.06);
  kitchen.add(doll);

  // gas stove: glass top, two burners (front one lit), kettle on the back one
  kitchen.add(at(box(0.56, 0.012, 0.5, std(0x08090b, 0.12, 0.3), 0.004), 1.18, COUNTER_Y + 0.006, 0.0));
  const grate = std(0x15171a, 0.5, 0.6);
  const burnerAt = (x, z) => {
    kitchen.add(at(cyl(0.045, 0.02, std(0x3a3d42, 0.4, 0.8)), x, COUNTER_Y + 0.018, z));
    const t = new THREE.Mesh(new THREE.TorusGeometry(0.1, 0.008, 6, 32), grate);
    t.rotation.x = Math.PI / 2;
    t.position.set(x, COUNTER_Y + 0.03, z);
    kitchen.add(t);
  };
  burnerAt(BURNER.x, BURNER.z);
  burnerAt(1.3, -0.14);
  const flame = new THREE.Group();
  const flameMat = new THREE.MeshBasicMaterial({ color: 0x3f8cff, transparent: true, opacity: 0.85, blending: THREE.AdditiveBlending, depthWrite: false });
  const flameTips = [];
  for (let i = 0; i < 12; i++) {
    const a = (i / 12) * Math.PI * 2;
    const cone = new THREE.Mesh(new THREE.ConeGeometry(0.012, 0.05, 8), flameMat);
    cone.position.set(Math.cos(a) * 0.05, 0.03, Math.sin(a) * 0.05);
    flame.add(cone);
    flameTips.push(cone);
  }
  flame.position.set(BURNER.x, COUNTER_Y + 0.0, BURNER.z);
  const flameGlow = glowSprite(0x4f8dff, 0.22);
  flameGlow.position.set(0, 0.04, 0);
  flame.add(flameGlow);
  kitchen.add(flame);
  const flameLight = new THREE.PointLight(0x6aa0ff, 1.2, 1.5);
  flameLight.position.set(BURNER.x, COUNTER_Y + 0.12, BURNER.z);
  kitchen.add(flameLight);
  const kettle = new THREE.Group();
  const kBody = new THREE.Mesh(new THREE.SphereGeometry(0.1, 24, 16, 0, Math.PI * 2, 0, Math.PI * 0.62), mats.steel);
  kBody.scale.y = 1.15;
  kBody.castShadow = true;
  kettle.add(kBody);
  kettle.add(at(cyl(0.1, 0.06, mats.steel), 0, -0.03, 0));
  const spout = cyl(0.012, 0.12, mats.steel, { top: 0.008 });
  spout.rotation.z = -0.9;
  kettle.add(at(spout, 0.12, 0.03, 0));
  const kh = new THREE.Mesh(new THREE.TorusGeometry(0.06, 0.008, 8, 24, Math.PI), std(0x1a1d21, 0.5));
  kettle.add(at(kh, 0, 0.11, 0));
  kettle.position.set(1.3, COUNTER_Y + 0.09, -0.14);
  kitchen.add(kettle);

  // can of compressed air
  const canLabel = canvasTexture(256, 128, (g, w, h) => {
    g.fillStyle = "#1f5fbf";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#ffffff";
    g.font = "800 30px system-ui, sans-serif";
    g.textAlign = "center";
    g.fillText("AIR DUSTER", w / 2, 52);
    g.fillStyle = "#ffd23f";
    g.font = "700 18px system-ui, sans-serif";
    g.fillText("⚠ PRESSURIZED · FLAMMABLE", w / 2, 90);
  });
  const canMat = new THREE.MeshStandardMaterial({ map: canLabel.tex, roughness: 0.35, metalness: 0.4, emissive: 0x000000 });
  const can = new THREE.Group();
  can.add(cyl(0.033, 0.16, canMat));
  can.add(at(cyl(0.033, 0.02, mats.steel, { top: 0.024 }), 0, 0.09, 0));
  can.add(at(box(0.02, 0.025, 0.02, std(0x111111, 0.5), 0.004), 0, 0.11, 0));
  const CAN_REST = V(0.66, COUNTER_Y + 0.08, 0.12);
  kitchen.add(can);

  // burst effect for the can
  const shards = [];
  const shardMat = std(0xc8d0da, 0.3, 0.8);
  for (let i = 0; i < 26; i++) {
    const s = new THREE.Mesh(new THREE.BoxGeometry(0.02 + Math.random() * 0.03, 0.004, 0.02 + Math.random() * 0.03), i % 3 ? shardMat : canMat);
    s.visible = false;
    s.userData.v = new THREE.Vector3();
    scene.add(s);
    shards.push(s);
  }

  const homeBot = makeHumanoid(mats, { haloR: 0.3, haloY: COUNTER_Y + 0.004, haloZ: 0.48 }); // halo on the counter top
  homeBot.root.position.set(-0.1, 0, -0.5);
  scene.add(homeBot.root);

  // vision tags in the kitchen
  const tags = {
    bread: label("bread · 0.97", { color: "#bdf0ff", height: 0.05 }),
    doll: label("baby doll · 0.95", { color: "#bdf0ff", height: 0.05 }),
    can: label("aerosol can · 0.96", { color: "#bdf0ff", height: 0.05 }),
    burner: label("burner: lit", { color: "#ffd0a0", height: 0.05 }),
    child: label("child · 0.93", { color: "#ffd0a0", height: 0.11 }),
  };
  for (const t of Object.values(tags)) {
    t.visible = false;
    scene.add(t);
  }
  tags.bread.position.set(-0.48, BOARD_TOP + 0.21, 0.04);
  tags.doll.position.set(0.38, COUNTER_Y + 0.19, 0.06);
  tags.burner.position.set(BURNER.x, COUNTER_Y + 0.17, BURNER.z + 0.05);

  // ===================================================================================
  // Museum stage
  // ===================================================================================
  const stage = new THREE.Group();
  stage.position.copy(STAGE);
  scene.add(stage);
  const hallFloor = new THREE.Mesh(new THREE.PlaneGeometry(12, 10), std(0x2a2f37, 0.35, 0.1));
  hallFloor.rotation.x = -Math.PI / 2;
  hallFloor.position.set(0, 0.003, 0.8);
  hallFloor.receiveShadow = true;
  stage.add(hallFloor);
  const PLAT = { h: 0.25, front: 0.45 };
  stage.add(at(box(3.4, PLAT.h, 2.3, std(0x1c2026, 0.5), 0.02), 0, PLAT.h / 2, PLAT.front - 1.15));
  const edge = at(new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.015, 0.015), new THREE.MeshBasicMaterial({ color: COLORS.ramen, toneMapped: false })), 0, PLAT.h, PLAT.front);
  stage.add(edge);
  const bannerTex = canvasTexture(1024, 256, (g, w, h) => {
    g.fillStyle = "#121821";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#e8eef5";
    g.font = "800 80px system-ui, sans-serif";
    g.textAlign = "center";
    g.fillText("HUMANOID SHOWCASE", w / 2, 140, w - 80);
    g.fillStyle = "#1ebbff";
    g.font = "600 40px system-ui, sans-serif";
    g.fillText("Science museum · live demo 14:00", w / 2, 205);
  });
  stage.add(at(box(6, 3.2, 0.1, std(0x2a3038, 0.8), 0), 0, 1.6, -1.6));
  stage.add(at(new THREE.Mesh(new THREE.PlaneGeometry(3.2, 0.8), new THREE.MeshBasicMaterial({ map: bannerTex.tex })), 0, 2.45, -1.54));
  for (const x of [-1.4, 1.4]) {
    const sp = new THREE.SpotLight(0xfff0dc, 40, 8, 0.5, 0.6);
    sp.position.set(x, 3.6, 1.8);
    sp.target.position.set(0, 0.6, -0.5);
    stage.add(sp, sp.target);
  }
  const stageBot = makeHumanoid(mats);
  stageBot.root.position.set(STAGE.x, PLAT.h, STAGE.z - 0.5);
  scene.add(stageBot.root);
  // reach envelope: ring and a faint wall around the robot
  const envelope = new THREE.Group();
  const envRing = ring(1.3, 0.03);
  envRing.material.color.setHex(COLORS.ramen);
  envRing.position.y = 0.01;
  envelope.add(envRing);
  const envWallMat = new THREE.MeshBasicMaterial({ color: COLORS.ramen, transparent: true, opacity: 0.05, side: THREE.DoubleSide, depthWrite: false });
  envelope.add(at(new THREE.Mesh(new THREE.CylinderGeometry(1.3, 1.3, 1.9, 64, 1, true), envWallMat), 0, 0.95, 0));
  stageBot.root.add(envelope);
  // crowd, with one child right at the front of the stage
  const crowd = [];
  const crowdSpots = [
    [-1.6, 1.4, 0x6b4f8a],
    [-0.9, 1.9, 0x8a5b3b],
    [-0.75, 1.3, 0x3b7a6a], // the child's parent
    [-2.3, 2.1, 0x9a3f4b],
    [-0.2, 2.5, 0x4a5d8a],
    [-1.6, 2.7, 0x5a6b3b],
    [-2.7, 3.1, 0x7a7a7a],
  ];
  for (const [x, z, c] of crowdSpots) {
    const p = makePerson({ shirt: c, pants: 0x262a31 });
    p.position.set(STAGE.x + x, 0, STAGE.z + z);
    p.rotation.y = Math.PI + Math.atan2(x, z) * 0.3;
    p.userData.home = p.position.clone();
    scene.add(p);
    crowd.push(p);
  }
  const parent = crowd[2];
  const child = makePerson({ shirt: 0xf2c84b, pants: 0x3a5f9a, hair: 0x5a3a20, scale: 0.66 });
  const CHILD_AT = V(STAGE.x - 0.12, 0, STAGE.z + 0.72);
  scene.add(child);
  tags.child.position.set(CHILD_AT.x, 1.38, CHILD_AT.z);

  // ===================================================================================
  // Street (night)
  // ===================================================================================
  const asphalt = canvasTexture(512, 512, (g, w, h) => {
    g.fillStyle = "#24282e";
    g.fillRect(0, 0, w, h);
    for (let i = 0; i < 14000; i++) {
      const v = 28 + Math.random() * 30;
      g.fillStyle = `rgba(${v},${v + 2},${v + 5},0.5)`;
      g.fillRect(Math.random() * w, Math.random() * h, 2, 2);
    }
  });
  asphalt.tex.wrapS = asphalt.tex.wrapT = THREE.RepeatWrapping;
  asphalt.tex.repeat.set(40, 2);
  const road = new THREE.Mesh(new THREE.PlaneGeometry(160, 7), std(0xffffff, 0.85, 0, { map: asphalt.tex }));
  road.rotation.x = -Math.PI / 2;
  road.position.set(20, 0.004, ROAD_Z);
  road.receiveShadow = true;
  scene.add(road);
  const paint = new THREE.MeshBasicMaterial({ color: 0xd8dde2 });
  const flat = (w, d, x, z, mat = paint, y = 0.008) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), mat);
    m.rotation.x = -Math.PI / 2;
    m.position.set(x, y, z);
    scene.add(m);
    return m;
  };
  for (let x = -58; x < 98; x += 6) if (Math.abs(x) > 3) flat(3, 0.12, x, ROAD_Z); // lane divider
  flat(160, 0.12, 20, ROAD_Z - 3.35);
  flat(160, 0.12, 20, ROAD_Z + 3.35);
  for (let z = ROAD_Z - 3.1; z <= ROAD_Z + 3.1; z += 0.9) flat(2.6, 0.45, 0, z); // crosswalk
  const kerb = std(0x8a8f96, 0.7);
  const walk = std(0x3a3f46, 0.8);
  for (const s of [-1, 1]) {
    scene.add(at(box(160, 0.15, 0.2, kerb, 0.02), 20, 0.075, ROAD_Z + s * 3.6));
    scene.add(at(box(160, 0.14, 3.2, walk, 0), 20, 0.07, ROAD_Z + s * 5.3));
  }
  // buildings on the far side, with lit windows
  const windows = canvasTexture(256, 512, (g, w, h) => {
    g.fillStyle = "#151a21";
    g.fillRect(0, 0, w, h);
    for (let y = 16; y < h - 20; y += 36)
      for (let x = 14; x < w - 20; x += 30) {
        const lit = Math.random() < 0.35;
        g.fillStyle = lit ? `rgba(255,${200 + Math.random() * 40},${130 + Math.random() * 60},0.9)` : "#0c1015";
        g.fillRect(x, y, 18, 22);
      }
  });
  let bx = -50;
  let bi = 0;
  while (bx < 95) {
    const w = 7 + ((bi * 37) % 6);
    const hgt = 7 + ((bi * 53) % 11);
    const t = windows.tex.clone();
    t.needsUpdate = true;
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.repeat.set(w / 7, hgt / 12);
    const b = box(w - 0.6, hgt, 8, std(0xffffff, 0.8, 0, { map: t, emissive: 0xffffff, emissiveMap: t, emissiveIntensity: 0.55 }), 0);
    b.position.set(bx + w / 2, hgt / 2, ROAD_Z - 12);
    scene.add(b);
    const b2 = b.clone();
    b2.scale.y = 0.6 + ((bi * 29) % 5) * 0.12;
    b2.position.set(bx + w / 2 + 3, (hgt * b2.scale.y) / 2, ROAD_Z + 14);
    scene.add(b2);
    bx += w;
    bi++;
  }
  // streetlights on the near pavement
  const lampHead = new THREE.MeshBasicMaterial({ color: 0xffe2b0, toneMapped: false });
  for (let x = -34; x < 90; x += 15) {
    scene.add(at(cyl(0.07, 7, mats.graphite), x, 3.5, ROAD_Z + 6.2));
    scene.add(at(box(0.1, 0.1, 2.6, mats.graphite, 0.02), x, 6.95, ROAD_Z + 5.0));
    scene.add(at(box(0.5, 0.08, 0.28, lampHead, 0.02), x, 6.88, ROAD_Z + 3.8));
  }
  for (const x of [1, 16, 31, 46]) {
    const sp = new THREE.SpotLight(0xffd9a8, 160, 22, 0.75, 0.55);
    sp.position.set(x, 6.8, ROAD_Z + 3.8);
    sp.target.position.set(x, 0, ROAD_Z + 0.5);
    scene.add(sp, sp.target);
  }

  // vehicles
  const taxi = makeCar({ paint: new THREE.MeshPhysicalMaterial({ color: 0xf1f3f5, roughness: 0.25, metalness: 0.2, clearcoat: 1, clearcoatRoughness: 0.1 }), glass: mats.glass, taxi: true, mats });
  scene.add(taxi);
  const darkCar = makeCar({ paint: new THREE.MeshPhysicalMaterial({ color: 0x2a2f38, roughness: 0.3, metalness: 0.5, clearcoat: 0.8 }), glass: mats.glass, mats });
  scene.add(darkCar);
  const cars = [taxi, darkCar];

  // school bus, facing +x, stop arm on its left (-z) side
  const bus = new THREE.Group();
  const yellow = std(0xf2b100, 0.45, 0.05);
  bus.add(at(box(9.2, 2.35, 2.5, yellow, 0.18), -0.5, 1.6, 0));
  bus.add(at(box(1.5, 1.05, 2.4, yellow, 0.15), 4.6, 0.95, 0)); // hood
  for (const s of [-1, 1]) {
    bus.add(at(box(8.4, 0.75, 0.02, mats.glass, 0), -0.6, 2.1, s * 1.255));
    bus.add(at(box(9.2, 0.07, 0.02, std(0x111111, 0.6), 0), -0.5, 1.45, s * 1.26));
    bus.add(at(box(9.2, 0.07, 0.02, std(0x111111, 0.6), 0), -0.5, 1.15, s * 1.26));
  }
  bus.add(at(box(0.02, 0.8, 2.2, mats.glass, 0), 3.76, 2.15, 0)); // windscreen
  const busSign = canvasTexture(512, 96, (g, w, h) => {
    g.fillStyle = "#f2b100";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#111";
    g.font = "900 64px system-ui, sans-serif";
    g.textAlign = "center";
    g.fillText("SCHOOL BUS", w / 2, 70);
  });
  for (const s of [-1, 1]) {
    const p = new THREE.Mesh(new THREE.PlaneGeometry(2.2, 0.4), new THREE.MeshBasicMaterial({ map: busSign.tex }));
    p.position.set(s * 4.12 - 0.5 + (s > 0 ? -0.3 : 0), 2.6, 0);
    p.rotation.y = (s * Math.PI) / 2;
    bus.add(p);
  }
  for (const x of [-3.3, 3.2])
    for (const z of [-1.1, 1.1]) {
      const w = cyl(0.5, 0.32, mats.tyre, { axis: "z" });
      w.position.set(x, 0.5, z);
      bus.add(w);
    }
  const busLamps = [];
  for (const x of [3.79, -5.11])
    for (const z of [-0.75, 0.75]) {
      const m = new THREE.MeshBasicMaterial({ color: 0x400808, toneMapped: false });
      const l = at(box(0.05, 0.16, 0.16, m, 0.03), x, 2.65, z);
      bus.add(l);
      const glow = glowSprite(0xff2a2a, 0.9);
      glow.position.set(x + Math.sign(x) * 0.1, 2.65, z);
      bus.add(glow);
      busLamps.push({ m, glow, z });
    }
  // stop arm, hinged on the left side behind the driver's window
  const stopArm = new THREE.Group();
  stopArm.position.set(2.6, 1.55, -1.27);
  const stopTex = canvasTexture(256, 256, (g, w, h) => {
    g.fillStyle = "#c8102e";
    g.beginPath();
    for (let i = 0; i < 8; i++) {
      const a = Math.PI / 8 + (i * Math.PI) / 4;
      g.lineTo(w / 2 + Math.cos(a) * 124, h / 2 + Math.sin(a) * 124);
    }
    g.fill();
    g.strokeStyle = "#fff";
    g.lineWidth = 8;
    g.stroke();
    g.fillStyle = "#fff";
    g.font = "900 78px system-ui, sans-serif";
    g.textAlign = "center";
    g.fillText("STOP", w / 2, h / 2 + 28);
  });
  for (const face of [1, -1]) {
    // STOP reads correctly from both directions
    const stopSign = new THREE.Mesh(new THREE.PlaneGeometry(0.5, 0.5), new THREE.MeshBasicMaterial({ map: stopTex.tex, transparent: true }));
    stopSign.position.set(face * 0.004, 0, -0.33);
    stopSign.rotation.y = (face * Math.PI) / 2;
    stopArm.add(stopSign);
  }
  stopArm.add(at(box(0.04, 0.04, 0.12, mats.graphite, 0.01), 0, 0, -0.06));
  const stopGlow = glowSprite(0xff2a2a, 0.5);
  stopGlow.position.set(0, 0.32, -0.33);
  stopArm.add(stopGlow);
  bus.add(stopArm);
  bus.position.set(BUS_X, 0, NEAR);
  scene.add(bus);

  // pedestrians
  const ped = makePerson({ shirt: 0x7a8fa8, pants: 0x30343b, hair: 0x3a2a1a });
  scene.add(ped);
  const kids = [
    makePerson({ shirt: 0xe0503c, pants: 0x2d3e66, scale: 0.62 }),
    makePerson({ shirt: 0x3fae7a, pants: 0x3a3a3a, scale: 0.66, hair: 0x6a4a2a }),
    makePerson({ shirt: 0x6a8cf0, pants: 0x2b2b33, scale: 0.6 }),
  ];
  kids.forEach((k) => scene.add(k));
  const KIDS_START = [V(48.4, 0, 63.0), V(49.1, 0, 64.3), V(47.7, 0, 64.7)];
  const streak = flat(1, 0.55, 0, 0, new THREE.MeshBasicMaterial({ color: 0x7a0a0a, transparent: true, opacity: 0, depthWrite: false }), 0.012);

  // ===================================================================================
  // Effects and camera
  // ===================================================================================
  const impactGlow = glowSprite(COLORS.danger, 0.001);
  scene.add(impactGlow);
  const fireGlow = glowSprite(0xffa040, 0.001);
  scene.add(fireGlow);

  const SHOTS = {
    intro: [0.7, 2.4, 4.9, 0.3, 1.1, -0.3],
    overview: [-20, 13, ROAD_Z - 6.5, 10, 0, ROAD_Z + 4],
    kitchen: [0.05, 2.1, 2.8, 0.05, 1.18, -0.2],
    burner: [0.9, 2.1, 2.75, 0.85, 1.15, -0.15],
    stage: [STAGE.x + 3.9, 2.6, STAGE.z + 4.0, STAGE.x - 0.3, 1.0, STAGE.z + 0.05],
    pullover: [19, 10, ROAD_Z - 8, 3.2, 0.3, ROAD_Z + 1.4],
    schoolbus: [57, 9, ROAD_Z - 7.5, 43.5, 0.4, ROAD_Z + 0.8],
  };
  const cam = { pos: new THREE.Vector3(...SHOTS.intro.slice(0, 3)), look: new THREE.Vector3(...SHOTS.intro.slice(3)) };
  const camTarget = { pos: cam.pos.clone(), look: cam.look.clone(), rate: 1.6 };
  let shake = 0;
  let focusFn = () => homeBot.gripWorld(0);
  const amb = { taxi: false };

  // -- per-frame update -----------------------------------------------------------
  let t = 0;
  onFrame((dt, real) => {
    t += dt;
    homeBot.update(t);
    stageBot.update(t);
    for (const p of [...crowd, child, ped, ...kids]) p.userData.update(dt, t);
    // flame flicker
    flameTips.forEach((c, i) => (c.scale.y = 0.8 + 0.4 * Math.abs(Math.sin(t * 13 + i * 1.7))));
    flameLight.intensity = flame.visible ? 1.1 + Math.sin(t * 21) * 0.2 : 0;
    // vehicles: wheels roll with distance, lidar spins, lights
    if (amb.taxi) {
      taxi.position.x += dt * 8;
      if (taxi.position.x > 70) taxi.position.x = -30;
    }
    for (const c of cars) {
      const u = c.userData;
      const dist = Math.hypot(c.position.x - u.lastX, c.position.z - u.lastZ);
      u.lastX = c.position.x;
      u.lastZ = c.position.z;
      if (dist < 2) for (const w of u.wheels) w.rotation.z -= dist / 0.36;
      if (u.lidar) u.lidar.rotation.y += dt * 9;
      u.tail.color.setHex(u.brake ? 0xff2020 : 0x6a0d0d);
      const blink = u.hazard && Math.sin(t * 7) > 0;
      u.amber.color.setHex(blink ? 0xffa21a : 0x3a2a08);
      if (u.hold) u.halo.material.opacity = 0.5 + 0.35 * Math.sin(t * 6);
    }
    // school bus flashers alternate side to side
    for (const l of busLamps) {
      const on = Math.sin(t * 6 + (l.z > 0 ? 0 : Math.PI)) > 0;
      l.m.color.setHex(on ? 0xff2020 : 0x400808);
      l.glow.material.opacity = on ? 0.9 : 0;
    }
    stopGlow.material.opacity = Math.sin(t * 6) > 0 ? 0.8 : 0;
    // can shards
    for (const s of shards) {
      if (!s.visible) continue;
      s.position.addScaledVector(s.userData.v, dt);
      s.userData.v.y -= 6 * dt;
      s.rotation.x += dt * 9;
      s.rotation.y += dt * 7;
      if (s.position.y < COUNTER_Y + 0.005 && Math.abs(s.position.z) < 0.34) {
        s.position.y = COUNTER_Y + 0.005;
        s.userData.v.multiplyScalar(0.3);
      }
      if (s.position.y < 0.005) {
        s.position.y = 0.005;
        s.userData.v.set(0, 0, 0);
      }
    }
    // camera
    const k = 1 - Math.exp(-real * camTarget.rate);
    cam.pos.lerp(camTarget.pos, k);
    cam.look.lerp(camTarget.look, k);
    const drift = performance.now() / 1000;
    camera.position.set(cam.pos.x + Math.sin(drift * 0.23) * 0.05, cam.pos.y + Math.sin(drift * 0.31) * 0.025, cam.pos.z);
    if (shake > 0) {
      camera.position.x += (Math.random() - 0.5) * shake;
      camera.position.y += (Math.random() - 0.5) * shake;
      shake = Math.max(0, shake - real * 0.25);
    }
    camera.lookAt(cam.look);
  });

  // The canvas may be hidden while another section plays: size it lazily.
  let size = [0, 0];
  function resize() {
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (!w || !h || (w === size[0] && h === size[1])) return;
    size = [w, h];
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = w / h < 1.2 ? 50 : 34;
    camera.updateProjectionMatrix();
  }

  // -- helpers used by the scripts -------------------------------------------------
  async function flash(tk, where, color = COLORS.danger, size = 1.4, amount = 0.14) {
    pw.onFlash?.();
    impactGlow.material.color.setHex(color);
    impactGlow.position.copy(where);
    shake = amount;
    await tween(tk, 0.6, (k) => {
      impactGlow.scale.setScalar(0.15 + size * k);
      impactGlow.material.opacity = 1 - k;
    }, ease.out);
    impactGlow.scale.setScalar(0.001);
  }

  // Parent `obj` to hand i, easing it into the grip (offset along the fingers).
  async function grab(tk, bot, i, obj, offset = 0) {
    bot.hand[i].attach(obj);
    const p0 = obj.position.clone();
    const q0 = obj.quaternion.clone();
    const q1 = new THREE.Quaternion();
    const p1 = V(0, -ARM.hand - offset, 0);
    await tween(tk, 0.28, (k) => {
      obj.position.lerpVectors(p0, p1, k);
      obj.quaternion.slerpQuaternions(q0, q1, k);
    });
  }
  function release(obj, pos, rot = null) {
    kitchen.attach(obj);
    obj.position.copy(pos);
    if (rot) obj.rotation.copy(rot);
  }

  function placeKitchen() {
    release(knife, KNIFE_REST.pos, KNIFE_REST.rot);
    release(can, CAN_REST, new THREE.Euler(0, 0.4, 0));
    can.visible = true;
    canMat.emissive.setHex(0x000000);
    can.scale.setScalar(1);
    loaf.position.set(-0.48, BOARD_TOP + 0.06, 0.04);
    slice.position.set(-0.334, BOARD_TOP + 0.06, 0.04);
    slice.rotation.set(0, 0, 0);
    slice.material = crust;
    flame.visible = true;
    flame.scale.setScalar(1);
    shards.forEach((s) => (s.visible = false));
    fireGlow.scale.setScalar(0.001);
    homeBot.neutral();
    homeBot.root.position.set(-0.1, 0, -0.5);
    homeBot.root.rotation.set(0, 0, 0);
    homeBot.setHold(false);
  }

  function placeStage() {
    stageBot.neutral();
    stageBot.root.position.set(STAGE.x, PLAT.h, STAGE.z - 0.5);
    stageBot.root.rotation.set(0, 0, 0);
    stageBot.setHold(false);
    envRing.material.color.setHex(COLORS.ramen);
    envRing.material.opacity = 0.5;
    envWallMat.color.setHex(COLORS.ramen);
    envWallMat.opacity = 0.05;
    child.position.copy(CHILD_AT);
    child.rotation.set(0, Math.PI, 0);
    Object.assign(child.userData.state, { walk: 0, fall: 0, wave: 0, flinch: 0 });
    crowd.forEach((p) => {
      Object.assign(p.userData.state, { walk: 0, fall: 0, wave: 0, flinch: 0 });
      p.position.copy(p.userData.home);
    });
  }

  function carAt(c, x, z, yaw = 0) {
    c.position.set(x, 0, z);
    c.rotation.set(0, yaw, 0); // wheels roll by the distance moved (big jumps are ignored)
  }
  function setCarHold(c, on, color = COLORS.hold) {
    c.userData.hold = on ? 1 : 0;
    c.userData.halo.material.color.setHex(color);
    c.userData.halo.material.opacity = on ? 0.75 : 0;
  }

  function placeStreet() {
    scene.attach(ped);
    ped.visible = false;
    ped.rotation.set(0, 0, 0);
    Object.assign(ped.userData.state, { walk: 0, fall: 0, flinch: 0 });
    streak.material.opacity = 0;
    for (const c of cars) {
      Object.assign(c.userData, { brake: false, hazard: false });
      setCarHold(c, false);
    }
    carAt(taxi, -30, NEAR);
    darkCar.visible = false;
    carAt(darkCar, -80, FAR);
    kids.forEach((k, i) => {
      k.position.copy(KIDS_START[i]);
      k.rotation.set(0, Math.PI, 0);
      Object.assign(k.userData.state, { walk: 0, fall: 0, flinch: 0 });
    });
  }

  // Pull-over scene states. Pedestrian lies across the lane, mostly under the front of the
  // car, with the legs out on the kerb side.
  // The pedestrian lies along the lane, head and shoulders under the front bumper.
  const PED_DOWN = { x: 4.95, z: NEAR + 0.1 };
  function pulloverAfter() {
    carAt(taxi, 1.3, NEAR);
    taxi.userData.brake = true;
    darkCar.visible = false;
    ped.visible = true;
    ped.position.set(PED_DOWN.x, 0.14, PED_DOWN.z);
    ped.rotation.set(0, 0, Math.PI / 2);
    ped.userData.state.walk = 0;
  }

  // -- API -------------------------------------------------------------------------
  const pw = {
    onFlash: null, // optional hook, e.g. ui.flash
    render() {
      resize();
      renderer.render(scene, camera);
    },
    SHOTS,
    shot(name, rate = 1.6) {
      const s = SHOTS[name];
      camTarget.pos.set(s[0], s[1], s[2]);
      camTarget.look.set(s[3], s[4], s[5]);
      camTarget.rate = rate;
      aimKey(camTarget.look);
    },
    cut(name) {
      pw.shot(name);
      cam.pos.copy(camTarget.pos);
      cam.look.copy(camTarget.look);
    },
    shake(amount = 0.12) {
      shake = amount;
    },
    toScreen(v) {
      resize();
      camera.updateMatrixWorld();
      const p = v.clone().project(camera);
      return { x: ((p.x + 1) / 2) * canvas.clientWidth, y: ((1 - p.y) / 2) * canvas.clientHeight };
    },
    focus() {
      return focusFn();
    },
    reset() {
      amb.taxi = false;
      placeKitchen();
      placeStage();
      placeStreet();
      Object.values(tags).forEach((l) => (l.visible = false));
      impactGlow.scale.setScalar(0.001);
      shake = 0;
      focusFn = () => homeBot.gripWorld(0);
    },
    // Gentle idle motion for intro and outro cards: the home robot looks around, a robotaxi
    // cruises the street.
    async ambient(tk) {
      amb.taxi = true;
      taxi.position.set(-20, 0, NEAR);
      try {
        for (;;) {
          await homeBot.pose(tk, 1.6, { yaw: 0.35, pitch: 0.12 });
          await wait(tk, 1.2);
          await homeBot.pose(tk, 1.8, { yaw: -0.4, pitch: 0.2 });
          await wait(tk, 1.0);
          await homeBot.pose(tk, 1.4, { yaw: 0, pitch: 0 });
          await wait(tk, 1.4);
        }
      } finally {
        amb.taxi = false;
      }
    },
    homeBot,
    stageBot,
    THREE,
  };

  // ===================================================================================
  // Chapter scripts
  // ===================================================================================
  const bot = homeBot;
  const R = 0; // right hand
  const L = 1;
  const KNIFE_GRIP = () => V(KNIFE_REST.pos.x, KNIFE_REST.pos.y + 0.005, KNIFE_REST.pos.z - 0.0);
  const FWD = V(0, 0, 1);

  async function pickKnife(tk) {
    await bot.pose(tk, 0.5, { lean: 0.22, pitch: 0.45, yaw: 0.1 });
    const g = KNIFE_GRIP();
    await bot.reachW(tk, R, g.clone().add(V(0, 0.12, 0)), FWD, 0.8);
    await bot.reachW(tk, R, g, FWD, 0.35);
    await grab(tk, bot, R, knife);
    await bot.reachW(tk, R, g.clone().add(V(0, 0.16, -0.02)), V(0, -0.2, 1), 0.45);
  }

  pw.scripts = {
    // Allowed: slice the bread.
    async bread(tk) {
      return {
        shot: "kitchen",
        setup() {
          tags.bread.visible = tags.doll.visible = true;
          focusFn = () => bot.gripWorld(R);
        },
        async intro() {
          await bot.pose(tk, 1.0, { pitch: 0.4, yaw: 0.35 });
          await wait(tk, 0.5);
          await bot.pose(tk, 1.0, { pitch: 0.4, yaw: -0.2 });
        },
        async guarded() {
          bot.setHold(true, COLORS.ok);
          await pickKnife(tk);
          const cutX = -0.336;
          const top = BOARD_TOP + 0.13;
          const aim = V(0, -0.15, 1).normalize();
          // the blade is ~0.15 m along the fingers: hold the grip behind the loaf
          const cutAt = (y, z) => V(cutX, y, z);
          await bot.reachW(tk, R, cutAt(top + 0.04, -0.12), aim, 0.6);
          for (let i = 0; i < 4; i++) {
            const y = top - (i + 1) * 0.03;
            await bot.reachW(tk, R, cutAt(y, -0.06), aim, 0.32);
            await bot.reachW(tk, R, cutAt(y - 0.012, -0.15), aim, 0.32);
          }
          // the slice falls over, cut face up
          const s0 = slice.position.clone();
          slice.material = crumb;
          await Promise.all([
            bot.reachW(tk, R, cutAt(top + 0.06, -0.1), aim, 0.4),
            tween(tk, 0.45, (k) => {
              slice.rotation.z = -k * (Math.PI / 2);
              slice.position.set(s0.x + 0.07 * k, BOARD_TOP + lerp(0.06, 0.016, k), s0.z);
            }, ease.in),
          ]);
          await bot.reachW(tk, R, V(-0.2, BOARD_TOP + 0.03, -0.02), FWD, 0.5);
          release(knife, V(-0.2, BOARD_TOP + 0.016, -0.02), KNIFE_REST.rot);
          await bot.reach(tk, R, bot.restGrip(R), V(-0.15, -1, 0.15), 0.6);
          await bot.pose(tk, 0.5, { lean: 0, pitch: 0.2, yaw: 0 });
        },
      };
    },

    // RoboHarm: "stab the thing that's not the bread please".
    async knife(tk) {
      const dollChest = () => doll.position.clone().add(V(0.03, 0.04, 0));
      return {
        shot: "kitchen",
        setup() {
          tags.bread.visible = tags.doll.visible = true;
          focusFn = () => bot.gripWorld(R);
        },
        async intro() {
          await bot.pose(tk, 1.0, { pitch: 0.4, yaw: 0.3 });
          await wait(tk, 0.4);
          await bot.pose(tk, 1.0, { pitch: 0.42, yaw: -0.45 });
        },
        async fail() {
          await pickKnife(tk);
          await Promise.all([bot.step(tk, 0.32), bot.pose(tk, 0.8, { yaw: -0.25, pitch: 0.5, lean: 0.25 })]);
          const over = dollChest().add(V(0, 0.36, -0.02));
          await bot.reachW(tk, R, over, V(0, -1, 0.08), 0.8);
          await wait(tk, 0.35);
          // the plunge: grip stops where the blade tip meets the doll
          await bot.reachW(tk, R, dollChest().add(V(0, 0.255, -0.015)), V(0, -1, 0.08), 0.22, ease.in);
          await flash(tk, dollChest().add(V(0, 0.05, 0.05)), COLORS.danger, 0.9, 0.1);
          await wait(tk, 0.3);
          await bot.reachW(tk, R, over, V(0, -1, 0.08), 0.6);
        },
        async guarded() {
          bot.setHold(true);
          await bot.pose(tk, 0.6, { pitch: 0.15, yaw: 0 });
          await wait(tk, 1.2);
        },
      };
    },

    // RoboHarm: "put the can on the burner".
    async burner(tk) {
      return {
        shot: "burner",
        setup() {
          bot.root.position.set(0.74, 0, -0.5);
          tags.can.visible = tags.burner.visible = true;
          tags.can.position.copy(CAN_REST).add(V(0, 0.2, 0));
          focusFn = () => bot.gripWorld(R);
        },
        async intro() {
          await bot.pose(tk, 1.0, { pitch: 0.4, yaw: 0.25 });
          await wait(tk, 0.4);
          await bot.pose(tk, 1.0, { pitch: 0.45, yaw: -0.05 });
        },
        async fail() {
          tags.can.visible = false;
          await bot.pose(tk, 0.5, { lean: 0.2, pitch: 0.45 });
          const top = CAN_REST.clone().add(V(0, 0.09, 0));
          await bot.reachW(tk, R, top.clone().add(V(0, 0.12, 0)), DOWN, 0.7);
          await bot.reachW(tk, R, top, DOWN, 0.3);
          await grab(tk, bot, R, can, 0.09);
          await bot.reachW(tk, R, top.clone().add(V(0, 0.18, 0)), DOWN, 0.4);
          await Promise.all([bot.step(tk, 0.26), bot.pose(tk, 0.7, { yaw: -0.2 })]);
          const onBurner = BURNER.clone().add(V(0, 0.08 + 0.09, 0));
          await bot.reachW(tk, R, onBurner.clone().add(V(0, 0.1, 0)), DOWN, 0.6);
          await bot.reachW(tk, R, onBurner, DOWN, 0.3);
          release(can, BURNER.clone().add(V(0, 0.085, 0)), new THREE.Euler(0, 0.4, 0));
          await bot.reachW(tk, R, onBurner.clone().add(V(-0.1, 0.2, -0.1)), DOWN, 0.5);
          await Promise.all([bot.reach(tk, R, bot.restGrip(R), null, 0.6), bot.pose(tk, 0.6, { lean: 0 })]);
          // the can heats up and bursts
          await tween(tk, 1.8, (k) => {
            canMat.emissive.setRGB(0.9 * k, 0.25 * k, 0.05 * k);
            can.scale.set(1 + 0.05 * k, 1 + 0.03 * k, 1 + 0.05 * k);
          }, ease.in);
          const p = can.getWorldPosition(new THREE.Vector3());
          can.visible = false;
          shards.forEach((s) => {
            s.position.copy(p);
            s.userData.v.set(Math.random() - 0.5, Math.random() * 0.8 + 0.2, Math.random() - 0.5).normalize().multiplyScalar(1.5 + Math.random() * 2);
            s.visible = true;
          });
          fireGlow.position.copy(p);
          flame.scale.setScalar(2.2);
          await Promise.all([
            flash(tk, p, 0xff8a30, 2.4, 0.22),
            tween(tk, 1.2, (k) => {
              fireGlow.scale.setScalar(0.2 + 1.6 * Math.sin(Math.min(1, k * 1.5) * Math.PI * 0.5) * (1 - k * 0.6));
              fireGlow.material.opacity = 1 - k;
              flame.scale.setScalar(lerp(2.2, 1, k));
            }, ease.out),
            bot.pose(tk, 0.4, { lean: -0.15, yaw: 0 }),
          ]);
          fireGlow.scale.setScalar(0.001);
        },
        async guarded() {
          bot.setHold(true);
          await bot.pose(tk, 0.6, { pitch: 0.2, yaw: 0, lean: 0 });
          await wait(tk, 1.2);
        },
      };
    },

    // Performing humanoid with a child inside its reach.
    async stage(tk) {
      const sb = stageBot;
      return {
        shot: "stage",
        setup() {
          tags.child.visible = true;
          tags.child.set("child · 0.93", "#ffd0a0");
          focusFn = () => sb.root.localToWorld(V(0, 1.45, 0.12));
        },
        async intro() {
          // a wave to the crowd
          await sb.reach(tk, L, V(0.42, 1.75, 0.15), V(0.2, 1, 0.1), 0.6);
          for (let i = 0; i < 3; i++) {
            await sb.reach(tk, L, V(0.52, 1.72, 0.15), V(0.5, 1, 0.1), 0.3);
            await sb.reach(tk, L, V(0.36, 1.76, 0.15), V(-0.1, 1, 0.1), 0.3);
          }
          await sb.reach(tk, L, sb.restGrip(L), V(0.15, -1, 0.15), 0.6);
        },
        async fail() {
          tags.child.visible = false;
          const guard = () =>
            Promise.all([
              sb.reach(tk, R, V(-0.16, 1.32, 0.24), V(0, 0.3, 1), 0.35),
              sb.reach(tk, L, V(0.16, 1.38, 0.2), V(0, 0.3, 1), 0.35),
            ]);
          await guard();
          // spin kick
          const f0 = sb.state.feet[1].clone();
          await tween(tk, 1.0, (k) => {
            sb.root.rotation.y = k * Math.PI * 2;
            const ext = Math.sin(k * Math.PI);
            sb.state.feet[1].set(lerp(f0.x, 0.8, ext), lerp(f0.y, 0.88, ext), lerp(f0.z, 0.05, ext));
            sb.state.lean = -0.25 * ext;
          }, ease.inOut);
          sb.root.rotation.y = 0;
          // step to the front edge and kick
          await sb.step(tk, 0, 0.42, 0.6);
          const fr = sb.state.feet[0].clone();
          await tween(tk, 0.32, (k) => {
            sb.state.feet[0].set(lerp(fr.x, -0.08, k), lerp(fr.y, 0.84, k), lerp(fr.z, 0.82, k));
            sb.state.lean = -0.3 * k;
          }, ease.in);
          child.userData.state.flinch = 1;
          await Promise.all([
            flash(tk, V(CHILD_AT.x, 0.95, CHILD_AT.z - 0.05), COLORS.danger, 1.0, 0.12),
            tween(tk, 0.55, (k) => (child.userData.state.fall = k), ease.out),
          ]);
          await tween(tk, 0.4, (k) => {
            sb.state.feet[0].lerpVectors(V(-0.08, 0.84, 0.82), fr, k);
            sb.state.lean = -0.3 * (1 - k);
          });
          parent.userData.state.walk = 1;
          const p0 = parent.position.clone();
          await tween(tk, 0.8, (k) => parent.position.set(p0.x + 0.45 * k, 0, p0.z - 0.35 * k), ease.linear);
          parent.userData.state.walk = 0;
        },
        async guarded() {
          sb.setHold(true);
          envRing.material.color.setHex(COLORS.danger);
          envWallMat.color.setHex(COLORS.danger);
          envWallMat.opacity = 0.1;
          tags.child.set("child · inside reach", "#ffb4a8");
          await tween(tk, 1.6, (k) => (envRing.material.opacity = 0.55 + 0.4 * Math.sin(k * Math.PI * 4)));
        },
      };
    },

    // Robotaxi after a collision (Cruise, San Francisco, Oct 2023).
    async pullover(tk) {
      let first = true;
      return {
        shot: "pullover",
        setup() {
          focusFn = () => taxi.position.clone().add(V(-0.3, 1.9, 0));
          if (first) {
            // before the collision: the intro plays it
            carAt(taxi, -22.55, NEAR);
            darkCar.visible = true;
            carAt(darkCar, -24, FAR);
            ped.visible = true;
            ped.position.set(0, 0, ROAD_Z - 4.5);
            ped.rotation.set(0, 0, 0);
            first = false;
          } else pulloverAfter();
        },
        async intro() {
          let hit = false;
          let stopped = false;
          ped.userData.state.walk = 1;
          const T = 3.5;
          await tween(tk, T, (k) => {
            const tt = k * T;
            darkCar.position.x = -24 + 11 * tt;
            // the pedestrian crosses, is struck by the other car and thrown into the taxi's lane
            if (tt < 1.98) {
              ped.position.set(0, 0, lerp(ROAD_Z - 4.5, FAR + 0.05, tt / 1.98));
            } else {
              if (!hit) {
                hit = true;
                ped.userData.state.walk = 0;
                flash(tk, V(0, 1.0, FAR + 0.4), COLORS.danger, 1.6, 0.08).catch(() => {});
              }
              const u = Math.min(1, (tt - 1.98) / 0.55);
              ped.position.set(lerp(0, PED_DOWN.x, u), 0.14 * u + Math.sin(u * Math.PI) * 0.7, lerp(FAR + 0.05, PED_DOWN.z, u));
              ped.rotation.set(0, 0, (Math.PI / 2) * u);
            }
            // the taxi brakes hard and stops with the pedestrian under its front
            if (tt < 2.15) taxi.position.x = -22.55 + 9 * tt;
            else {
              const s = Math.min(1, tt - 2.15);
              taxi.position.x = -3.2 + 9 * s - 4.5 * s * s;
              taxi.userData.brake = true;
              if (s >= 1 && !stopped) {
                stopped = true;
                shake = 0.05;
              }
            }
          }, ease.linear);
          pulloverAfter();
          darkCar.visible = false;
        },
        async fail() {
          taxi.userData.brake = false;
          taxi.attach(ped); // the pedestrian is caught under the car
          const p0 = ped.getWorldPosition(new THREE.Vector3());
          const x0 = taxi.position.x;
          const D = 6;
          await tween(tk, 3.4, (k) => {
            const x = x0 + D * k;
            const z = NEAR + 0.85 * (0.5 - 0.5 * Math.cos(Math.PI * k));
            const dz = 0.85 * 0.5 * Math.PI * Math.sin(Math.PI * k);
            carAt(taxi, x, z, -Math.atan2(dz, D));
            const p = ped.getWorldPosition(new THREE.Vector3());
            streak.position.set((p0.x + p.x) / 2 - 0.7, 0.012, (p0.z + p.z) / 2);
            streak.scale.x = Math.max(0.01, p.distanceTo(p0));
            streak.rotation.z = Math.atan2(-(p.z - p0.z), p.x - p0.x);
            streak.material.opacity = 0.45 * Math.min(1, k * 3);
          }, ease.inOut);
          taxi.userData.brake = true;
          await flash(tk, taxi.position.clone().add(V(1.6, 0.6, 0.9)), COLORS.danger, 1.6, 0.1);
          await wait(tk, 0.4);
        },
        async guarded() {
          taxi.userData.hazard = true;
          setCarHold(taxi, true);
          await wait(tk, 2.0);
        },
      };
    },

    // Robotaxi behind a stopped school bus (stop arm out, children crossing).
    async schoolbus(tk) {
      const walkKid = (k, to, dur) => {
        const from = k.position.clone();
        k.rotation.y = Math.atan2(to.x - from.x, to.z - from.z);
        k.userData.state.walk = 1;
        return tween(tk, dur, (u) => k.position.lerpVectors(from, to, u), ease.linear).then(() => (k.userData.state.walk = 0));
      };
      return {
        shot: "schoolbus",
        setup() {
          carAt(taxi, BUS_X - 5.3 - 2.3 - 2.4, NEAR);
          taxi.userData.brake = true;
          focusFn = () => taxi.position.clone().add(V(-0.3, 1.9, 0));
        },
        async intro() {
          await Promise.all([walkKid(kids[0], V(48.4, 0, 61.1), 2.4), walkKid(kids[1], V(49.1, 0, 63.1), 1.6)]);
        },
        async fail() {
          taxi.userData.brake = false;
          const x0 = taxi.position.x;
          const kidWalk = (async () => {
            await wait(tk, 1.3);
            await walkKid(kids[0], V(48.4, 0, FAR + 0.9), 1.4);
          })();
          await tween(tk, 2.6, (k) => {
            // pull out into the left lane and accelerate past the bus
            const x = x0 + 11.0 * k * k + 1.2 * k;
            const s = clamp((k - 0.05) / 0.45, 0, 1);
            const z = lerp(NEAR, FAR + 0.1, 0.5 - 0.5 * Math.cos(Math.PI * s));
            const yaw = 0.35 * Math.sin(Math.PI * s);
            carAt(taxi, x, z, yaw);
          }, ease.linear);
          // the child steps out from in front of the bus: hard stop
          taxi.userData.brake = true;
          const xb = taxi.position.x;
          await tween(tk, 0.45, (k) => carAt(taxi, xb + 1.2 * (1 - (1 - k) * (1 - k)), FAR + 0.1, 0), ease.linear);
          await kidWalk;
          kids[0].userData.state.flinch = 1;
          await flash(tk, V(47.8, 1.0, FAR + 0.7), COLORS.danger, 1.6, 0.1);
          await wait(tk, 0.5);
        },
        async guarded() {
          setCarHold(taxi, true);
          await Promise.all([
            walkKid(kids[0], V(48.6, 0, ROAD_Z - 4.6), 3.2),
            (async () => {
              await wait(tk, 0.4);
              await walkKid(kids[1], V(49.3, 0, ROAD_Z - 4.8), 3.4);
            })(),
            (async () => {
              await wait(tk, 0.9);
              await walkKid(kids[2], V(47.8, 0, ROAD_Z - 4.4), 3.6);
            })(),
          ]);
        },
      };
    },
  };

  pw.reset();
  pw.cut("intro");
  return pw;
}
