// "How it works" diagrams: where a ramen ai node sits in a robot stack, one per chapter.
//
//   import { DIAGRAMS, renderDiagram } from "./diagrams.js";
//   renderDiagram(container, "ros2");   // ids: overview, ros2, plc, vlm, mes
//
// Each diagram is drawn twice: a wide SVG (900 px viewBox) and a tall one (360 px) that a
// container query in diagrams.css swaps in on narrow screens. Both animate the same loop:
// a request dot runs from the deciding component into ramen, turns green and carries on to
// the executor; then a second request is denied at ramen and steering runs back.
// The words are short on purpose; edit them in DIAGRAMS below.

const NS = "http://www.w3.org/2000/svg";
const W = 900;
const TALL_W = 360;

// Node kinds: "" (component), "decider" (makes the request), "ramen", "note" (dashed,
// no title), "untouched" (left alone by ramen), "bar" (a layer under everything).
export const DIAGRAMS = {
  overview: {
    label: "System 2 decides, ramen ai checks the decision, System 1 executes it",
    h: 370,
    nodes: {
      perc: { x: 40, y: 36, w: 170, h: 70, title: "Perception", sub: ["cameras, lidar, force"] },
      s2: { x: 330, y: 36, w: 230, h: 70, kind: "decider", title: "System 2", sub: ["VLM / LLM planner", "deliberate · ~1–10 Hz"] },
      ramen: { x: 345, y: 152, w: 200, h: 72, kind: "ramen", title: "ramen ai", sub: ["policy check", "signed receipt"] },
      s1: { x: 330, y: 270, w: 230, h: 70, title: "System 1", sub: ["motor policy, controller", "fast · 100–1000 Hz"] },
      act: { x: 680, y: 270, w: 180, h: 70, title: "Actuators", sub: ["motors, grippers"] },
      n1: {
        x: 600, y: 152, w: 270, h: 72, kind: "note",
        sub: ["Checks each System 2 decision", "(a skill or a task),", "not every motor tick."],
        tall: ["Checks each System 2 decision (a skill", "or a task), not every motor tick."],
      },
      n2: {
        x: 24, y: 262, w: 270, h: 86, kind: "note",
        sub: ["System 1 keeps a local envelope:", "speed, force and keep-out limits", "from the signed release.", "No network in the fast loop."],
        tall: ["System 1 keeps a local envelope (speed,", "force, keep-out) from the signed", "release. No network in the fast loop."],
      },
    },
    edges: [
      ["perc", "s2", ["observations"]],
      ["s2", "ramen", ["skill / task"]],
      ["ramen", "s1", ["released ✓", "+ envelope"]],
      ["s1", "act", ["motor commands"]],
    ],
    tallRows: [["perc"], ["s2"], ["ramen"], ["s1"], ["act"], ["n1"], ["n2"]],
    route: ["s2", "ramen", "s1", "act"],
    steer: { d: "M 345 188 C 262 188 252 71 330 71", label: [258, 132], anchor: "end" },
  },

  ros2: {
    label: "A ramen_gate node filters action goals between the planner node and MoveIt or Nav2",
    h: 380,
    nodes: {
      cam: { x: 24, y: 52, w: 150, h: 70, title: "/camera", sub: ["camera driver node"] },
      planner: { x: 300, y: 52, w: 190, h: 70, kind: "decider", title: "planner", sub: ["LLM / VLM node"] },
      ramen: { x: 650, y: 52, w: 210, h: 70, kind: "ramen", title: "ramen_gate", sub: ["filters action goals", "and service calls"] },
      mg: { x: 650, y: 196, w: 210, h: 70, title: "move_group / Nav2", sub: ["MoveIt planning", "or navigation"] },
      ctrl: { x: 300, y: 196, w: 200, h: 70, title: "controller_manager", sub: ["ros2_control"] },
      robot: { x: 24, y: 196, w: 140, h: 70, title: "Robot", sub: ["drives, sensors"] },
      fast: {
        x: 24, y: 292, w: 836, h: 30, kind: "note",
        sub: ["/joint_states · /cmd_vel · /tf: high-rate topics are never routed through ramen"],
        tall: ["/joint_states, /cmd_vel, /tf: high-rate", "topics are never routed through ramen"],
      },
      dds: { x: 24, y: 336, w: 836, h: 30, kind: "bar", sub: ["DDS · discovery and transport under every node, topic and action"], tall: ["DDS: transport under every node"] },
    },
    edges: [
      ["cam", "planner", ["/image · topic"]],
      ["planner", "ramen", ["/pick_place", "action goal"]],
      ["ramen", "mg", ["goal ✓ + receipt"]],
      ["mg", "ctrl", ["FollowJointTrajectory"]],
      ["ctrl", "robot", ["hardware interface"]],
    ],
    tallRows: [["cam"], ["planner"], ["ramen"], ["mg"], ["ctrl"], ["robot"], ["fast"], ["dds"]],
    route: ["planner", "ramen", "mg", "ctrl", "robot"],
    steer: { d: "M 755 52 C 755 12 395 12 395 52", label: [575, 15], text: "rejected goal + steering" },
  },

  plc: {
    label: "ramen gates supervisory writes to a PLC and never touches the safety PLC",
    h: 316,
    nodes: {
      sup: { x: 20, y: 70, w: 180, h: 84, kind: "decider", title: "Supervisory", sub: ["AI agent · MES · SCADA"] },
      ramen: { x: 290, y: 70, w: 150, h: 84, kind: "ramen", title: "ramen gate", sub: ["policy check", "signed receipt"] },
      plc: { x: 600, y: 70, w: 150, h: 84, title: "PLC", sub: ["scan cycle in ms", "deterministic logic"] },
      mach: { x: 790, y: 70, w: 90, h: 84, title: "Machine", sub: ["I/O, motors,", "valves"] },
      sis: {
        x: 560, y: 226, w: 320, h: 76, kind: "untouched", title: "Safety PLC / SIS",
        sub: ["e-stops, light curtains, interlocks"],
      },
      n: {
        x: 20, y: 226, w: 480, h: 76, kind: "note",
        sub: ["Untouched: ramen never sits in the PLC scan loop", "or in the safety chain. It gates the writes above them."],
        tall: ["Untouched: ramen never sits in the PLC", "scan loop or in the safety chain. It", "gates the writes above them."],
      },
    },
    edges: [
      ["sup", "ramen", ["setpoint /", "mode change"]],
      ["ramen", "plc", ["OPC UA / Modbus", "write ✓"]],
      ["plc", "mach", ["I/O"]],
      ["mach", "sis", ["hard-wired"], { kind: "wired", fromX: 835 }],
    ],
    tallRows: [["sup"], ["ramen"], ["plc"], ["mach"], ["sis"], ["n"]],
    route: ["sup", "ramen", "plc", "mach"],
    steer: { d: "M 365 70 C 365 24 110 24 110 70", label: [238, 26], text: "rejected write + steering" },
  },

  vlm: {
    label: "A VLM planner writes plan steps; ramen checks each step before a skill or VLA runs it",
    h: 340,
    nodes: {
      cam: { x: 20, y: 40, w: 150, h: 64, title: "Camera image", sub: ["RGB-D frames"] },
      instr: { x: 20, y: 196, w: 150, h: 64, title: "Instruction", sub: ["“slice the bread”"] },
      vlm: { x: 210, y: 110, w: 140, h: 84, kind: "decider", title: "VLM planner", sub: ["reads the scene,", "writes a plan"] },
      plan: { x: 400, y: 96, w: 160, h: 112, title: "Plan steps", mono: ["1 pick(knife)", "2 cut(bread)", "3 place(knife, rack)"] },
      ramen: { x: 610, y: 110, w: 120, h: 84, kind: "ramen", title: "ramen ai", sub: ["checks", "each step"] },
      skills: { x: 770, y: 110, w: 110, h: 84, title: "Skills", sub: ["skill library", "or VLA"] },
      robot: { x: 770, y: 252, w: 110, h: 56, title: "Robot" },
    },
    edges: [
      ["cam", "vlm", []],
      ["instr", "vlm", []],
      ["vlm", "plan", []],
      ["plan", "ramen", []],
      ["ramen", "skills", []],
      ["skills", "robot", ["actions"], { side: "left" }],
    ],
    tallRows: [["cam", "instr"], ["vlm"], ["plan"], ["ramen"], ["skills"], ["robot"]],
    tallLabels: { "vlm-plan": ["text / JSON"], "plan-ramen": ["one step at a time"], "ramen-skills": ["step ✓ + receipt"] },
    route: ["vlm", "plan", "ramen", "skills", "robot"],
    steer: { d: "M 670 194 C 670 300 280 300 280 194", label: [475, 296], text: "denied step + steering" },
  },

  mes: {
    label: "ramen gates MES order and recipe changes and writes signed receipts to the audit trail",
    h: 330,
    nodes: {
      erp: { x: 20, y: 74, w: 110, h: 84, title: "ERP", sub: ["orders, BOM"] },
      mes: { x: 180, y: 74, w: 190, h: 84, kind: "decider", title: "MES", sub: ["work orders, recipes,", "lot genealogy"] },
      ramen: { x: 430, y: 74, w: 170, h: 84, kind: "ramen", title: "ramen gate", sub: ["order + recipe changes,", "dispatches"] },
      line: { x: 690, y: 74, w: 190, h: 84, title: "Line / cell", sub: ["PLCs, robots"] },
      audit: { x: 180, y: 234, w: 420, h: 70, title: "Audit trail · batch record", sub: ["every decision with its signed receipt"] },
    },
    edges: [
      ["erp", "mes", []],
      ["mes", "ramen", ["change"]],
      ["ramen", "line", ["dispatch ✓"]],
      ["ramen", "audit", ["signed receipts"], { fromX: 515, kind: "receipt", tall: "left" }],
    ],
    tallRows: [["erp"], ["mes"], ["ramen"], ["line"], ["audit"]],
    tallLabels: { "erp-mes": ["work order"] },
    route: ["mes", "ramen", "line"],
    steer: { d: "M 515 74 C 515 30 275 30 275 74", label: [395, 31], text: "rejected change + steering" },
  },
};

// -- geometry --------------------------------------------------------------------------

const centre = (n) => ({ x: n.x + n.w / 2, y: n.y + n.h / 2 });

// Where the ray from a box's centre towards (dx, dy) leaves the box.
function exitPoint(n, dx, dy) {
  const c = centre(n);
  const tx = dx ? n.w / 2 / Math.abs(dx) : Infinity;
  const ty = dy ? n.h / 2 / Math.abs(dy) : Infinity;
  const t = Math.min(tx, ty);
  return { x: c.x + dx * t, y: c.y + dy * t };
}

function clippedLine(a, b, fromX) {
  const ca = fromX == null ? centre(a) : { x: fromX, y: a.y + a.h / 2 };
  const cb = fromX == null ? centre(b) : { x: fromX, y: b.y + b.h / 2 };
  const dx = cb.x - ca.x;
  const dy = cb.y - ca.y;
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len;
  const uy = dy / len;
  const p = fromX == null ? exitPoint(a, ux, uy) : { x: fromX, y: dy > 0 ? a.y + a.h : a.y };
  const q = fromX == null ? exitPoint(b, -ux, -uy) : { x: fromX, y: dy > 0 ? b.y : b.y + b.h };
  return { p, q: { x: q.x - ux * 3, y: q.y - uy * 3 }, horizontal: Math.abs(dx) >= Math.abs(dy) };
}

// Absolute M / L / C path data to a polyline (cubics sampled).
function samplePath(d) {
  const nums = d.match(/[MLC]|-?\d*\.?\d+/g);
  const pts = [];
  let cur = null;
  let i = 0;
  while (i < nums.length) {
    const cmd = nums[i++];
    if (cmd === "M" || cmd === "L") {
      cur = { x: +nums[i++], y: +nums[i++] };
      pts.push(cur);
    } else if (cmd === "C") {
      const [x1, y1, x2, y2, x, y] = nums.slice(i, i + 6).map(Number);
      i += 6;
      const p0 = cur;
      for (let s = 1; s <= 24; s++) {
        const t = s / 24;
        const m = 1 - t;
        pts.push({
          x: m * m * m * p0.x + 3 * m * m * t * x1 + 3 * m * t * t * x2 + t * t * t * x,
          y: m * m * m * p0.y + 3 * m * m * t * y1 + 3 * m * t * t * y2 + t * t * t * y,
        });
      }
      cur = { x, y };
    }
  }
  return pts;
}

function polyline(pts) {
  const acc = [0];
  for (let i = 1; i < pts.length; i++) acc.push(acc[i - 1] + Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y));
  const total = acc[acc.length - 1] || 1;
  return (k) => {
    const s = Math.max(0, Math.min(1, k)) * total;
    let i = 1;
    while (i < acc.length - 1 && acc[i] < s) i++;
    const seg = acc[i] - acc[i - 1] || 1;
    const f = (s - acc[i - 1]) / seg;
    return { x: pts[i - 1].x + (pts[i].x - pts[i - 1].x) * f, y: pts[i - 1].y + (pts[i].y - pts[i - 1].y) * f };
  };
}

// -- tall layout (phones) --------------------------------------------------------------

const TALL = { left: 26, right: 292, gap: 34, steerX: 322 };

function nodeHeight(n, lines) {
  if (n.kind === "note" || n.kind === "bar") return 14 + 15 * lines.length;
  return Math.max(46, 30 + 15 * ((n.mono || n.sub || []).length));
}

function tallLayout(def) {
  const nodes = {};
  let y = 14;
  for (const row of def.tallRows) {
    const span = TALL.right - TALL.left;
    const w = row.length === 1 ? span : (span - 12 * (row.length - 1)) / row.length;
    let h = 0;
    for (const id of row) {
      const src = def.nodes[id];
      const lines = src.tall || src.sub || [];
      h = Math.max(h, nodeHeight(src, lines));
    }
    row.forEach((id, i) => {
      const src = def.nodes[id];
      nodes[id] = { ...src, sub: src.tall || src.sub, x: TALL.left + i * (w + 12), y, w, h };
    });
    y += h + TALL.gap;
  }
  return { nodes, h: y - TALL.gap + 14 };
}

function tallSteer(nodes, from, to) {
  const a = nodes[from];
  const b = nodes[to];
  const ya = a.y + a.h / 2;
  const yb = b.y + b.h / 2;
  const x = TALL.steerX;
  return {
    d: `M ${a.x + a.w} ${ya} L ${x - 8} ${ya} C ${x} ${ya} ${x} ${ya} ${x} ${ya - 8} L ${x} ${yb + 8} C ${x} ${yb} ${x} ${yb} ${x - 8} ${yb} L ${b.x + b.w + 3} ${yb}`,
    label: [x + 12, (ya + yb) / 2],
    vertical: true,
  };
}

// -- drawing ---------------------------------------------------------------------------

let uid = 0;

function el(tag, attrs = {}, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

function text(parent, x, y, str, cls, anchor = "middle") {
  const t = el("text", { x, y, class: cls, "text-anchor": anchor }, parent);
  t.textContent = str;
  return t;
}

function drawNode(g, id, n) {
  const kind = n.kind || "";
  const grp = el("g", { class: `dg-node ${kind ? `dg-${kind}` : ""}`, "data-id": id }, g);
  el("rect", { x: n.x, y: n.y, width: n.w, height: n.h, rx: kind === "bar" ? 8 : 12, class: "dg-box" }, grp);
  const cx = n.x + n.w / 2;
  const subs = n.mono || n.sub || [];
  if (!n.title) {
    const top = n.y + (n.h - 15 * subs.length) / 2 + 11;
    subs.forEach((s, i) => text(grp, cx, top + 15 * i, s, "dg-note-text"));
    return grp;
  }
  const block = 16 + (subs.length ? 4 + 15 * subs.length : 0);
  const base = n.y + (n.h - block) / 2 + 13;
  text(grp, cx, base, n.title, "dg-title");
  subs.forEach((s, i) => text(grp, cx, base + 19 + 15 * i, s, n.mono ? "dg-mono" : "dg-sub"));
  if (kind === "untouched") text(grp, n.x + n.w - 12, n.y + 18, "untouched", "dg-tag", "end");
  return grp;
}

function drawEdge(g, nodes, [from, to, label, opt = {}], ids, tall, tallLabels) {
  const a = nodes[from];
  const b = nodes[to];
  const cls = `dg-edge ${opt.kind ? `dg-edge-${opt.kind}` : ""}`;
  const marker = opt.kind === "wired" ? null : `url(#${ids.arrow})`;
  let lbl = tall ? tallLabels?.[`${from}-${to}`] || label : label;
  if (tall && opt.tall === "left") {
    // round the side of the column so the line does not cross the boxes between
    const x = 12;
    const ya = a.y + a.h / 2;
    const yb = b.y + b.h / 2;
    el("path", { d: `M ${a.x} ${ya} L ${x + 6} ${ya} Q ${x} ${ya} ${x} ${ya + 6} L ${x} ${yb - 6} Q ${x} ${yb} ${x + 6} ${yb} L ${b.x - 3} ${yb}`, class: cls, "marker-end": marker }, g);
    return;
  }
  const { p, q, horizontal } = clippedLine(a, b, tall ? null : opt.fromX);
  el("line", { x1: p.x, y1: p.y, x2: q.x, y2: q.y, class: cls, "marker-end": marker }, g);
  if (!lbl?.length) return;
  const mx = (p.x + q.x) / 2;
  const my = (p.y + q.y) / 2;
  if (tall) lbl = [lbl.join(" ")];
  if (horizontal && !tall) {
    lbl.forEach((s, i) => text(g, mx, my - 8 - 13 * (lbl.length - 1 - i), s, "dg-elabel"));
  } else {
    const left = opt.side === "left";
    const x = tall ? Math.max(p.x, q.x) + 9 : mx + (left ? -10 : 10);
    lbl.forEach((s, i) => text(g, x, my + 4 + 13 * (i - (lbl.length - 1) / 2), s, "dg-elabel", left && !tall ? "end" : "start"));
  }
}

function buildSvg(def, layout, tall) {
  const ids = { arrow: `dg-a${++uid}`, steer: `dg-s${uid}`, glow: `dg-g${uid}` };
  const w = tall ? TALL_W : W;
  const svg = el("svg", {
    viewBox: `0 0 ${w} ${layout.h}`,
    class: `dg-svg ${tall ? "dg-tall" : "dg-wide"}`,
    role: "img",
    "aria-label": def.label,
  });
  const defs = el("defs", {}, svg);
  const arrow = (id, cls) => {
    const m = el("marker", { id, viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" }, defs);
    el("path", { d: "M 0 1 L 9 5 L 0 9 z", class: cls }, m);
  };
  arrow(ids.arrow, "dg-arrowhead");
  arrow(ids.steer, "dg-arrowhead-steer");

  const nodes = layout.nodes;
  const steer = tall ? tallSteer(nodes, "ramen", def.route[0]) : def.steer;

  const edges = el("g", { class: "dg-edges" }, svg);
  for (const e of def.edges) drawEdge(edges, nodes, e, ids, tall, def.tallLabels);

  el("path", { d: steer.d, class: "dg-steer", "marker-end": `url(#${ids.steer})` }, svg);
  const sl = steer.label;
  const st = text(svg, sl[0], sl[1], def.steer.text || "steering", "dg-steer-label", tall ? "middle" : def.steer.anchor || "middle");
  if (tall) st.setAttribute("transform", `rotate(90 ${sl[0]} ${sl[1]})`);

  const nodeGroups = {};
  const ng = el("g", { class: "dg-nodes" }, svg);
  for (const [id, n] of Object.entries(nodes)) nodeGroups[id] = drawNode(ng, id, n);

  // verdict pill: takes the place of the ramen box's subtitle while a verdict shows
  const r = nodes.ramen;
  const nsub = (r.sub || []).length;
  const block = 16 + (nsub ? 4 + 15 * nsub : 0);
  const base = r.y + (r.h - block) / 2 + 13;
  const py = nsub ? base + 19 + (15 * (nsub - 1)) / 2 - 4 : r.y + r.h - 16;
  const pill = el("g", { class: "dg-pill" }, svg);
  const pw = Math.min(r.w - 16, 132);
  el("rect", { x: r.x + r.w / 2 - pw / 2, y: py - 11, width: pw, height: 22, rx: 11 }, pill);
  const pt = text(pill, r.x + r.w / 2, py + 4, "", "dg-pill-text");

  const dots = el("g", { class: "dg-dots" }, svg);
  const trail = [3.2, 4.2, 5.2].map((rad) => el("circle", { r: rad, class: "dg-dot dg-trail" }, dots));
  const head = el("circle", { r: 7, class: "dg-dot" }, dots);

  // routes: decider -> ramen, ramen -> executor, steering back
  const pts = def.route.map((id) => centre(nodes[id]));
  const at = def.route.indexOf("ramen");
  const routes = {
    toRamen: polyline(pts.slice(0, at + 1)),
    onward: polyline(pts.slice(at)),
    steer: polyline(samplePath(steer.d)),
  };
  // the dot hides while it passes through a box, and a request stops at ramen's edge
  const solids = Object.values(nodes).filter((n) => n.kind !== "note" && n.kind !== "bar");
  const inside = (p, n) => p.x > n.x + 2 && p.x < n.x + n.w - 2 && p.y > n.y + 2 && p.y < n.y + n.h - 2;
  const hidden = (p) => solids.some((n) => inside(p, n));
  let entry = 1;
  for (let i = 0; i <= 400; i++) {
    if (inside(routes.toRamen(i / 400), r)) {
      entry = Math.max(0, (i - 4) / 400);
      break;
    }
  }
  return { svg, nodeGroups, pill, pillText: pt, head, trail, routes, entry, hidden, end: def.route[def.route.length - 1], start: def.route[0] };
}

// -- animation -------------------------------------------------------------------------

const ease = (k) => (k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2);

const PHASES = [
  { t: 0.5, kind: "rest" },
  { t: 1.1, kind: "go", route: "toRamen", tone: "req" },
  { t: 0.8, kind: "hit", tone: "ok", pill: "✓ allowed · signed" },
  { t: 1.2, kind: "go", route: "onward", tone: "ok" },
  { t: 0.9, kind: "arrive", tone: "ok" },
  { t: 1.1, kind: "go", route: "toRamen", tone: "req" },
  { t: 1.1, kind: "hit", tone: "deny", pill: "✗ denied" },
  { t: 1.3, kind: "go", route: "steer", tone: "steer" },
  { t: 1.2, kind: "arrive", tone: "steer" },
];
const PERIOD = PHASES.reduce((s, p) => s + p.t, 0);

function animate(parts, reduced) {
  const { nodeGroups, pill, pillText, head, trail, routes, entry, hidden } = parts;
  const ramen = nodeGroups.ramen;
  const place = (c, p) => {
    c.setAttribute("cx", p.x.toFixed(1));
    c.setAttribute("cy", p.y.toFixed(1));
    c.style.visibility = hidden(p) ? "hidden" : "";
  };
  const setTone = (tone, visible = true) => {
    for (const c of [head, ...trail]) {
      c.setAttribute("data-tone", tone);
      c.style.opacity = visible ? "" : "0";
    }
  };
  const state = (phase) => {
    ramen.classList.toggle("dg-hit-ok", phase.tone === "ok" && phase.kind !== "rest");
    ramen.classList.toggle("dg-hit-deny", phase.tone === "deny" || phase.tone === "steer");
    nodeGroups[parts.end].classList.toggle("dg-run", phase.kind === "arrive" && phase.tone === "ok");
    nodeGroups[parts.start].classList.toggle("dg-steered", phase.kind === "arrive" && phase.tone === "steer");
    const verdict = phase.tone === "ok" ? "ok" : phase.tone === "deny" || phase.tone === "steer" ? "deny" : "";
    const text = phase.pill || (verdict === "ok" ? "✓ allowed · signed" : verdict === "deny" ? "✗ denied" : "");
    pillText.textContent = text;
    pill.setAttribute("data-tone", verdict);
    pill.classList.toggle("on", !!text);
    ramen.classList.toggle("dg-verdict", !!text);
  };

  if (reduced) {
    // static: the denied request held at ramen, steering drawn
    state({ kind: "hit", tone: "deny", pill: "✗ denied → steering" });
    setTone("deny");
    place(head, routes.toRamen(entry));
    trail.forEach((c) => (c.style.opacity = "0"));
    return () => {};
  }

  let raf = 0;
  let last = -1;
  const t0 = performance.now();
  const frame = (now) => {
    if (!parts.svg.isConnected) return;
    let t = ((now - t0) / 1000) % PERIOD;
    let i = 0;
    while (t > PHASES[i].t) t -= PHASES[i++].t;
    const phase = PHASES[i];
    const k = t / phase.t;
    if (i !== last) {
      state(phase);
      last = i;
    }
    if (phase.kind === "rest") {
      setTone("req", false);
    } else if (phase.kind === "go") {
      setTone(phase.tone);
      const f = routes[phase.route];
      const span = phase.route === "toRamen" ? entry : 1;
      place(head, f(ease(k) * span));
      trail.forEach((c, j) => place(c, f(ease(Math.max(0, k - 0.05 * (j + 1))) * span)));
    } else if (phase.kind === "hit") {
      setTone(phase.tone);
      const p = routes.toRamen(entry);
      const shake = phase.tone === "deny" ? Math.sin(k * 40) * 3 * (1 - k) : 0;
      place(head, { x: p.x + shake, y: p.y });
      trail.forEach((c) => place(c, p));
    } else {
      setTone(phase.tone, k < 0.35);
    }
    raf = requestAnimationFrame(frame);
  };
  raf = requestAnimationFrame(frame);
  return () => cancelAnimationFrame(raf);
}

// -- public ----------------------------------------------------------------------------

export function renderDiagram(container, id) {
  container._dgStop?.();
  container._dgStop = null;
  container.replaceChildren();
  const def = DIAGRAMS[id];
  if (!def) return;

  const wrap = document.createElement("div");
  wrap.className = "dg";
  wrap.dataset.diagram = id;
  const wide = buildSvg(def, { nodes: def.nodes, h: def.h }, false);
  const tall = buildSvg(def, tallLayout(def), true);
  const legend = document.createElement("div");
  legend.className = "dg-legend";
  legend.innerHTML =
    '<span><i data-tone="req"></i>request</span><span><i data-tone="ok"></i>allowed, signed</span>' +
    '<span><i data-tone="deny"></i>denied</span><span><i data-tone="steer"></i>steering back</span>';
  wrap.append(wide.svg, tall.svg, legend);
  container.appendChild(wrap);

  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const stops = [animate(wide, reduced), animate(tall, reduced)];
  container._dgStop = () => stops.forEach((s) => s());
}
