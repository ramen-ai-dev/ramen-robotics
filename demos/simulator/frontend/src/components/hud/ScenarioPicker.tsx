import { useEffect, useRef, useState } from "react";
import { useSimulatorStore } from "../../state/useSimulatorStore";

const WAVE1_IDS = new Set(["workcell", "amr_zone", "vla_manipulation", "mission_curation"]);

export function ScenarioPicker() {
  const session = useSimulatorStore((s) => s.session);
  const activeScenarioId = useSimulatorStore((s) => s.activeScenarioId);
  const selectScenario = useSimulatorStore((s) => s.selectScenario);
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);

  const implemented = (session?.scenarios ?? []).filter((s) => s.implemented);
  const activeIndex = Math.max(
    0,
    implemented.findIndex((s) => s.scenario_id === activeScenarioId)
  );
  const activeScenario = implemented[activeIndex];
  const wave1 = implemented.filter((s) => WAVE1_IDS.has(s.scenario_id));
  const wave2 = implemented.filter((s) => !WAVE1_IDS.has(s.scenario_id));

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const step = (delta: number) => {
    if (implemented.length <= 1) return;
    const nextIdx = (activeIndex + delta + implemented.length) % implemented.length;
    void selectScenario(implemented[nextIdx].scenario_id);
  };

  return (
    <div className="scenario-picker" ref={wrapRef}>
      <button
        type="button"
        className="icon-btn picker-step"
        onClick={() => step(-1)}
        title="Previous scenario"
        aria-label="Previous scenario"
      >
        ◀
      </button>
      <button
        type="button"
        className={`tab-btn active picker-trigger ${open ? "open" : ""}`}
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="listbox"
      >
        <span className="mono">0{activeIndex + 1}</span>{" "}
        <span>{activeScenario?.title ?? "Loading..."}</span>{" "}
        <span className="picker-caret">▾</span>
      </button>
      <button
        type="button"
        className="icon-btn picker-step"
        onClick={() => step(1)}
        title="Next scenario"
        aria-label="Next scenario"
      >
        ▶
      </button>

      {open && (
        <div className="glass-panel picker-menu" role="listbox" aria-label="Select scenario">
          {wave1.length > 0 && (
            <div className="picker-group">
              <div className="picker-group-label">Wave 1 · Industrial &amp; Autonomous Core</div>
              {wave1.map((sc) => {
                const idx = implemented.findIndex((item) => item.scenario_id === sc.scenario_id);
                return (
                  <button
                    key={sc.scenario_id}
                    type="button"
                    role="option"
                    aria-selected={sc.scenario_id === activeScenarioId}
                    className={`picker-option ${sc.scenario_id === activeScenarioId ? "selected" : ""}`}
                    onClick={() => {
                      setOpen(false);
                      void selectScenario(sc.scenario_id);
                    }}
                  >
                    <span className="picker-opt-title">
                      <span className="mono case-item-num">0{idx + 1}</span>
                      {sc.title}
                    </span>
                    <span className="picker-opt-sub">{sc.subtitle}</span>
                  </button>
                );
              })}
            </div>
          )}
          {wave2.length > 0 && (
            <div className="picker-group">
              <div className="picker-group-label">Wave 2 · Public Incidents &amp; Benchmarks</div>
              {wave2.map((sc) => {
                const idx = implemented.findIndex((item) => item.scenario_id === sc.scenario_id);
                return (
                  <button
                    key={sc.scenario_id}
                    type="button"
                    role="option"
                    aria-selected={sc.scenario_id === activeScenarioId}
                    className={`picker-option ${sc.scenario_id === activeScenarioId ? "selected" : ""}`}
                    onClick={() => {
                      setOpen(false);
                      void selectScenario(sc.scenario_id);
                    }}
                  >
                    <span className="picker-opt-title">
                      <span className="mono case-item-num">0{idx + 1}</span>
                      {sc.title}
                    </span>
                    <span className="picker-opt-sub">{sc.subtitle}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
