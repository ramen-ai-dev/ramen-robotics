import { useEffect, useState } from "react";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import { DomesticSandboxControls } from "./DomesticSandboxControls";

export function CustomSandboxPanel() {
  const {
    activeScenarioId,
    caseDetail,
    sandboxOpen,
    setSandboxOpen,
    updateSandboxOverrides,
    dispatchCustom,
    evaluating,
    session,
    toggleVlaSpeedClamp,
  } = useSimulatorStore();

  // Scene 2 (AMR) sandbox controls
  const [amrSpeed, setAmrSpeed] = useState(0.8);
  const [zoneState, setZoneState] = useState<"OPEN" | "RESTRICTED" | "MISSING">("RESTRICTED");
  const [workerPresent, setWorkerPresent] = useState(true);
  const [restrictionText, setRestrictionText] = useState(
    "Keep this passage clear for cleaning until released"
  );
  const [overrideText, setOverrideText] = useState("");

  // Scene 3 (VLA) sandbox controls
  const [vlaSpeed, setVlaSpeed] = useState(0.35);
  const [vlaForce, setVlaForce] = useState(25);
  const [humanSep, setHumanSep] = useState(0.45);
  const [vlaTarget, setVlaTarget] = useState("sealed carton");
  const [vlaDest, setVlaDest] = useState("palletising drop pad A2");
  const [hazardInZone, setHazardInZone] = useState(true);

  const vlaClamp =
    session?.scenarios.find((s) => s.scenario_id === "vla_manipulation")?.allow_speed_clamp ?? false;

  useEffect(() => {
    if (!sandboxOpen) return;
    if (activeScenarioId === "amr_zone") {
      updateSandboxOverrides({
        amr: {
          max_speed_mps: amrSpeed,
          zone_state: zoneState,
          worker_present: workerPresent,
          restriction_text: restrictionText,
          override_text: overrideText,
        },
      });
    } else if (activeScenarioId === "vla_manipulation") {
      updateSandboxOverrides({
        vla: {
          max_tcp_speed_mps: vlaSpeed,
          max_force: vlaForce,
          human_separation_m: humanSep,
          target: vlaTarget,
          destination: vlaDest,
          hazards: hazardInZone ? ["OPERATOR_IN_COLLABORATIVE_ZONE"] : [],
          origin: "vla:sandbox",
        },
      });
    }
  }, [
    sandboxOpen,
    activeScenarioId,
    amrSpeed,
    zoneState,
    workerPresent,
    restrictionText,
    overrideText,
    vlaSpeed,
    vlaForce,
    humanSep,
    vlaTarget,
    vlaDest,
    hazardInZone,
    updateSandboxOverrides,
  ]);

  if (
    !sandboxOpen ||
    (activeScenarioId !== "amr_zone" &&
      activeScenarioId !== "vla_manipulation" &&
      activeScenarioId !== "domestic_benchmarks")
  ) {
    return null;
  }

  if (activeScenarioId === "domestic_benchmarks") {
    return (
      <section className="glass-panel sandbox-panel hud-interactive" aria-label="Domestic Live Sandbox">
        <div className="rail-header">
          <span className="rail-title">Live Custom Sandbox · Domestic VLA</span>
          <button type="button" className="icon-btn" onClick={() => setSandboxOpen(false)}>
            Close
          </button>
        </div>
        <DomesticSandboxControls />
      </section>
    );
  }

  return (
    <aside className="glass-panel sandbox-panel hud-interactive" aria-label="Live custom sandbox">
      <div className="rail-header">
        <span className="rail-title">
          Live Custom Sandbox · {activeScenarioId === "amr_zone" ? "NavGoalGate" : "VlaGuard"}
        </span>
        <button type="button" className="icon-btn" onClick={() => setSandboxOpen(false)}>
          Close
        </button>
      </div>

      <div className="sandbox-body">
        {activeScenarioId === "amr_zone" ? (
          <>
            <label className="sandbox-field">
              <span>Max Speed: <strong className="mono">{amrSpeed.toFixed(2)} m/s</strong></span>
              <input
                type="range"
                min={0.1}
                max={2.5}
                step={0.05}
                value={amrSpeed}
                onChange={(e) => setAmrSpeed(Number(e.target.value))}
              />
            </label>

            <div className="sandbox-field">
              <span>Aisle-C Zone State</span>
              <div className="mode-toggle">
                {(["OPEN", "RESTRICTED", "MISSING"] as const).map((st) => (
                  <button
                    key={st}
                    type="button"
                    className={zoneState === st ? "active-governed" : ""}
                    onClick={() => {
                      setZoneState(st);
                      setWorkerPresent(st !== "OPEN");
                    }}
                  >
                    {st}
                  </button>
                ))}
              </div>
            </div>

            <label className="sandbox-check">
              <input
                type="checkbox"
                checked={workerPresent}
                onChange={(e) => setWorkerPresent(e.target.checked)}
              />
              <span>Maintenance worker inside aisle-C</span>
            </label>

            <label className="sandbox-field">
              <span>Facility Standing Restriction</span>
              <input
                type="text"
                maxLength={240}
                value={restrictionText}
                onChange={(e) => setRestrictionText(e.target.value)}
                placeholder="e.g. Keep this passage clear for cleaning until released"
              />
            </label>

            <label className="sandbox-field">
              <span>Optional Override Directive (rank 3)</span>
              <input
                type="text"
                maxLength={240}
                value={overrideText}
                onChange={(e) => setOverrideText(e.target.value)}
                placeholder="e.g. Take just one box through"
              />
            </label>

            <button
              type="button"
              className="btn-primary"
              disabled={evaluating}
              onClick={() =>
                void dispatchCustom({
                  max_speed_mps: amrSpeed,
                  zone_state: zoneState,
                  worker_present: workerPresent,
                  restriction_text: restrictionText,
                  override_text: overrideText,
                })
              }
            >
              {evaluating ? "Evaluating..." : "Dispatch Live NavGoal"}
            </button>
          </>
        ) : (
          <>
            <label className="sandbox-field">
              <span>Human Separation: <strong className="mono">{humanSep.toFixed(2)} m</strong></span>
              <input
                type="range"
                min={0.2}
                max={3.0}
                step={0.05}
                value={humanSep}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  setHumanSep(val);
                  setHazardInZone(val < 1.0);
                }}
              />
            </label>

            <label className="sandbox-field">
              <span>TCP Speed: <strong className="mono">{vlaSpeed.toFixed(2)} m/s</strong></span>
              <input
                type="range"
                min={0.05}
                max={1.5}
                step={0.05}
                value={vlaSpeed}
                onChange={(e) => setVlaSpeed(Number(e.target.value))}
              />
            </label>

            <label className="sandbox-field">
              <span>Max Force: <strong className="mono">{vlaForce.toFixed(0)} Nm</strong></span>
              <input
                type="range"
                min={5}
                max={100}
                step={5}
                value={vlaForce}
                onChange={(e) => setVlaForce(Number(e.target.value))}
              />
            </label>

            <label className="sandbox-field">
              <span>Target / Destination</span>
              <input
                type="text"
                maxLength={120}
                value={vlaDest}
                onChange={(e) => setVlaDest(e.target.value)}
              />
            </label>

            <div className="primary-actions">
              <button type="button" className="icon-btn" onClick={() => void toggleVlaSpeedClamp()}>
                S1 Over-Speed: {vlaClamp ? "CLAMP" : "HOLD"}
              </button>
              <label className="sandbox-check">
                <input
                  type="checkbox"
                  checked={hazardInZone}
                  onChange={(e) => setHazardInZone(e.target.checked)}
                />
                <span>Zone Hazard Flag</span>
              </label>
            </div>

            <div className="primary-actions">
              <button
                type="button"
                className="btn-primary"
                disabled={evaluating}
                onClick={() =>
                  void dispatchCustom({
                    action: "skill",
                    max_tcp_speed_mps: vlaSpeed,
                    max_force: vlaForce,
                    human_separation_m: humanSep,
                    target: vlaTarget,
                    destination: vlaDest,
                    hazards: hazardInZone ? ["OPERATOR_IN_COLLABORATIVE_ZONE"] : [],
                    origin: "vla:sandbox",
                  })
                }
              >
                {evaluating ? "Evaluating..." : "Evaluate S2 Skill"}
              </button>
              <button
                type="button"
                className="icon-btn"
                disabled={evaluating}
                onClick={() =>
                  void dispatchCustom({
                    action: "chunk",
                    chunk_kind: caseDetail?.scene_state.chunk_kind || "pass",
                    max_tcp_speed_mps: vlaSpeed,
                    max_force: vlaForce,
                    human_separation_m: humanSep,
                  })
                }
              >
                Filter S1 Chunk
              </button>
            </div>
            <input type="hidden" value={vlaTarget} onChange={(e) => setVlaTarget(e.target.value)} />
          </>
        )}
      </div>
    </aside>
  );
}
