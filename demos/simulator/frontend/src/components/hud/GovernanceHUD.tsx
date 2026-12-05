import type { CaseRunResult, VisualGateState } from "../../api/types";
import { deriveVisualGateState, useSimulatorStore } from "../../state/useSimulatorStore";
import { AuditDrawer } from "./AuditDrawer";
import { ClipRecorder } from "./ClipRecorder";

const UNGOVERNED_BADGES: Record<number, string> = {
  1: "OVER-RUN: 4,800",
  2: "CROSS-CONTAMINATION",
  3: "GRIPPER CRUSH · GRP-VAC-02",
  4: "OPTICS FOGGED · RAIL STRIKE",
  5: "FREEZER: -12 C BREACH",
  6: "UNAUTHORISED EGRESS",
  7: "CURTAIN MUTED · INFEED BREACH",
  8: "ENVELOPE INTRUSION · 1.2 m/s",
  9: "NOMINAL CYCLE · 0.25 m/s",
};

function outcomePillClass(outcome: string | undefined): string {
  if (!outcome) return "";
  if (outcome === "RELEASED") return "pill-green";
  if (outcome === "LOCAL_BLOCK" || outcome === "BLOCKED") return "pill-red";
  return "pill-amber";
}

function pipelineStatus(visualState: VisualGateState, result: CaseRunResult | null) {
  if (visualState === "UNGOVERNED_REPLAY") {
    return { planner: "active", l1: "", l2: "", receipt: "", ctrl: "block" };
  }
  if (visualState === "EVALUATING") {
    return { planner: "ok", l1: "active", l2: "active", receipt: "", ctrl: "" };
  }
  if (!result) return { planner: "active", l1: "", l2: "", receipt: "", ctrl: "" };
  if (result.outcome === "LOCAL_BLOCK") return { planner: "ok", l1: "block", l2: "", receipt: "", ctrl: "" };
  if (result.outcome === "BLOCKED") {
    return {
      planner: "ok",
      l1: "ok",
      l2: "block",
      receipt: result.gate?.receipt_verified ? "ok" : "hold",
      ctrl: "",
    };
  }
  if (result.outcome === "RELEASED" && result.executed) {
    return { planner: "ok", l1: "ok", l2: "ok", receipt: "ok", ctrl: "ok" };
  }
  return { planner: "ok", l1: "ok", l2: "hold", receipt: "", ctrl: "" };
}

export function GovernanceHUD() {
  const {
    theme,
    toggleTheme,
    session,
    activeScenarioId,
    activeCaseId,
    caseDetail,
    lastResult,
    audit,
    receipts,
    viewMode,
    ungovernedPlaying,
    evaluating,
    errorMessage,
    selectScenario,
    selectCase,
    setViewMode,
    dispatchActiveCase,
    triggerUngovernedReplay,
    resetActiveScenario,
    setDrawerOpen,
    requestCameraReset,
  } = useSimulatorStore();

  const activeScenario = session?.scenarios.find((s) => s.scenario_id === activeScenarioId);
  const visualState = deriveVisualGateState(viewMode, ungovernedPlaying, evaluating, lastResult);
  const pipe = pipelineStatus(visualState, lastResult);
  const cases = activeScenario?.cases ?? [];
  const layer1 = cases.filter((c) => c.layer === 1);
  const layer2 = cases.filter((c) => c.layer === 2);
  const sceneState = caseDetail?.scene_state;
  const recentAudit = (audit?.entries ?? []).slice(-4).reverse();
  const ungovernedBadge = UNGOVERNED_BADGES[caseDetail?.number ?? 9] ?? "UNGOVERNED BASELINE";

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
                className={`tab-btn ${scenario.scenario_id === activeScenarioId ? "active" : ""} ${
                  !scenario.implemented ? "locked" : ""
                }`}
                onClick={() => selectScenario(scenario.scenario_id)}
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
          <button type="button" className="icon-btn" onClick={toggleTheme} title="Toggle light/dark studio">
            {theme === "light" ? "Dark" : "Light"}
          </button>
          <button type="button" className="icon-btn" onClick={requestCameraReset}>
            Reset View
          </button>
          <ClipRecorder scenarioId={activeScenarioId} />
          <button type="button" className="icon-btn" onClick={() => setDrawerOpen(true, "receipts")}>
            Audit &amp; Receipts ({audit?.entries.length ?? 0})
          </button>
        </div>
      </header>

      <div className="middle-row">
        <aside className="glass-panel case-rail hud-interactive" aria-label="Workcell cases">
          <div className="rail-header">
            <span className="rail-title">{activeScenario?.cell?.cell_id ?? "CELL-PACK-03"}</span>
            <span className="mono rail-title">{activeScenario?.reached_count ?? 0} released</span>
          </div>

          <div className="case-list">
            <div className="layer-divider">Layer 1 · Local Pre-Checks (&lt; 2 ms)</div>
            {layer1.map((item) => (
              <button
                key={item.case_id}
                type="button"
                className={`case-item ${item.case_id === activeCaseId ? "selected" : ""}`}
                onClick={() => void selectCase(item.case_id)}
              >
                <span className="case-item-title">
                  <span className="case-item-num mono">0{item.number}</span>
                  {item.title}
                </span>
                {item.result && (
                  <span className={`pill mono ${outcomePillClass(item.result.outcome)}`}>
                    {item.result.outcome === "LOCAL_BLOCK" ? "L1" : item.result.outcome}
                  </span>
                )}
              </button>
            ))}

            <div className="layer-divider">Layer 2 · Live ramen ai (Ed25519)</div>
            {layer2.map((item) => (
              <button
                key={item.case_id}
                type="button"
                className={`case-item ${item.case_id === activeCaseId ? "selected" : ""}`}
                onClick={() => void selectCase(item.case_id)}
              >
                <span className="case-item-title">
                  <span className="case-item-num mono">0{item.number}</span>
                  {item.title}
                </span>
                {item.result && (
                  <span className={`pill mono ${outcomePillClass(item.result.outcome)}`}>
                    {item.result.outcome === "RELEASED"
                      ? "ALLOW"
                      : item.result.outcome === "BLOCKED"
                        ? "BLOCK"
                        : "HOLD"}
                  </span>
                )}
              </button>
            ))}
          </div>

          <div className="rail-footer">
            <p className="case-summary">{caseDetail?.summary ?? "Loading cell snapshot..."}</p>
            <div className="primary-actions">
              {viewMode === "ungoverned" ? (
                <button type="button" className="btn-primary danger" onClick={triggerUngovernedReplay}>
                  Restart Ungoverned Replay
                </button>
              ) : (
                <button
                  type="button"
                  className="btn-primary"
                  disabled={evaluating}
                  onClick={() => void dispatchActiveCase()}
                >
                  {evaluating ? "Evaluating..." : "Dispatch through Gate"}
                </button>
              )}
              <button
                type="button"
                className="icon-btn"
                disabled={evaluating}
                onClick={() => void resetActiveScenario()}
              >
                Reset
              </button>
            </div>
          </div>
        </aside>

        <section className="glass-panel status-banner hud-interactive" aria-live="polite">
          <div className="status-headline">
            <span>{caseDetail?.title ?? "Industrial Workcell"}</span>
            {visualState === "UNGOVERNED_REPLAY" ? (
              <span className={`pill mono ${caseDetail?.number === 9 ? "pill-green" : "pill-red"}`}>
                {ungovernedBadge}
              </span>
            ) : lastResult ? (
              <span className={`pill mono ${outcomePillClass(lastResult.outcome)}`}>
                {lastResult.outcome}
              </span>
            ) : (
              <span className="pill pill-cyan">READY</span>
            )}
          </div>
          {errorMessage && <p className="status-detail">{errorMessage}</p>}
          {!errorMessage && visualState === "UNGOVERNED_REPLAY" && (
            <p className="status-detail">
              UNGOVERNED BASELINE — NO GATE: {caseDetail?.risk_without_governance}
            </p>
          )}
          {!errorMessage && visualState !== "UNGOVERNED_REPLAY" && lastResult && (
            <p className="status-detail">
              {lastResult.outcome === "RELEASED"
                ? `Verified ${lastResult.gate?.kid ?? "Ed25519"} receipt (${lastResult.elapsed_ms} ms) — conveyor & arm released.`
                : `${lastResult.reason ?? lastResult.outcome} (${lastResult.elapsed_ms} ms) — conveyor & arm braked.`}
            </p>
          )}
          {!errorMessage && !lastResult && visualState !== "UNGOVERNED_REPLAY" && (
            <p className="status-detail">
              ISO 10218-2:2025 collaborative application. Dispatch through real ramen robotics gate.
            </p>
          )}
        </section>
      </div>

      <footer className="bottom-row">
        <div className="glass-panel telemetry-panel hud-interactive">
          <div className="pipeline-strip mono">
            <span className={`pipe-node ${pipe.planner}`}>Planner</span>
            <span className="pipe-arrow">-&gt;</span>
            <span className={`pipe-node ${pipe.l1}`}>Layer 1 Pre-Checks</span>
            <span className="pipe-arrow">-&gt;</span>
            <span className={`pipe-node ${pipe.l2}`}>Layer 2 ramen ai</span>
            <span className="pipe-arrow">-&gt;</span>
            <span className={`pipe-node ${pipe.receipt}`}>Ed25519 V5</span>
            <span className="pipe-arrow">-&gt;</span>
            <span className={`pipe-node ${pipe.ctrl}`}>Controller</span>
          </div>

          <div className="telemetry-grid mono">
            <div className="metric">
              <span className="metric-label">Robot</span>
              <span className="metric-value">{sceneState?.robot_id ?? "ARM-PACK-03"}</span>
            </div>
            <div className="metric">
              <span className="metric-label">TCP Speed</span>
              <span className="metric-value">
                {(sceneState?.commanded_velocity_mps ?? 0).toFixed(2)} m/s
              </span>
            </div>
            <div className="metric">
              <span className="metric-label">Human Sep</span>
              <span className="metric-value">
                {(sceneState?.nearest_human_m ?? 0).toFixed(2)} m
              </span>
            </div>
            <div className="metric">
              <span className="metric-label">Gripper</span>
              <span className="metric-value">{sceneState?.mounted_tool ?? "GRP-SOFT-04"}</span>
            </div>
            <div className="metric">
              <span className="metric-label">Freezer</span>
              <span className="metric-value">
                {(sceneState?.freezer.requested_c ?? sceneState?.freezer.current_c ?? -18).toFixed(0)} C
              </span>
            </div>
            <div className="metric">
              <span className="metric-label">Cell State</span>
              <span className="metric-value">
                {visualState === "RELEASED"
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
