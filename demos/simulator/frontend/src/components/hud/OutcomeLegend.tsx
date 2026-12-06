import { useSimulatorStore } from "../../state/useSimulatorStore";

export function OutcomeLegend() {
  const legendOpen = useSimulatorStore((s) => s.legendOpen);
  const setLegendOpen = useSimulatorStore((s) => s.setLegendOpen);

  if (!legendOpen) {
    return null;
  }

  return (
    <section className="glass-panel legend-card hud-interactive" aria-label="Governance outcome legend">
      <div className="rail-header">
        <span className="rail-title">Outcome Legend</span>
        <button type="button" className="icon-btn" onClick={() => setLegendOpen(false)}>
          Close
        </button>
      </div>
      <div className="sandbox-body">
        <div className="legend-row">
          <span className="pill mono pill-green">ALLOW</span>
          <span>Verified release with a locally checked Schema V5 Ed25519 receipt; controller executes.</span>
        </div>
        <div className="legend-row">
          <span className="pill mono pill-red">BLOCK</span>
          <span>Policy or physical-envelope violation stopped pre-execution; robot stays braked.</span>
        </div>
        <div className="legend-row">
          <span className="pill mono pill-amber">HOLD</span>
          <span>
            Fail-closed safety pause (missing/stale evidence, expired envelope, or required authority
            clearance). While ramen ai evaluates autonomously without runtime human-in-the-loop,
            robotics applications enforce operator or authority recovery on holds before resuming.
          </span>
        </div>
      </div>
    </section>
  );
}
