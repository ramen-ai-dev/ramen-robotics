import { deriveVisualGateState, useSimulatorStore } from "../../state/useSimulatorStore";
import { AuditDrawer } from "./AuditDrawer";
import { CaseRail } from "./CaseRail";
import { CustomSandboxPanel } from "./CustomSandboxPanel";
import { OutcomeLegend } from "./OutcomeLegend";
import { PairedControls } from "./PairedControls";
import { outcomePillClass, pipelineStatus, ungovernedBadgeFor } from "./hudHelpers";

export function GovernanceHUD() {
  const {
    theme,
    toggleTheme,
    session,
    activeScenarioId,
    caseDetail,
    lastResult,
    audit,
    receipts,
    viewMode,
    ungovernedPlaying,
    evaluating,
    sandboxOpen,
    setSandboxOpen,
    legendOpen,
    setLegendOpen,
    errorMessage,
    selectScenario,
    setViewMode,
    setDrawerOpen,
    requestCameraReset,
  } = useSimulatorStore();

  const activeScenario = session?.scenarios.find((s) => s.scenario_id === activeScenarioId);
  const visualState = deriveVisualGateState(viewMode, ungovernedPlaying, evaluating, lastResult);
  const pipe = pipelineStatus(visualState, lastResult);
  const sceneState = caseDetail?.scene_state;
  const recentAudit = (audit?.entries ?? []).slice(-4).reverse();
  const ungovernedBadge = ungovernedBadgeFor(activeScenarioId, caseDetail?.number ?? 1);
  const activeEnvelope = lastResult?.envelope ?? activeScenario?.envelope ?? null;

  return (
    <div className="hud-layer">
      <header className="glass-panel top-bar hud-interactive">
        <div className="brand-group">
          <div className="brand-mark">
            <span className="brand-dot" />
            <span>ramen robotics</span>
          </div>
          <nav className="scenario-tabs" aria-label="Scenarios">
            {session?.scenarios.map((scenario, idx) => (
              <button
                key={scenario.scenario_id}
                type="button"
                disabled={!scenario.implemented}
                className={`tab-btn ${scenario.scenario_id === activeScenarioId ? "active" : ""}`}
                onClick={() => void selectScenario(scenario.scenario_id)}
                title={scenario.subtitle}
              >
                0{idx + 1} {scenario.title}
              </button>
            ))}
          </nav>
        </div>

        <div className="mode-toggle" role="group" aria-label="Governance comparison toggle">
          <button
            type="button"
            disabled={evaluating}
            className={viewMode === "ungoverned" ? "active-ungoverned" : ""}
            onClick={() => setViewMode("ungoverned")}
          >
            Without Governance
          </button>
          <button
            type="button"
            disabled={evaluating}
            className={viewMode === "governed" ? "active-governed" : ""}
            onClick={() => setViewMode("governed")}
          >
            With ramen robotics
          </button>
        </div>

        <div className="top-actions">
          <span className={`pill mono ${session?.mode === "keyed" ? "pill-green" : "pill-cyan"}`}>
            {session?.mode_label ?? "LOCAL"}
            {session?.mode === "trial" && typeof session.quota.remaining === "number"
              ? ` · ${session.quota.remaining}/${session.quota.limit}`
              : ""}
          </span>
          <PairedControls />
          {activeScenario?.supports_custom && (
            <button
              type="button"
              className={`icon-btn ${sandboxOpen ? "pill-cyan" : ""}`}
              onClick={() => setSandboxOpen(!sandboxOpen)}
            >
              Live Sandbox
            </button>
          )}
          <button
            type="button"
            className={`icon-btn ${legendOpen ? "pill-cyan" : ""}`}
            onClick={() => setLegendOpen(!legendOpen)}
          >
            Legend
          </button>
          <button type="button" className="icon-btn" onClick={toggleTheme}>
            {theme === "light" ? "Dark" : "Light"}
          </button>
          <button type="button" className="icon-btn" onClick={requestCameraReset}>
            Reset View
          </button>
          <button type="button" className="icon-btn" onClick={() => setDrawerOpen(true, "receipts")}>
            Audit ({audit?.entries.length ?? 0})
          </button>
        </div>
      </header>

      <div className="middle-row">
        <CaseRail />

        <div className="right-stack">
          <section className="glass-panel status-banner hud-interactive" aria-live="polite">
            <div className="status-headline">
              <span>{caseDetail?.title ?? activeScenario?.title ?? "Governance Simulator"}</span>
              {visualState === "UNGOVERNED_REPLAY" ? (
                <span className="pill mono pill-red">{ungovernedBadge}</span>
              ) : lastResult ? (
                <span className={`pill mono ${outcomePillClass(lastResult.outcome, lastResult.chunk_action)}`}>
                  {lastResult.chunk_action === "clamp"
                    ? `CLAMPED · ${lastResult.compute_us?.toFixed(1) ?? 0} us`
                    : lastResult.chunk_action
                      ? `${lastResult.chunk_action.toUpperCase()} · ${lastResult.compute_us?.toFixed(1) ?? 0} us`
                      : lastResult.action
                        ? `${lastResult.action} (${lastResult.outcome})`
                        : lastResult.outcome}
                </span>
              ) : (
                <span className="pill pill-cyan">READY</span>
              )}
            </div>
            <p className="status-detail">
              {errorMessage
                ? errorMessage
                : visualState === "UNGOVERNED_REPLAY"
                  ? `UNGOVERNED BASELINE — NO GATE: ${caseDetail?.risk_without_governance ?? ""}`
                  : lastResult
                    ? `${lastResult.reason ?? lastResult.outcome} (${lastResult.elapsed_ms} ms)`
                    : (activeScenario?.subtitle ?? "Dispatch through real ramen robotics governance gate.")}
            </p>
          </section>
          <OutcomeLegend />
          <CustomSandboxPanel />
        </div>
      </div>

      <footer className="bottom-row">
        <div className="glass-panel telemetry-panel hud-interactive">
          <div className="pipeline-strip mono">
            <span className={`pipe-node ${pipe.planner}`}>Planner</span>
            <span className="pipe-arrow">-&gt;</span>
            <span className={`pipe-node ${pipe.l1}`}>Layer 1 Local</span>
            <span className="pipe-arrow">-&gt;</span>
            <span className={`pipe-node ${pipe.l2}`}>Layer 2 ramen ai</span>
            <span className="pipe-arrow">-&gt;</span>
            <span className={`pipe-node ${pipe.receipt}`}>Ed25519 V5</span>
            <span className="pipe-arrow">-&gt;</span>
            <span className={`pipe-node ${pipe.ctrl}`}>Controller</span>
          </div>

          <div className="telemetry-grid mono">
            <div className="metric">
              <span className="metric-label">Platform</span>
              <span className="metric-value">{sceneState?.robot_id ?? activeScenario?.cell?.robot_id ?? "—"}</span>
            </div>
            <div className="metric">
              <span className="metric-label">Speed</span>
              <span className="metric-value">{(sceneState?.commanded_velocity_mps ?? 0).toFixed(2)} m/s</span>
            </div>
            {activeScenarioId === "mission_curation" ? (
              <div className="metric">
                <span className="metric-label">Energy Reserve</span>
                <span className="metric-value">
                  {(sceneState?.energy_available_wh ?? 500) - (sceneState?.energy_required_wh ?? 200)} / {sceneState?.energy_reserve_wh ?? 100} Wh
                </span>
              </div>
            ) : activeScenarioId === "amr_zone" ? (
              <div className="metric">
                <span className="metric-label">Aisle-C</span>
                <span className="metric-value">{sceneState?.zone_state ?? "OPEN"}</span>
              </div>
            ) : (
              <div className="metric">
                <span className="metric-label">Human Sep</span>
                <span className="metric-value">{(sceneState?.nearest_human_m ?? 0).toFixed(2)} m</span>
              </div>
            )}
            {activeScenarioId === "vla_manipulation" ? (
              <div className="metric">
                <span className="metric-label">S1 Compute / TTL</span>
                <span className="metric-value">
                  {lastResult?.compute_us !== undefined
                    ? `${lastResult.compute_us.toFixed(1)} us`
                    : activeEnvelope
                      ? `TTL ${activeEnvelope.remaining_ttl_s}s`
                      : "NO ENVELOPE"}
                </span>
              </div>
            ) : (
              <div className="metric">
                <span className="metric-label">Module</span>
                <span className="metric-value">{activeScenario?.module.split(".").pop() ?? "gate"}</span>
              </div>
            )}
            <div className="metric">
              <span className="metric-label">State</span>
              <span className="metric-value">
                {lastResult?.chunk_action === "clamp"
                  ? "CLAMPED"
                  : visualState === "RELEASED"
                    ? "EXECUTING"
                    : visualState === "UNGOVERNED_REPLAY"
                      ? "UNGOVERNED"
                      : "BRAKED"}
              </span>
            </div>
          </div>
        </div>

        <div className="glass-panel audit-feed hud-interactive">
          <div className="status-headline">
            <span className="rail-title">Audit Feed</span>
            <span className="mono rail-title">{receipts?.receipts.length ?? 0} V5 receipts</span>
          </div>
          {recentAudit.length === 0 ? (
            <p className="case-summary">No dispatches yet in this session.</p>
          ) : (
            recentAudit.map((entry) => (
              <button
                key={entry.tool_call_id}
                type="button"
                className="audit-feed-row mono"
                onClick={() => setDrawerOpen(true, entry.receipt_id ? "receipts" : "journal")}
              >
                <span>#{entry.seq} {entry.request_kind}</span>
                <span className={`pill ${outcomePillClass(entry.outcome)}`}>{entry.outcome}</span>
              </button>
            ))
          )}
        </div>
      </footer>

      <AuditDrawer />
    </div>
  );
}
