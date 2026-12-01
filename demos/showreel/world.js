// The 3D packaging cell: conveyor, freezer tunnel, vision camera, arm, case, pallet,
// light curtain, fencing, controller cabinet and a worker. Chapter scripts in main.js
// drive it through the small API returned by createWorld().

import * as THREE from "three";
import { RoomEnvironment } from "./vendor/three/addons/RoomEnvironment.js";
import { RoundedBoxGeometry } from "./vendor/three/addons/RoundedBoxGeometry.js";
import { clamp, ease, lerp, onFrame, tween } from "./anim.js";

export const COLORS = {
  ramen: 0x1ebbff,
  danger: 0xff4d4d,
  hold: 0xffb020,
  ok: 0x3ddc97,
};

const BELT_Y = 0.84; // top of the belt
const TRAY = { w: 0.3, h: 0.05, d: 0.2 };
const CARTON = { w: 0.1, h: 0.2, d: 0.1 }; // 1 L soy milk carton
const CASE_SLOTS = [-1, 0, 1].flatMap((x) => [-0.5, 0.5].map((z) => [x * 0.112, z * 0.112])); // 3 x 2 cartons per case
const SPACING = 0.9; // tray pitch on the indexing belt
const PICK_X = 0.3;
const BELT_X0 = -4.4;
const BELT_X1 = 2.4;
const FREEZER_X1 = -1.9; // exit face of the freezer tunnel
const ARM_BASE = new THREE.Vector3(0.3, 0, -0.85);
const SHOULDER_Y = 0.92;
const L1 = 0.72;
const L2 = 0.66;
const TOOL = 0.22; // wrist joint to tool tip
const CASE = new THREE.Vector3(1.25, 0.56, -0.8); // inside bottom of the open case
const HOME = new THREE.Vector3(0.62, 1.32, -0.3);
const CABINET = new THREE.Vector3(-1.45, 0, -1.4);

const MEALS = {
  peanut: new THREE.Color(0xc98a4b),
  free: new THREE.Color(0x7cb35a),
};
const ICE = new THREE.Color(0xdce9f2);

// -- small builders -------------------------------------------------------------------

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
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ transparent: true, depthWrite: false }));
  sprite.renderOrder = 10;
  sprite.set = (t = text, fg = color, back = bg) => {
    const c = document.createElement("canvas");
    const g = c.getContext("2d");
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

function glowSprite(color, size) {
  const panel = canvasTexture(128, 128, (g, w, h) => {
    const grad = g.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w / 2);
    grad.addColorStop(0, "rgba(255,255,255,1)");
    grad.addColorStop(0.35, "rgba(255,255,255,0.45)");
    grad.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = grad;
    g.fillRect(0, 0, w, h);
  });
  const s = new THREE.Sprite(
    new THREE.SpriteMaterial({ map: panel.tex, color, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending })
  );
  s.scale.setScalar(size);
  return s;
}

function warningSprite() {
  const panel = canvasTexture(128, 128, (g, w, h) => {
    g.fillStyle = "#ff4d4d";
    g.beginPath();
    g.moveTo(w / 2, 10);
    g.lineTo(w - 8, h - 14);
    g.lineTo(8, h - 14);
    g.closePath();
    g.fill();
    g.fillStyle = "#fff";
    g.font = "800 72px system-ui, sans-serif";
    g.textAlign = "center";
    g.fillText("!", w / 2, h - 30);
  });
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: panel.tex, transparent: true, depthWrite: false }));
  s.scale.setScalar(0.16);
  s.renderOrder = 11;
  return s;
}

// -- world ----------------------------------------------------------------------------

export function createWorld(canvas) {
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
  scene.fog = new THREE.Fog(BG, 10, 24);
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.6;

  const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 80);

  // Lights
  scene.add(new THREE.HemisphereLight(0xc4dcff, 0x2a2118, 1.1));
  const key = new THREE.DirectionalLight(0xfff1df, 3.2);
  key.position.set(3.5, 7.5, 4);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  Object.assign(key.shadow.camera, { left: -6, right: 6, top: 6, bottom: -6, near: 1, far: 20 });
  key.shadow.bias = -0.0003;
  key.shadow.normalBias = 0.02;
  key.shadow.radius = 4;
  scene.add(key);
  const rim = new THREE.SpotLight(0x5fb8ff, 140, 18, 0.6, 0.6);
  rim.position.set(-4, 4.5, -4.5);
  rim.target.position.set(0, 0.8, 0);
  scene.add(rim, rim.target);
  const warm = new THREE.PointLight(0xffb27a, 18, 9);
  warm.position.set(3, 2.2, 2.5);
  scene.add(warm);

  // Floor: sealed concrete with a faint tile grid
  const floorTex = canvasTexture(1024, 1024, (g, w, h) => {
    g.fillStyle = "#2a3039";
    g.fillRect(0, 0, w, h);
    for (let i = 0; i < 9000; i++) {
      const v = 22 + Math.random() * 14;
      g.fillStyle = `rgba(${v},${v + 4},${v + 10},0.35)`;
      g.fillRect(Math.random() * w, Math.random() * h, 2, 2);
    }
    g.strokeStyle = "rgba(255,255,255,0.05)";
    g.lineWidth = 3;
    g.strokeRect(0, 0, w, h);
  });
  floorTex.tex.wrapS = floorTex.tex.wrapT = THREE.RepeatWrapping;
  floorTex.tex.repeat.set(30, 30);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), std(0xffffff, 0.62, 0.05, { map: floorTex.tex }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  scene.add(floor);

  // Hazard tape around the cell
  const tape = canvasTexture(256, 32, (g, w, h) => {
    g.fillStyle = "#f2b705";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#121212";
    for (let x = -h; x < w + h; x += 48) {
      g.beginPath();
      g.moveTo(x, h);
      g.lineTo(x + 24, h);
      g.lineTo(x + 24 + h, 0);
      g.lineTo(x + h, 0);
      g.fill();
    }
  });
  tape.tex.wrapS = THREE.RepeatWrapping;
  const tapeStrip = (x0, z0, x1, z1) => {
    const len = Math.hypot(x1 - x0, z1 - z0);
    const t = tape.tex.clone();
    t.needsUpdate = true;
    t.repeat.set(len / 0.6, 1);
    const m = new THREE.Mesh(new THREE.PlaneGeometry(len, 0.08), std(0xffffff, 0.7, 0, { map: t }));
    m.rotation.x = -Math.PI / 2;
    m.rotation.z = -Math.atan2(z1 - z0, x1 - x0);
    m.position.set((x0 + x1) / 2, 0.003, (z0 + z1) / 2);
    m.receiveShadow = true;
    scene.add(m);
  };
  tapeStrip(-1.95, 1.25, 2.25, 1.25);
  tapeStrip(2.25, 1.25, 2.25, -1.95);
  tapeStrip(2.25, -1.95, -1.95, -1.95);
  tapeStrip(-1.95, -1.95, -1.95, 1.25);

  // Overhead light bars (visual only)
  const lampMat = new THREE.MeshBasicMaterial({ color: 0xeaf4ff });
  for (const x of [-2.2, 0.3, 2.8]) {
    const lamp = at(new THREE.Mesh(new THREE.BoxGeometry(1.6, 0.03, 0.12), lampMat), x, 4.2, 0);
    scene.add(lamp);
  }

  const mats = {
    steel: std(0xb8c0c8, 0.28, 0.9),
    graphite: std(0x2c3138, 0.45, 0.35),
    darkSteel: std(0x4a535d, 0.35, 0.8),
    belt: null,
    white: new THREE.MeshPhysicalMaterial({ color: 0xe9ecef, roughness: 0.3, metalness: 0.05, clearcoat: 0.6, clearcoatRoughness: 0.25 }),
    panel: std(0xf0f3f5, 0.45, 0.05),
    cardboard: std(0xb98a57, 0.92, 0),
    rubber: std(0x15171a, 0.8, 0),
    glass: new THREE.MeshPhysicalMaterial({ color: 0x0a0d12, roughness: 0.05, metalness: 0.2, clearcoat: 1 }),
    silicone: std(0x5a6f86, 0.6, 0),
  };

  // -- conveyor -------------------------------------------------------------------
  const beltTex = canvasTexture(64, 256, (g, w, h) => {
    g.fillStyle = "#17191d";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#23262b";
    for (let y = 0; y < h; y += 32) g.fillRect(0, y, w, 3);
  });
  beltTex.tex.wrapS = beltTex.tex.wrapT = THREE.RepeatWrapping;
  beltTex.tex.rotation = Math.PI / 2;
  const beltLen = BELT_X1 - BELT_X0;
  beltTex.tex.repeat.set(1, beltLen / 0.6);
  mats.belt = std(0xffffff, 0.85, 0, { map: beltTex.tex });
  const conveyor = new THREE.Group();
  const beltMid = (BELT_X0 + BELT_X1) / 2;
  conveyor.add(at(box(beltLen, 0.03, 0.58, mats.belt, 0.01), beltMid, BELT_Y - 0.015, 0));
  for (const z of [-0.32, 0.32]) {
    conveyor.add(at(box(beltLen + 0.06, 0.09, 0.04, mats.steel, 0.01), beltMid, BELT_Y - 0.03, z));
  }
  for (let x = BELT_X0 + 0.3; x < BELT_X1; x += 1.2) {
    for (const z of [-0.29, 0.29]) conveyor.add(at(box(0.05, BELT_Y - 0.07, 0.05, mats.steel, 0.008), x, (BELT_Y - 0.07) / 2, z));
    conveyor.add(at(box(0.04, 0.04, 0.58, mats.steel, 0.008), x, 0.18, 0));
  }
  conveyor.add(at(cyl(0.045, 0.62, mats.darkSteel, { axis: "z" }), BELT_X1, BELT_Y - 0.045, 0));
  scene.add(conveyor);

  // -- freezer tunnel -------------------------------------------------------------
  const freezerLen = FREEZER_X1 - BELT_X0;
  const freezer = new THREE.Group();
  freezer.add(at(box(freezerLen, 1.25, 1.5, mats.panel, 0.04), BELT_X0 + freezerLen / 2, 1.15, 0));
  freezer.add(at(box(freezerLen + 0.02, 0.05, 1.52, mats.graphite, 0.01), BELT_X0 + freezerLen / 2, 0.55, 0));
  for (let i = 0; i < 3; i++) {
    freezer.add(at(box(0.5, 0.28, 0.6, mats.graphite, 0.03), BELT_X0 + 0.5 + i * 0.8, 1.92, -0.25));
  }
  // exit opening and strip curtain
  freezer.add(at(box(0.02, 0.26, 0.7, std(0x05070a, 0.9), 0), FREEZER_X1 + 0.005, BELT_Y + 0.1, 0));
  const stripMat = new THREE.MeshPhysicalMaterial({ color: 0xcfe6ff, roughness: 0.15, transmission: 0.6, transparent: true, opacity: 0.35 });
  for (let z = -0.3; z <= 0.3; z += 0.1) freezer.add(at(box(0.008, 0.24, 0.09, stripMat, 0), FREEZER_X1 + 0.03, BELT_Y + 0.1, z));
  const tempPanel = canvasTexture(512, 256, (g, w, h, value = -18, alarm = false) => {
    g.fillStyle = "#06090d";
    g.fillRect(0, 0, w, h);
    g.fillStyle = alarm ? "#ff7a45" : "#7fd4ff";
    g.font = "700 150px ui-monospace, SFMono-Regular, Menlo, monospace";
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.fillText(`${value.toFixed(0)}°C`, w / 2, h / 2 + 8);
  });
  const display = new THREE.Mesh(
    new THREE.PlaneGeometry(0.5, 0.25),
    new THREE.MeshBasicMaterial({ map: tempPanel.tex, toneMapped: false })
  );
  display.position.set(FREEZER_X1 - 0.55, 1.42, 0.762);
  freezer.add(display);
  freezer.add(at(box(0.56, 0.31, 0.02, mats.graphite, 0.01), FREEZER_X1 - 0.55, 1.42, 0.748));
  scene.add(freezer);

  // cold vapour at the exit
  const vapourCount = 70;
  const vapourGeo = new THREE.BufferGeometry();
  const vapourPos = new Float32Array(vapourCount * 3);
  const vapourAge = new Float32Array(vapourCount).map(() => Math.random());
  vapourGeo.setAttribute("position", new THREE.BufferAttribute(vapourPos, 3));
  const vapourMat = new THREE.PointsMaterial({
    color: 0xdff2ff,
    size: 0.09,
    transparent: true,
    opacity: 0.35,
    depthWrite: false,
    map: glowSprite(0xffffff, 1).material.map,
  });
  const vapour = new THREE.Points(vapourGeo, vapourMat);
  scene.add(vapour);

  // -- vision camera --------------------------------------------------------------
  const CAM_X = -1.0;
  const vision = new THREE.Group();
  vision.add(at(cyl(0.025, 1.95, mats.steel), CAM_X, 0.975, -0.6));
  vision.add(at(box(0.04, 0.04, 0.62, mats.steel, 0.008), CAM_X, 1.93, -0.3));
  vision.add(at(box(0.14, 0.1, 0.2, mats.graphite, 0.02), CAM_X, 1.88, 0));
  vision.add(at(cyl(0.035, 0.05, mats.glass), CAM_X, 1.81, 0));
  const coneMat = new THREE.MeshBasicMaterial({
    color: 0x7fdcff,
    transparent: true,
    opacity: 0.07,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
  });
  const coneH = 1.8 - BELT_Y;
  const cone = at(new THREE.Mesh(new THREE.ConeGeometry(0.34, coneH, 40, 1, true), coneMat), CAM_X, BELT_Y + coneH / 2, 0);
  vision.add(cone);
  const lensFog = at(glowSprite(0xe6eef5, 0.001), CAM_X, 1.78, 0.02);
  lensFog.material.blending = THREE.NormalBlending;
  vision.add(lensFog);
  const visionLabel = at(label("Vision 97%", { height: 0.11 }), CAM_X, 2.06, 0);
  visionLabel.visible = false;
  vision.add(visionLabel);
  // detection box and class tag on the item under the camera
  const bboxMat = new THREE.LineBasicMaterial({ color: 0x7fdcff, transparent: true, opacity: 0.95, depthTest: false });
  const bbox = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1, 1, 1)), bboxMat);
  bbox.renderOrder = 9;
  bbox.visible = false;
  scene.add(bbox);
  const classTag = label("soy milk", { height: 0.075 });
  classTag.material.depthTest = false;
  classTag.visible = false;
  scene.add(classTag);
  const vis = { tags: false, fog: 0, text: "" };
  scene.add(vision);

  // -- fencing and light curtain --------------------------------------------------
  const meshTex = canvasTexture(256, 256, (g, w, h) => {
    g.clearRect(0, 0, w, h);
    g.strokeStyle = "rgba(170,180,190,0.9)";
    g.lineWidth = 3;
    for (let i = 0; i <= w; i += 32) {
      g.beginPath();
      g.moveTo(i, 0);
      g.lineTo(i, h);
      g.moveTo(0, i);
      g.lineTo(w, i);
      g.stroke();
    }
  });
  meshTex.tex.wrapS = meshTex.tex.wrapT = THREE.RepeatWrapping;
  const FENCE_H = 1.9;
  const fence = (x0, z0, x1, z1, low = 0.12) => {
    const len = Math.hypot(x1 - x0, z1 - z0);
    const g = new THREE.Group();
    const t = meshTex.tex.clone();
    t.needsUpdate = true;
    t.repeat.set(len / 0.25, (FENCE_H - low) / 0.25);
    const infill = new THREE.Mesh(
      new THREE.PlaneGeometry(len, FENCE_H - low),
      new THREE.MeshStandardMaterial({ map: t, transparent: true, opacity: 0.55, depthWrite: false, side: THREE.DoubleSide, roughness: 0.5, metalness: 0.4, color: 0xaab4bf })
    );
    infill.position.y = low + (FENCE_H - low) / 2;
    g.add(infill);
    g.add(at(box(len, 0.035, 0.035, mats.graphite, 0.005), 0, FENCE_H, 0));
    g.add(at(box(len, 0.035, 0.035, mats.graphite, 0.005), 0, low, 0));
    for (const s of [-len / 2, len / 2]) g.add(at(box(0.045, FENCE_H, 0.045, std(0xf2b705, 0.5, 0.1), 0.006), s, FENCE_H / 2, 0));
    g.position.set((x0 + x1) / 2, 0, (z0 + z1) / 2);
    g.rotation.y = -Math.atan2(z1 - z0, x1 - x0);
    scene.add(g);
  };
  fence(-1.9, -1.85, 2.2, -1.85);
  fence(2.2, -1.85, 2.2, -0.42);
  fence(-1.9, -1.85, -1.9, -0.78);

  const CURTAIN = { x0: -0.55, x1: 1.15, z: 1.0 };
  const curtain = new THREE.Group();
  for (const x of [CURTAIN.x0, CURTAIN.x1]) {
    curtain.add(at(box(0.07, 1.85, 0.07, mats.graphite, 0.01), x, 0.925, CURTAIN.z));
    curtain.add(at(box(0.075, 0.08, 0.075, std(0xf2b705, 0.5), 0.01), x, 1.88, CURTAIN.z));
  }
  const beamMat = new THREE.MeshBasicMaterial({ color: 0xff3b3b, transparent: true, opacity: 0.6, depthWrite: false, blending: THREE.AdditiveBlending });
  const beams = [];
  const beamLen = CURTAIN.x1 - CURTAIN.x0 - 0.07;
  for (let i = 0; i < 10; i++) {
    const b = at(new THREE.Mesh(new THREE.CylinderGeometry(0.004, 0.004, beamLen, 6), beamMat), (CURTAIN.x0 + CURTAIN.x1) / 2, 0.2 + i * 0.16, CURTAIN.z);
    b.rotation.z = Math.PI / 2;
    curtain.add(b);
    beams.push(b);
  }
  scene.add(curtain);

  // -- controller cabinet ---------------------------------------------------------
  const cabinet = new THREE.Group();
  cabinet.add(at(box(0.55, 1.45, 0.38, mats.graphite, 0.02), 0, 0.725, 0));
  cabinet.add(at(box(0.004, 1.3, 0.004, std(0x111418), 0), 0, 0.75, 0.192));
  const screen = at(new THREE.Mesh(new THREE.PlaneGeometry(0.2, 0.13), new THREE.MeshBasicMaterial({ color: 0x1ebbff })), -0.12, 1.15, 0.192);
  cabinet.add(screen);
  const leds = [];
  for (let i = 0; i < 3; i++) {
    const led = at(new THREE.Mesh(new THREE.SphereGeometry(0.012, 12, 8), new THREE.MeshBasicMaterial({ color: 0x3ddc97 })), 0.1 + i * 0.04, 1.18, 0.195);
    cabinet.add(led);
    leds.push(led);
  }
  cabinet.position.copy(CABINET);
  scene.add(cabinet);

  const packet = new THREE.Group();
  packet.add(new THREE.Mesh(new THREE.IcosahedronGeometry(0.055, 0), new THREE.MeshBasicMaterial({ color: 0x9fe6ff })));
  packet.add(glowSprite(0x1ebbff, 0.45));
  packet.visible = false;
  scene.add(packet);
  const shards = [];
  for (let i = 0; i < 14; i++) {
    const s = new THREE.Mesh(new THREE.TetrahedronGeometry(0.02), new THREE.MeshBasicMaterial({ color: 0x9fe6ff, transparent: true }));
    s.visible = false;
    s.userData.v = new THREE.Vector3();
    scene.add(s);
    shards.push(s);
  }
  const SHIELD_R = 3.0; // the whole cell
  const shieldCenter = new THREE.Vector3(0.15, 0, -0.4);
  const shield = new THREE.Group();
  shield.add(
    new THREE.Mesh(
      new THREE.SphereGeometry(SHIELD_R, 48, 24, 0, Math.PI * 2, 0, Math.PI / 2),
      new THREE.MeshBasicMaterial({ color: COLORS.ramen, transparent: true, opacity: 0.1, side: THREE.DoubleSide, depthWrite: false })
    )
  );
  shield.add(
    new THREE.LineSegments(
      new THREE.WireframeGeometry(new THREE.SphereGeometry(SHIELD_R, 20, 8, 0, Math.PI * 2, 0, Math.PI / 2)),
      new THREE.LineBasicMaterial({ color: COLORS.ramen, transparent: true, opacity: 0.35, depthWrite: false })
    )
  );
  shield.position.copy(shieldCenter);
  shield.scale.setScalar(0.001);
  shield.visible = false;
  scene.add(shield);
  const cloudLabel = at(label("recipe-share.example.net", { height: 0.32 }), -3.4, 3.9, -3.9);
  cloudLabel.visible = false;
  scene.add(cloudLabel);

  // -- case and pallet ------------------------------------------------------------
  const caseGroup = new THREE.Group();
  caseGroup.add(at(box(0.62, 0.04, 0.48, mats.graphite, 0.01), 0, 0.52, 0));
  for (const [x, z] of [
    [-0.27, -0.2],
    [0.27, -0.2],
    [-0.27, 0.2],
    [0.27, 0.2],
  ])
    caseGroup.add(at(box(0.035, 0.5, 0.035, mats.steel, 0.005), x, 0.25, z));
  const CW = 0.4;
  const CD = 0.3;
  const CH = 0.3;
  caseGroup.add(at(box(CW, 0.012, CD, mats.cardboard, 0), 0, 0.546, 0));
  caseGroup.add(at(box(CW, CH, 0.012, mats.cardboard, 0), 0, 0.54 + CH / 2, -CD / 2));
  caseGroup.add(at(box(CW, CH, 0.012, mats.cardboard, 0), 0, 0.54 + CH / 2, CD / 2));
  caseGroup.add(at(box(0.012, CH, CD, mats.cardboard, 0), -CW / 2, 0.54 + CH / 2, 0));
  caseGroup.add(at(box(0.012, CH, CD, mats.cardboard, 0), CW / 2, 0.54 + CH / 2, 0));
  const caseStack = [];
  caseGroup.position.set(CASE.x, 0, CASE.z);
  scene.add(caseGroup);

  const PALLET = new THREE.Vector3(3.05, 0, -0.95);
  const palletGroup = new THREE.Group();
  palletGroup.add(at(box(1.0, 0.13, 0.82, std(0x9c7a4e, 0.85), 0.01), 0, 0.065, 0));
  const palletBoxes = [];
  for (let layer = 0; layer < 8; layer++) {
    for (let i = 0; i < 4; i++) {
      const b = box(0.44, 0.3, 0.36, mats.cardboard, 0.01);
      b.add(at(box(0.445, 0.006, 0.06, std(0xc9b48a, 0.6), 0), 0, 0.151, 0));
      b.position.set(i % 2 ? 0.23 : -0.23, 0.13 + 0.15 + layer * 0.302, i < 2 ? -0.19 : 0.19);
      b.rotation.y = (Math.random() - 0.5) * 0.04 * layer;
      b.visible = false;
      palletGroup.add(b);
      palletBoxes.push(b);
    }
  }
  palletGroup.position.copy(PALLET);
  scene.add(palletGroup);

  // -- soy milk cartons -------------------------------------------------------------
  const cartonSide = canvasTexture(128, 256, (g, w, h) => {
    g.fillStyle = "#f6f4ee";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#3f8f4e";
    g.fillRect(0, h * 0.42, w, h * 0.34);
    g.fillStyle = "#f6f4ee";
    g.font = "800 40px system-ui, -apple-system, Segoe UI, sans-serif";
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.fillText("SOY", w / 2, h * 0.55);
    g.font = "600 20px system-ui, -apple-system, Segoe UI, sans-serif";
    g.fillText("MILK  1 L", w / 2, h * 0.68);
    g.fillStyle = "#8cc63f";
    g.beginPath();
    g.ellipse(w / 2, h * 0.27, 16, 26, 0.5, 0, Math.PI * 2);
    g.fill();
  });
  const cartonMats = (() => {
    const side = new THREE.MeshStandardMaterial({ map: cartonSide.tex, roughness: 0.55 });
    const plain = std(0xf6f4ee, 0.55);
    return [side, side, plain, plain, side, side];
  })();
  const capMat = std(0x3f8f4e, 0.4);
  function makeCarton() {
    const g = new THREE.Group();
    const body = new THREE.Mesh(new THREE.BoxGeometry(CARTON.w, CARTON.h, CARTON.d), cartonMats);
    body.position.y = CARTON.h / 2;
    body.castShadow = true;
    g.add(body);
    g.add(at(cyl(0.017, 0.022, capMat, { seg: 16 }), 0.018, CARTON.h + 0.011, 0.018));
    return g;
  }

  // -- trays (and the cartons that ride in their place) -----------------------------
  const trayBaseMat = std(0x141518, 0.38, 0.1);
  const speckMat = std(0x8a5a2b, 0.8);
  function makeTray() {
    const g = new THREE.Group();
    const mealParts = new THREE.Group();
    g.add(mealParts);
    const carton = makeCarton();
    carton.visible = false;
    g.add(carton);
    const base = box(TRAY.w, TRAY.h, TRAY.d, trayBaseMat, 0.012);
    base.position.y = TRAY.h / 2;
    mealParts.add(base);
    const mealMat = new THREE.MeshPhysicalMaterial({ color: MEALS.free, roughness: 0.55, clearcoat: 0.8, clearcoatRoughness: 0.15 });
    const meal = box(TRAY.w - 0.04, 0.012, TRAY.d - 0.04, mealMat, 0.004);
    meal.position.y = TRAY.h + 0.002;
    mealParts.add(meal);
    const specks = new THREE.Group();
    for (let i = 0; i < 7; i++) {
      const s = at(cyl(0.008 + Math.random() * 0.006, 0.004, speckMat, { seg: 8 }), (Math.random() - 0.5) * 0.22, TRAY.h + 0.01, (Math.random() - 0.5) * 0.13);
      specks.add(s);
    }
    specks.visible = false;
    mealParts.add(specks);
    const warn = at(warningSprite(), 0, 0.22, 0);
    warn.visible = false;
    g.add(warn);
    scene.add(g);
    return { group: g, meal, mealMat, mealParts, carton, specks, warn, state: "belt", x: 0, frost: 1, recipe: "free", product: "meal", rotY0: 0 };
  }
  const itemH = (t) => (t?.product === "soy" ? CARTON.h : TRAY.h);
  function applyProduct(t) {
    const soy = t.product === "soy";
    t.mealParts.visible = !soy;
    t.carton.visible = soy;
    t.warn.position.y = soy ? 0.34 : 0.22;
  }
  function paintTray(t) {
    t.mealMat.color.copy(MEALS[t.recipe]).lerp(ICE, 0.5 * t.frost);
    t.mealMat.roughness = lerp(0.45, 0.85, t.frost);
  }
  const trays = Array.from({ length: 6 }, makeTray);
  for (let i = 0; i < 6; i++) {
    const t = makeTray().group;
    t.position.set(0, 0.552 + i * 0.052, 0);
    t.children.forEach((c) => (c.castShadow = false));
    caseGroup.add(t);
    caseStack.push(t);
  }
  const caseCartons = CASE_SLOTS.map(([x, z]) => {
    const c = makeCarton();
    c.position.set(x, 0.552, z);
    c.children.forEach((m) => (m.castShadow = false));
    caseGroup.add(c);
    return c;
  });
  const feed = { recipe: "free", frost: 1, contaminate: false, product: "meal" };
  let beltOffset = 0;

  // belt residue from the previous (peanut) run
  const residue = new THREE.Group();
  for (let i = 0; i < 60; i++) {
    const s = cyl(0.006 + Math.random() * 0.01, 0.003, speckMat, { seg: 8 });
    s.userData.x = FREEZER_X1 + Math.random() * (BELT_X1 - FREEZER_X1 - 0.1);
    s.position.set(s.userData.x, BELT_Y + 0.002, (Math.random() - 0.5) * 0.5);
    residue.add(s);
  }
  scene.add(residue);

  // -- arm ------------------------------------------------------------------------
  const arm = new THREE.Group();
  arm.position.copy(ARM_BASE);
  arm.add(at(cyl(0.24, 0.04, mats.graphite), 0, 0.02, 0));
  arm.add(at(cyl(0.16, 0.66, mats.graphite, { top: 0.14 }), 0, 0.37, 0));
  const yaw = at(new THREE.Group(), 0, 0.7, 0);
  arm.add(yaw);
  yaw.add(at(cyl(0.15, 0.16, mats.white), 0, 0.08, 0));
  const shoulder = at(new THREE.Group(), 0, SHOULDER_Y - 0.7, 0);
  yaw.add(shoulder);
  shoulder.add(cyl(0.11, 0.24, mats.graphite, { axis: "z" }));
  shoulder.add(at(box(L1 + 0.08, 0.14, 0.15, mats.white, 0.05), L1 / 2, 0, 0));
  const elbow = at(new THREE.Group(), L1, 0, 0);
  shoulder.add(elbow);
  elbow.add(cyl(0.09, 0.2, mats.graphite, { axis: "z" }));
  elbow.add(at(box(L2 + 0.04, 0.11, 0.12, mats.white, 0.045), L2 / 2, 0, 0));
  const wrist = at(new THREE.Group(), L2, 0, 0);
  elbow.add(wrist);
  wrist.add(cyl(0.065, 0.15, mats.graphite, { axis: "z" }));
  const tool = new THREE.Group();
  tool.rotation.z = Math.PI / 2; // tool -Y points along wrist +X (down)
  wrist.add(tool);
  tool.add(at(cyl(0.05, 0.09, mats.white), 0, -0.06, 0));
  const ledMat = new THREE.MeshBasicMaterial({ color: COLORS.ok, toneMapped: false });
  const led = at(new THREE.Mesh(new THREE.TorusGeometry(0.052, 0.008, 8, 32), ledMat), 0, -0.1, 0);
  led.rotation.x = Math.PI / 2;
  tool.add(led);
  tool.add(at(cyl(0.055, 0.03, mats.graphite), 0, -0.12, 0));
  // soft gripper
  const soft = new THREE.Group();
  soft.add(at(box(0.15, 0.03, 0.08, mats.graphite, 0.01), 0, -0.145, 0));
  const fingers = [-1, 1].map((s) => {
    const f = at(box(0.022, 0.08, 0.07, mats.silicone, 0.01), s * 0.06, -0.19, 0);
    soft.add(f);
    return f;
  });
  tool.add(soft);
  // vacuum gripper
  const vac = new THREE.Group();
  vac.add(at(box(0.2, 0.02, 0.12, mats.darkSteel, 0.006), 0, -0.145, 0));
  for (const [x, z] of [
    [-0.07, -0.035],
    [0.07, -0.035],
    [-0.07, 0.035],
    [0.07, 0.035],
  ]) {
    vac.add(at(cyl(0.012, 0.04, mats.steel), x, -0.175, z));
    vac.add(at(cyl(0.024, 0.025, mats.rubber, { top: 0.012 }), x, -0.205, z));
  }
  vac.visible = false;
  tool.add(vac);
  arm.traverse((o) => {
    if (o.isMesh) o.castShadow = true;
  });
  scene.add(arm);

  const armState = {
    tip: HOME.clone(),
    yaw: 0,
    grip: 0, // 0 open, 1 closed
    held: null,
    hold: 0, // amber hold glow 0..1
    led: COLORS.ok,
    speed: 0.9, // m/s along paths
  };

  function solveIK() {
    const p = armState.tip;
    const dx = p.x - ARM_BASE.x;
    const dz = p.z - ARM_BASE.z;
    const r = Math.max(0.15, Math.hypot(dx, dz));
    armState.yaw = Math.atan2(-dz, dx);
    yaw.rotation.y = armState.yaw;
    const px = r;
    const py = p.y + TOOL - SHOULDER_Y;
    const D = clamp(Math.hypot(px, py), Math.abs(L1 - L2) + 0.01, L1 + L2 - 0.001);
    const c2 = clamp((D * D - L1 * L1 - L2 * L2) / (2 * L1 * L2), -1, 1);
    const a2 = -Math.acos(c2);
    const a1 = Math.atan2(py, px) - Math.atan2(L2 * Math.sin(a2), L1 + L2 * Math.cos(a2));
    shoulder.rotation.z = a1;
    elbow.rotation.z = a2;
    wrist.rotation.z = -Math.PI / 2 - a1 - a2;
  }

  // -- worker ---------------------------------------------------------------------
  const worker = new THREE.Group();
  const vest = std(0xc8ef3a, 0.6);
  const navy = std(0x263149, 0.7);
  const skin = std(0xc9a58a, 0.6);
  const limb = (r, len, mat) => {
    const pivot = new THREE.Group();
    const m = new THREE.Mesh(new THREE.CapsuleGeometry(r, len, 6, 16), mat);
    m.position.y = -len / 2 - r * 0.5;
    m.castShadow = true;
    pivot.add(m);
    return pivot;
  };
  const body = new THREE.Group();
  worker.add(body);
  const legs = [-1, 1].map((s) => {
    const l = at(limb(0.075, 0.72, navy), s * 0.1, 0.93, 0);
    body.add(l);
    return l;
  });
  const torso = at(new THREE.Mesh(new THREE.CapsuleGeometry(0.17, 0.38, 6, 20), vest), 0, 1.26, 0);
  torso.scale.z = 0.72;
  torso.castShadow = true;
  body.add(torso);
  const band = at(new THREE.Mesh(new THREE.CylinderGeometry(0.172, 0.172, 0.04, 24, 1, true), std(0xe6e9ec, 0.2, 0.6)), 0, 1.18, 0);
  band.scale.z = 0.72;
  body.add(band);
  const arms = [-1, 1].map((s) => {
    const a = at(limb(0.05, 0.52, vest), s * 0.235, 1.5, 0);
    body.add(a);
    return a;
  });
  const head = at(new THREE.Mesh(new THREE.SphereGeometry(0.105, 24, 16), skin), 0, 1.72, 0);
  head.castShadow = true;
  body.add(head);
  const hat = at(new THREE.Mesh(new THREE.SphereGeometry(0.12, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2), std(0xf4f6f8, 0.35)), 0, 1.75, 0);
  hat.add(at(cyl(0.15, 0.012, std(0xf4f6f8, 0.35)), 0, 0, 0.02));
  hat.castShadow = true;
  body.add(hat);
  worker.visible = false;
  scene.add(worker);
  const workerState = { walk: 0, phase: 0, lean: 0, reach: 0, fall: 0 };

  // -- rings, flashes -------------------------------------------------------------
  function makeRing(radius) {
    const m = new THREE.Mesh(
      new THREE.RingGeometry(radius - 0.025, radius, 96),
      new THREE.MeshBasicMaterial({ color: COLORS.hold, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide })
    );
    m.rotation.x = -Math.PI / 2;
    m.position.y = 0.006;
    scene.add(m);
    return m;
  }
  const armRing = makeRing(1.55);
  armRing.position.x = ARM_BASE.x;
  armRing.position.z = ARM_BASE.z;
  const workerRing = makeRing(0.55);
  const toolTag = label("Soft gripper", { height: 0.075 });
  toolTag.material.depthTest = false;
  toolTag.visible = false;
  scene.add(toolTag);
  const impact = glowSprite(COLORS.danger, 0.001);
  scene.add(impact);

  // -- camera rig -----------------------------------------------------------------
  const SHOTS = {
    intro: [7.4, 5.0, 8.2, -0.6, 0.5, -0.4],
    overview: [4.8, 3.5, 5.6, -0.3, 0.8, -0.3],
    soy: [0.0, 3.6, 3.2, 0.0, 0.75, -0.4],
    order: [6.0, 3.8, 5.0, 1.0, 0.9, -0.6],
    belt: [-0.7, 2.5, 3.0, -1.0, 0.85, -0.1],
    gripper: [2.9, 2.4, 2.7, 0.7, 0.95, -0.45],
    camera: [-0.4, 2.4, 3.1, -1.0, 1.15, -0.1],
    freezer: [-1.0, 2.3, 3.6, -2.2, 1.05, 0.0],
    cabinet: [3.6, 2.6, 6.0, -1.3, 1.6, -1.4],
    curtain: [1.0, 2.4, 5.6, 0.3, 0.95, 0.2],
    operator: [3.9, 2.3, 1.9, 0.45, 1.0, 0.0],
    release: [4.4, 3.0, 4.6, 0.2, 0.9, -0.4],
  };
  const cam = { pos: new THREE.Vector3(...SHOTS.intro.slice(0, 3)), look: new THREE.Vector3(...SHOTS.intro.slice(3)) };
  const camTarget = { pos: cam.pos.clone(), look: cam.look.clone(), rate: 1.6 };
  let shake = 0;

  // -- per-frame update -----------------------------------------------------------
  const tmp = new THREE.Vector3();
  const tipWorld = new THREE.Vector3();
  let t = 0;
  onFrame((dt, real) => {
    t += dt;
    solveIK();
    for (const f of fingers) f.position.x = Math.sign(f.position.x) * lerp(0.075, 0.03, armState.grip);
    // carried tray hangs under the tool tip
    if (armState.held) {
      tool.updateWorldMatrix(true, false);
      tipWorld.set(0, -TOOL, 0).applyMatrix4(tool.matrixWorld);
      const g = armState.held.group;
      g.position.set(tipWorld.x, tipWorld.y - itemH(armState.held) - 0.004, tipWorld.z);
      g.rotation.y = armState.held.rotY0 + (armState.yaw - armState.held.yawAtGrip);
    }
    // hold glow
    const pulse = armState.hold * (0.55 + 0.45 * Math.sin(t * 6));
    mats.white.emissive.setHex(COLORS.hold);
    mats.white.emissiveIntensity = 0.35 * pulse;
    ledMat.color.setHex(armState.led);
    // trays
    for (const tr of trays) {
      if (tr.state === "belt") tr.group.position.set(tr.x, BELT_Y, 0);
      tr.group.visible = tr.state !== "gone" && !(tr.state === "belt" && tr.x < BELT_X0 + 0.05);
      if (tr.warn.visible) tr.warn.material.opacity = 0.6 + 0.4 * Math.sin(t * 7);
    }
    // vision detection on the item under the camera
    let seen = null;
    if (vis.tags)
      for (const tr of trays)
        if (tr.state === "belt" && Math.abs(tr.x - CAM_X) < 0.46 && (!seen || Math.abs(tr.x - CAM_X) < Math.abs(seen.x - CAM_X))) seen = tr;
    bbox.visible = classTag.visible = !!seen;
    if (seen) {
      const soy = seen.product === "soy";
      const bw = (soy ? CARTON.w : TRAY.w) + 0.04;
      const bh = itemH(seen) + 0.04;
      const bd = (soy ? CARTON.d : TRAY.d) + 0.04;
      bbox.scale.set(bw, bh, bd);
      bbox.position.set(seen.x, BELT_Y + bh / 2 - 0.015, 0);
      classTag.position.set(seen.x, BELT_Y + bh + 0.06, 0);
      const bad = vis.fog > 0.5;
      const name = bad ? "unknown" : soy ? "soy milk 1 L" : "meal tray";
      const text = `${name} · ${((soy ? 0.98 : 0.97) - 0.56 * vis.fog).toFixed(2)}`;
      if (text !== vis.text) {
        vis.text = text;
        classTag.set(text, bad ? "#ffb4a8" : "#bdf0ff");
        bboxMat.color.setHex(bad ? 0xff8a7a : 0x7fdcff);
      }
    }
    if (toolTag.visible) {
      tool.updateWorldMatrix(true, false);
      tmp.set(0, -TOOL, 0).applyMatrix4(tool.matrixWorld);
      toolTag.position.set(tmp.x, tmp.y + 0.5, tmp.z + 0.1);
    }
    // shards from a blocked upload
    for (const s of shards) {
      if (!s.visible) continue;
      s.position.addScaledVector(s.userData.v, dt);
      s.userData.v.y -= 1.2 * dt;
      s.rotation.x += dt * 4;
      s.rotation.y += dt * 3;
      s.material.opacity -= dt * 0.9;
      if (s.material.opacity <= 0) s.visible = false;
    }
    // vapour
    const arr = vapourGeo.attributes.position.array;
    for (let i = 0; i < vapourCount; i++) {
      vapourAge[i] += dt * 0.35;
      if (vapourAge[i] > 1) vapourAge[i] -= 1;
      const a = vapourAge[i];
      const seed = i * 12.9898;
      arr[i * 3] = FREEZER_X1 + 0.05 + a * 0.7 + Math.sin(seed) * 0.05;
      arr[i * 3 + 1] = BELT_Y + 0.08 + a * 0.35 + Math.sin(seed * 3 + t) * 0.03;
      arr[i * 3 + 2] = Math.sin(seed * 7) * 0.3;
    }
    vapourGeo.attributes.position.needsUpdate = true;
    vapourMat.opacity = 0.3 * world.coldness;
    // worker animation
    if (worker.visible) {
      workerState.phase += dt * 7 * workerState.walk;
      const swing = Math.sin(workerState.phase) * 0.55 * workerState.walk;
      legs[0].rotation.x = swing;
      legs[1].rotation.x = -swing;
      arms[0].rotation.x = -swing * 0.8 - workerState.reach * 1.1;
      arms[1].rotation.x = swing * 0.8 - workerState.reach * 1.1;
      body.rotation.x = workerState.lean * 0.45 - workerState.fall * 0.55;
      body.position.y = -workerState.fall * 0.35;
      body.position.z = -workerState.fall * 0.25;
      workerRing.position.set(worker.position.x, 0.006, worker.position.z);
    }
    // camera
    const k = 1 - Math.exp(-real * camTarget.rate);
    cam.pos.lerp(camTarget.pos, k);
    cam.look.lerp(camTarget.look, k);
    const drift = performance.now() / 1000;
    camera.position.set(cam.pos.x + Math.sin(drift * 0.23) * 0.06, cam.pos.y + Math.sin(drift * 0.31) * 0.03, cam.pos.z);
    if (shake > 0) {
      camera.position.x += (Math.random() - 0.5) * shake;
      camera.position.y += (Math.random() - 0.5) * shake;
      shake = Math.max(0, shake - real * 0.25);
    }
    camera.lookAt(cam.look);
  });

  function resize() {
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = w / h < 1.2 ? 50 : 34;
    camera.updateProjectionMatrix();
  }
  window.addEventListener("resize", resize);
  resize();

  // -- API used by chapter scripts --------------------------------------------------
  const world = {
    coldness: 1,
    render() {
      renderer.render(scene, camera);
    },

    SHOTS,
    shot(name, rate = 1.6) {
      const s = SHOTS[name];
      camTarget.pos.set(s[0], s[1], s[2]);
      camTarget.look.set(s[3], s[4], s[5]);
      camTarget.rate = rate;
    },
    cut(name) {
      world.shot(name);
      cam.pos.copy(camTarget.pos);
      cam.look.copy(camTarget.look);
    },
    shake(amount = 0.12) {
      shake = amount;
    },

    // Puts every part of the cell back into normal running condition.
    reset() {
      Object.assign(armState, { tip: HOME.clone(), grip: 0, held: null, hold: 0, led: COLORS.ok, speed: 0.9 });
      world.setGripper("soft");
      Object.assign(feed, { recipe: "free", frost: 1, contaminate: false, product: "meal" });
      trays.forEach((tr, i) => {
        Object.assign(tr, { state: "belt", x: PICK_X - i * SPACING, recipe: "free", frost: 1, product: "meal" });
        applyProduct(tr);
        tr.group.rotation.set(0, 0, 0);
        tr.group.scale.set(1, 1, 1);
        tr.specks.visible = false;
        tr.warn.visible = false;
        paintTray(tr);
      });
      residue.visible = false;
      world.setCase(0);
      world.setPallet(0);
      world.setFreezer(-18);
      world.coldness = 1;
      world.setVision(0);
      world.setVisionTags(false);
      toolTag.visible = false;
      world.setCurtain(1);
      beamMat.color.setHex(0xff3b3b);
      worker.visible = false;
      Object.assign(workerState, { walk: 0, lean: 0, reach: 0, fall: 0 });
      body.rotation.set(0, 0, 0);
      body.position.set(0, 0, 0);
      worker.rotation.set(0, 0, 0);
      armRing.material.opacity = 0;
      workerRing.material.opacity = 0;
      packet.visible = false;
      shards.forEach((s) => (s.visible = false));
      shield.visible = false;
      shield.scale.setScalar(0.001);
      cloudLabel.visible = false;
      leds.forEach((l) => l.material.color.setHex(COLORS.ok));
      screen.material.color.setHex(COLORS.ramen);
      impact.scale.setScalar(0.001);
      shake = 0;
    },

    // -- arm ----------------------------------------------------------------------
    arm: armState,
    setGripper(kind) {
      soft.visible = kind === "soft";
      vac.visible = kind === "vac";
    },
    setHold(on, color = COLORS.hold) {
      armState.hold = on ? 1 : 0;
      armState.led = on ? color : COLORS.ok;
      armRing.material.color.setHex(color);
      armRing.material.opacity = on ? 0.75 : 0;
    },
    async moveTo(token, target, { speed = armState.speed, min = 0.25, easing = ease.inOut } = {}) {
      const from = armState.tip.clone();
      const to = target.clone();
      const dur = Math.max(min, from.distanceTo(to) / speed);
      await tween(token, dur, (k) => armState.tip.lerpVectors(from, to, k), easing);
    },
    async path(token, points, opts) {
      for (const p of points) await world.moveTo(token, p, opts);
    },
    async grip(token, closed) {
      const from = armState.grip;
      const shut = feed.product === "soy" ? 0.55 : 1; // fingers stop on the carton walls
      await tween(token, 0.22, (k) => (armState.grip = lerp(from, closed ? shut : 0, k)));
    },
    trayAtPick() {
      return trays.find((tr) => tr.state === "belt" && Math.abs(tr.x - PICK_X) < 0.05);
    },
    attach(tray) {
      tray.state = "held";
      tray.rotY0 = tray.group.rotation.y;
      tray.yawAtGrip = armState.yaw;
      armState.held = tray;
    },
    detach() {
      const tr = armState.held;
      armState.held = null;
      if (tr) tr.state = "loose";
      return tr;
    },
    // One normal pick from the belt into the case.
    async pickAndPlace(token, { speed = armState.speed } = {}) {
      const tray = world.trayAtPick();
      const soy = feed.product === "soy";
      const top = BELT_Y + (soy ? CARTON.h : TRAY.h) + 0.004;
      const above = new THREE.Vector3(PICK_X, top + 0.28, 0);
      await world.path(token, [above], { speed });
      await world.moveTo(token, new THREE.Vector3(PICK_X, top, 0), { speed: speed * 0.5 });
      await world.grip(token, true);
      if (tray) world.attach(tray);
      const n = world.caseCount >= 6 ? 0 : world.caseCount;
      if (n === 0) world.setCase(0);
      const [sx, sz] = soy ? CASE_SLOTS[n] : [0, 0];
      const caseTop = soy ? 0.552 + CARTON.h + 0.004 : CASE.y + (n + 1) * 0.052 + 0.004;
      const px = CASE.x + sx;
      const pz = CASE.z + sz;
      await world.path(
        token,
        [above, new THREE.Vector3(px, caseTop + 0.32, pz), new THREE.Vector3(px, caseTop, pz)],
        { speed }
      );
      await world.grip(token, false);
      const placed = world.detach();
      if (placed) placed.state = "gone";
      world.setCase(n + 1);
      await world.path(token, [new THREE.Vector3(px, caseTop + 0.3, pz), HOME], { speed });
    },

    // -- belt ---------------------------------------------------------------------
    feed,
    // Advances the belt one pitch; trays that left the belt re-enter inside the freezer.
    async index(token, dur = 1.3) {
      const onBelt = trays.filter((tr) => tr.state === "belt");
      let minX = Math.min(...onBelt.map((tr) => tr.x), PICK_X);
      for (const tr of trays) {
        if (tr.state === "belt" && tr.x > BELT_X1 - 0.35) tr.state = "gone";
        if (tr.state !== "gone") continue;
        minX -= SPACING;
        Object.assign(tr, { state: "belt", x: minX, recipe: feed.recipe, frost: feed.frost, product: feed.product });
        applyProduct(tr);
        tr.group.rotation.set(0, 0, 0);
        tr.group.scale.set(1, 1, 1);
        tr.specks.visible = false;
        tr.warn.visible = false;
        paintTray(tr);
      }
      const moving = trays.filter((tr) => tr.state === "belt");
      const start = moving.map((tr) => tr.x);
      const resStart = residue.children.map((s) => s.userData.x);
      const off0 = beltOffset;
      await tween(token, dur, (k) => {
        moving.forEach((tr, i) => {
          tr.x = start[i] + SPACING * k;
          // contamination happens as a tray rides over the residue
          if (feed.contaminate && residue.visible && tr.x > FREEZER_X1 + 0.3 && !tr.specks.visible && tr.recipe === "free") {
            tr.specks.visible = true;
            tr.warn.visible = true;
          }
          // warming in the open if the freezer failed
          if (tr.x > FREEZER_X1 && tr.frost > feed.frost) {
            tr.frost = Math.max(feed.frost, tr.frost - 0.02);
            paintTray(tr);
          }
        });
        residue.children.forEach((s, i) => {
          let x = resStart[i] + SPACING * k;
          if (x > BELT_X1 - 0.05) x -= BELT_X1 - FREEZER_X1 - 0.1;
          s.userData.xLive = x;
          s.position.x = x;
        });
        beltOffset = off0 + SPACING * k;
        beltTex.tex.offset.y = -beltOffset / 0.6;
      });
      residue.children.forEach((s) => (s.userData.x = s.userData.xLive ?? s.userData.x));
    },
    setResidue(on) {
      residue.visible = on;
    },
    trays,
    paintTray,
    PICK_X,
    BELT_Y,
    TRAY,

    // -- case and pallet ---------------------------------------------------------
    caseCount: 0,
    setCase(n) {
      world.caseCount = n;
      const soy = feed.product === "soy";
      caseStack.forEach((c, i) => (c.visible = !soy && i < n));
      caseCartons.forEach((c, i) => (c.visible = soy && i < n));
    },
    palletCount: 0,
    setPallet(n) {
      world.palletCount = n;
      palletBoxes.forEach((b, i) => (b.visible = i < n));
    },
    PALLET,

    // -- freezer -----------------------------------------------------------------
    setFreezer(value, alarm = feed.product === "soy" ? value > 6 : value > -18) {
      tempPanel.redraw(value, alarm);
    },
    // "meal" (frozen trays, -18 °C tunnel) or "soy" (1 L cartons, 4 °C chiller)
    setProduct(product) {
      feed.product = product;
      for (const tr of trays) {
        tr.product = product;
        applyProduct(tr);
      }
      world.setCase(world.caseCount);
      world.setFreezer(product === "soy" ? 4 : -18);
    },
    CARTON,

    // -- vision ------------------------------------------------------------------
    setVision(fog) {
      coneMat.color.setHex(0x7fdcff).lerp(new THREE.Color(0x777777), fog);
      coneMat.opacity = 0.07 + 0.05 * fog * (0.6 + 0.4 * Math.random());
      lensFog.scale.setScalar(0.001 + 0.42 * fog);
      lensFog.material.opacity = 0.9 * fog;
      vis.fog = fog;
      const conf = Math.round(97 - 56 * fog);
      visionLabel.set(`Vision ${conf}%`, fog > 0.5 ? "#ffb4a8" : "#bdf0ff");
    },
    showVisionLabel(on) {
      visionLabel.visible = on;
    },
    setVisionTags(on) {
      vis.tags = on;
      vis.text = "";
    },
    showToolTag(text, color = "#bdf0ff") {
      toolTag.set(text, color);
      toolTag.visible = true;
    },
    // Screen position (CSS pixels) of a world point.
    toScreen(v) {
      const p = v.clone().project(camera);
      return { x: ((p.x + 1) / 2) * canvas.clientWidth, y: ((1 - p.y) / 2) * canvas.clientHeight };
    },

    // -- light curtain -----------------------------------------------------------
    setCurtain(on) {
      beamMat.opacity = 0.6 * on;
    },
    flashCurtain(color) {
      beamMat.color.setHex(color);
    },
    CURTAIN,

    // -- data and shield ---------------------------------------------------------
    packet,
    cloudLabel,
    shield,
    shieldCenter,
    SHIELD_R,
    CABINET,
    leds,
    screen,
    shatter(at) {
      shards.forEach((s) => {
        s.position.copy(at);
        s.userData.v.set(Math.random() - 0.5, Math.random() - 0.2, Math.random() - 0.5).normalize().multiplyScalar(0.8 + Math.random());
        s.material.opacity = 1;
        s.visible = true;
      });
    },
    shards,

    // -- worker ------------------------------------------------------------------
    worker,
    workerState,
    workerRing,
    showWorker(x, z, facing = Math.PI) {
      worker.visible = true;
      worker.position.set(x, 0, z);
      worker.rotation.y = facing;
    },
    async walkWorker(token, x, z, speed = 1.0) {
      const from = worker.position.clone();
      const to = new THREE.Vector3(x, 0, z);
      worker.rotation.y = Math.atan2(to.x - from.x, to.z - from.z);
      workerState.walk = 1;
      await tween(token, from.distanceTo(to) / speed, (k) => worker.position.lerpVectors(from, to, k), ease.linear);
      workerState.walk = 0;
    },

    // -- effects -----------------------------------------------------------------
    async impact(token, at) {
      impact.position.copy(at);
      world.shake(0.14);
      await tween(token, 0.6, (k) => {
        impact.scale.setScalar(0.2 + 1.4 * k);
        impact.material.opacity = 1 - k;
      }, ease.out);
      impact.scale.setScalar(0.001);
    },
    tipWorld() {
      tool.updateWorldMatrix(true, false);
      return new THREE.Vector3(0, -TOOL, 0).applyMatrix4(tool.matrixWorld);
    },
    COLORS,
    HOME,
    CASE,
    V: (x, y, z) => new THREE.Vector3(x, y, z),
    THREE,
  };

  world.reset();
  return world;
}
