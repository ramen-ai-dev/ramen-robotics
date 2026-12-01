// DOM overlay: story card, planner request, the tool call sent to ramen ai, ramen's
// response, the work-order ticket, the mode pill, the blobs that carry the request and the
// verdict, transitions and the advance/autoplay controls.

import { clock, ease, tween, until } from "./anim.js";
import { LABELS } from "./cards.js";
import { renderDiagram } from "./diagrams.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

function show(el, on) {
  el.classList.toggle("on", on);
}

// Side-column panels: unhide, then fade in; fade out, then stop taking space.
function panel(el, on) {
  clearTimeout(el._hide);
  if (on) {
    el.hidden = false;
    void el.offsetWidth;
    el.classList.add("on");
  } else if (!el.hidden) {
    el.classList.remove("on");
    el._hide = setTimeout(() => (el.hidden = true), 450);
  }
}

function valueHtml(v) {
  if (Array.isArray(v)) return `[${v.map(valueHtml).join(", ")}]`;
  if (typeof v === "string") return `<span class="s">"${esc(v)}"</span>`;
  return `<span class="n">${esc(JSON.stringify(v))}</span>`;
}

function jsonHtml(args, highlight = []) {
  const keys = Object.keys(args);
  const lines = keys.map((k, i) => {
    const line = `  <span class="k">"${esc(k)}"</span>: ${valueHtml(args[k])}${i < keys.length - 1 ? "," : ""}`;
    return highlight.includes(k) ? `<span class="hl">${line}</span>` : line;
  });
  return ["{", ...lines, "}"].join("\n");
}

function centre(target) {
  if (target instanceof Element) {
    const r = target.getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  }
  return target;
}

export function createUI({ onJump, steps, sections }) {
  const state = { advance: false, waiting: false, autoplay: false };

  // -- controls -----------------------------------------------------------------
  // One group of dots per section; each dot jumps to a step.
  const dots = $("dots");
  const dotEls = [];
  for (const sec of sections) {
    const group = document.createElement("div");
    group.className = "dot-group";
    group.title = sec.title;
    steps.forEach((step, i) => {
      if (step.section !== sec.id) return;
      const b = document.createElement("button");
      b.className = `dot ${step.kind === "intro" || step.kind === "outro" ? "edge" : ""}`;
      b.title = step.title;
      b.setAttribute("aria-label", step.title);
      b.addEventListener("click", () => onJump(i));
      group.appendChild(b);
      dotEls[i] = b;
    });
    dots.appendChild(group);
  }
  const sectionStart = (k) => steps.findIndex((st) => st.section === sections[k]?.id);

  const advance = () => {
    if (state.waiting) state.advance = true;
    else clock.scale = 3; // fast-forward the running animation to the next card
  };
  $("next").addEventListener("click", advance);
  $("back").addEventListener("click", () => onJump(Math.max(0, ui.index - 1)));
  $("auto").addEventListener("click", () => ui.setAutoplay(!state.autoplay));
  for (const c of document.querySelectorAll("canvas.stage")) c.addEventListener("click", advance);
  window.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight" || e.key === " " || e.key === "Enter" || e.key === "PageDown") {
      e.preventDefault();
      advance();
    } else if (e.key === "ArrowLeft" || e.key === "PageUp") {
      onJump(Math.max(0, ui.index - 1));
    } else if (e.key === "r" || e.key === "R") {
      onJump(ui.index);
    } else if (e.key === "a" || e.key === "A") {
      ui.setAutoplay(!state.autoplay);
    } else if (e.key === "f" || e.key === "F") {
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen?.();
    } else if (/^[1-9]$/.test(e.key) && sectionStart(Number(e.key) - 1) >= 0) {
      onJump(sectionStart(Number(e.key) - 1)); // 1, 2, 3: jump to a section
    }
  });

  const ui = {
    index: 0,

    setChapter(i) {
      ui.index = i;
      dotEls.forEach((d, j) => {
        d.classList.toggle("done", j < i);
        d.classList.toggle("now", j === i);
      });
    },

    setAutoplay(on) {
      state.autoplay = on;
      $("auto").classList.toggle("on", on);
      $("auto").setAttribute("aria-pressed", String(on));
    },

    // Waits for the presenter (click, space, arrow) or, in autoplay, a reading delay.
    async next(token, words = 12) {
      clock.scale = 1;
      state.advance = false;
      state.waiting = true;
      let waited = 0;
      const readFor = Math.max(3.2, words * 0.33);
      $("next").classList.add("pulse");
      try {
        await until(token, (real) => {
          waited += real;
          return state.advance || (state.autoplay && waited >= readFor);
        });
      } finally {
        state.waiting = false;
        $("next").classList.remove("pulse");
      }
    },

    clear() {
      for (const id of ["card", "mode"]) show($(id), false);
      for (const id of ["request", "payload", "response", "ticket"]) {
        const el = $(id);
        clearTimeout(el._hide);
        el.classList.remove("on");
        el.hidden = true;
      }
      $("blobs").replaceChildren();
      document.body.classList.remove("danger", "ramen", "answer", "dim");
    },

    card({ kicker = "", title = "", body = "", incident = null, diagram = null, tone = "" }) {
      const el = $("card");
      el.className = `card ${tone}`;
      $("card-kicker").textContent = kicker;
      $("card-kicker").hidden = !kicker;
      const dg = $("card-diagram");
      dg.hidden = !diagram;
      if (diagram) renderDiagram(dg, diagram);
      else dg.replaceChildren();
      $("card-title").textContent = title;
      $("card-body").textContent = body;
      $("card-body").hidden = !body;
      const inc = $("card-incident");
      inc.hidden = !incident;
      if (incident) {
        $("inc-label").textContent = `${LABELS.happened} · ${incident.when}`;
        $("inc-text").textContent = incident.text;
        $("inc-ref").textContent = incident.ref || "";
      }
      void el.offsetWidth;
      show(el, true);
      return [title, body, incident?.text].filter(Boolean).join(" ").split(/\s+/).length;
    },
    hideCard() {
      show($("card"), false);
    },

    request(text) {
      $("request-label").textContent = LABELS.planner;
      $("request-text").textContent = `“${text}”`;
      panel($("request"), true);
    },
    hideRequest() {
      panel($("request"), false);
    },

    mode(which) {
      const el = $("mode");
      if (!which) {
        show(el, false);
        document.body.classList.remove("danger", "ramen");
        return;
      }
      el.textContent = which === "without" ? LABELS.without : LABELS.with;
      el.className = `mode ${which}`;
      document.body.classList.toggle("danger", which === "without");
      document.body.classList.toggle("ramen", which === "with");
      show(el, true);
    },

    // The governed tool call, exactly as it is sent.
    payload(call) {
      $("payload-label").textContent = LABELS.payload;
      $("payload-tool").textContent = call.tool;
      $("payload-template").textContent = `· ${call.bundleInfo.template}`;
      $("payload-json").innerHTML = jsonHtml(call.arguments, call.highlight);
      $("payload").className = `panel payload ${call.expect === "allow" ? "allow" : ""}`;
      panel($("payload"), true);
    },
    hidePayload() {
      panel($("payload"), false);
    },

    responsePending(call) {
      const el = $("response");
      el.className = "panel response";
      $("response-label").textContent = LABELS.ramen;
      $("response-src").textContent = "";
      $("response-src").className = "response-src";
      $("response-bundle").textContent = `${call.bundleInfo.label} · ${call.bundleInfo.id}`;
      $("response-pending-text").textContent = LABELS.evaluating;
      panel(el, true);
      document.body.classList.add("answer");
    },

    responseDone(result) {
      const el = $("response");
      const allowed = result.allowed;
      el.className = `panel response done ${allowed ? "allow" : "deny"} on`;
      const src = $("response-src");
      if (result.source === "live") {
        src.textContent = `${LABELS.live} · ${(result.latency_ms / 1000).toFixed(1)} s`;
        src.className = "response-src live";
      } else {
        src.textContent = LABELS.recorded;
        src.title = result.why || "";
        src.className = "response-src";
      }
      const chip = $("response-chip");
      chip.textContent = allowed ? LABELS.allowed : LABELS.denied;
      chip.className = `chip ${allowed ? "ok" : "deny"}`;
      const pols = result.policies || [];
      const passed = pols.filter((p) => p.allowed).length;
      $("response-meta").textContent = pols.length ? `${passed} of ${pols.length} policies passed` : "";

      // On a denial with many policies, the passing ones fold into one line.
      const fold = !allowed && pols.length > 4;
      const shown = fold ? pols.filter((p) => !p.allowed) : pols;
      const list = $("response-policies");
      list.replaceChildren(
        ...shown.map((p) => {
          const li = document.createElement("li");
          li.className = p.allowed ? "pass" : "fail";
          const why = !p.allowed && p.violations?.[0]?.reason;
          const anchors = (allowed || !p.allowed) && p.anchors?.length ? p.anchors.slice(0, 3).join(" · ") : "";
          li.innerHTML =
            `<span class="mark">${p.allowed ? "✓" : "✗"}</span><span class="name">${esc(p.name)}</span>` +
            (why ? `<span class="why">${esc(why)}</span>` : "") +
            (anchors ? `<span class="anchors">${esc(anchors)}</span>` : "");
          return li;
        })
      );
      if (fold && passed) {
        const li = document.createElement("li");
        li.className = "pass";
        li.innerHTML = `<span class="mark">✓</span><span class="name">${passed} ${LABELS.otherPassed}</span>`;
        list.appendChild(li);
      }

      const steer = (result.steering || []).slice(0, 3);
      $("response-steering-wrap").hidden = !steer.length;
      $("response-steering-label").textContent = LABELS.steering;
      $("response-steering").replaceChildren(
        ...steer.map((s) => {
          const li = document.createElement("li");
          li.textContent = s;
          return li;
        })
      );

      $("response-receipt").textContent = result.receipt_id
        ? `${LABELS.receipt} ${result.receipt_id.slice(0, 8)} · ${result.kid || ""} · ${result.receipt_verified ? LABELS.verified : LABELS.unverified}`
        : "";
      return [...steer, ...pols.map((p) => p.name)].join(" ").split(/\s+/).length;
    },
    hideResponse() {
      panel($("response"), false);
      document.body.classList.remove("answer");
    },

    // A glowing dot from one element or point to another along an arc.
    async blob(token, from, to, tone = "", dur = 0.9) {
      const a = centre(from);
      const b = centre(to);
      const lift = Math.min(160, Math.hypot(b.x - a.x, b.y - a.y) * 0.25);
      const layer = $("blobs");
      const head = document.createElement("div");
      head.className = `blob ${tone}`;
      const trail = [0.06, 0.12, 0.18].map(() => {
        const d = document.createElement("div");
        d.className = `blob trail ${tone}`;
        return d;
      });
      layer.append(...trail, head);
      const at = (k) => {
        const kk = Math.max(0, Math.min(1, k));
        return { x: a.x + (b.x - a.x) * kk, y: a.y + (b.y - a.y) * kk - Math.sin(kk * Math.PI) * lift };
      };
      const place = (el, p) => (el.style.transform = `translate(${p.x}px, ${p.y}px)`);
      try {
        await tween(token, dur, (k) => {
          place(head, at(k));
          trail.forEach((d, i) => place(d, at(k - [0.06, 0.12, 0.18][i])));
        }, ease.inOut);
      } finally {
        head.remove();
        trail.forEach((d) => d.remove());
      }
    },

    ticket({ qty, was = "", status = "", tone = "" }) {
      $("ticket-qty").textContent = qty;
      $("ticket-was").textContent = was;
      $("ticket-status").textContent = status;
      $("ticket").className = `panel ticket ${tone} ${$("ticket").classList.contains("on") ? "on" : ""}`;
      panel($("ticket"), true);
    },
    ticketCount(text) {
      $("ticket-count").textContent = text;
    },

    flash() {
      const el = $("flash");
      el.classList.remove("go");
      void el.offsetWidth;
      el.classList.add("go");
    },

    // Fades to black, runs fn (reset and cut the camera), fades back in.
    async fade(token, fn, label = "") {
      const veil = $("veil");
      $("veil-label").textContent = label;
      veil.classList.add("on");
      await until(token, (() => {
        let t = 0;
        return (real) => (t += real) > 0.45;
      })());
      await fn();
      await until(token, (() => {
        let t = 0;
        return (real) => (t += real) > (label ? 0.7 : 0.15);
      })());
      veil.classList.remove("on");
    },
  };
  return ui;
}
