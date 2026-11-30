// DOM overlay: story card, planner request, policy verdict, work-order ticket, mode pill,
// transitions and the advance/autoplay controls.

import { clock, until } from "./anim.js";
import { LABELS } from "./cards.js";

const $ = (id) => document.getElementById(id);

function show(el, on) {
  el.classList.toggle("on", on);
}

export function createUI({ onJump, chapterTitles }) {
  const state = { advance: false, waiting: false, autoplay: false, readFor: 0 };

  // -- controls -----------------------------------------------------------------
  const dots = $("dots");
  const items = ["Intro", ...chapterTitles, "End"];
  items.forEach((title, i) => {
    const b = document.createElement("button");
    b.className = "dot";
    b.title = title;
    b.setAttribute("aria-label", title);
    b.addEventListener("click", () => onJump(i));
    dots.appendChild(b);
  });

  const advance = () => {
    if (state.waiting) state.advance = true;
    else clock.scale = 3; // fast-forward the running animation to the next card
  };
  $("next").addEventListener("click", advance);
  $("back").addEventListener("click", () => onJump(Math.max(0, ui.index - 1)));
  $("auto").addEventListener("click", () => ui.setAutoplay(!state.autoplay));
  $("stage").addEventListener("click", advance);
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
    } else if (/^[0-9]$/.test(e.key)) {
      onJump(Number(e.key));
    }
  });

  const ui = {
    index: 0,

    setChapter(i) {
      ui.index = i;
      [...dots.children].forEach((d, j) => {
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
      for (const id of ["card", "request", "verdict", "ticket", "mode"]) show($(id), false);
      document.body.classList.remove("danger", "ramen");
    },

    card({ kicker = "", title = "", body = "", incident = null, tone = "" }) {
      const el = $("card");
      el.className = `card ${tone}`;
      $("card-kicker").textContent = kicker;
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
      show($("request"), true);
    },
    hideRequest() {
      show($("request"), false);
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

    verdict({ policy, approved = false, caughtBy = "" }) {
      $("verdict-label").textContent = LABELS.policy;
      $("verdict-policy").textContent = policy;
      const chip = $("verdict-chip");
      chip.textContent = approved ? LABELS.approved : LABELS.blocked;
      chip.className = `chip ${approved ? "ok" : "stop"}`;
      $("verdict-by").textContent = caughtBy;
      show($("verdict"), true);
    },
    hideVerdict() {
      show($("verdict"), false);
    },

    ticket({ qty, was = "", status = "", tone = "" }) {
      $("ticket-qty").textContent = qty;
      $("ticket-was").textContent = was;
      $("ticket-status").textContent = status;
      $("ticket").className = `ticket ${tone}`;
      show($("ticket"), true);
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
