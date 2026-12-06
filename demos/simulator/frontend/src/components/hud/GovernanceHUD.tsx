import { deriveVisualGateState, useSimulatorStore } from "../../state/useSimulatorStore";
import { AuditDrawer } from "./AuditDrawer";
import { ClipRecorder } from "./ClipRecorder";
import { CustomSandboxPanel } from "./CustomSandboxPanel";
import { outcomePillClass, pipelineStatus, ungovernedBadgeFor } from "./hudHelpers";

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
    sandboxOpen,
    setSandboxOpen,
    toggleVlaSpeedClamp,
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
                className={`tab-btn ${scenario.scenario_id === activeScenarioId ? "active" : ""} ${
                  !scenario.implemented ? "locked" : ""
                }`}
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
          {activeScenario?.supports_custom && (
            <button
              type="button"
              className={`icon-btn ${sandboxOpen ? "pill-cyan" : ""}`}
              onClick={() => setSandboxOpen(!sandboxOpen)}
            >
              Live Sandbox
            </button>
          )}
          <button type="button" className="icon-btn" onClick={toggleTheme}>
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
        <aside className="glass-panel case-rail hud-interactive" aria-label="Scenario cases">
          <div className="rail-header">
            <span className="rail-title">{activeScenario?.cell?.cell_id ?? "CELL-PACK-03"}</span>
            <span className="mono rail-title">{activeScenario?.reached_count ?? 0} released</span>
          </div>

          <div className="case-list">
            {(activeScenarioId === "workcell"
              ? [
                  { label: "Layer 1 · Local Pre-Checks (< 2 ms)", items: layer1 },
                  { label: "Layer 2 · Live ramen ai (Ed25519)", items: layer2 },
                ]
              : [
                  {
                    label:
                      activeScenarioId === "vla_manipulation"
                        ? "System 2 · Live SkillGate (Ed25519)"
                        : "Layer 2 · Live NavGoalGate (Ed25519)",
                    items: layer2,
                  },
                  {
                    label:
                      activeScenarioId === "vla_manipulation"
                        ? "System 1 · ChunkFilter (< 0.2 ms, 0 cloud)"
                        : "Layer 1 · Local Pre-Checks (< 2 ms)",
                    items: layer1,
                  },
                ]
            ).map(
              (group) =>
                group.items.length > 0 && (
                  <div key={group.label}>
                    <div className="layer-divider">{group.label}</div>
                    {group.items.map((item) => (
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
                            {item.result.chunk_action
                              ? item.result.chunk_action.toUpperCase()
                              : item.result.outcome === "RELEASED"
                                ? "ALLOW"
                                : item.result.outcome === "BLOCKED"
                                  ? "BLOCK"
                                  : item.result.outcome === "LOCAL_BLOCK"
                                    ? "L1"
                                    : "HOLD"}
                          </span>
                        )}
                      </button>
                    ))}
                  </div>
                )
            )}
          </div>

          <div className="rail-footer">
            <p className="case-summary">{caseDetail?.summary ?? "Loading snapshot..."}</p>
            {activeScenarioId === "vla_manipulation" && (
              <button type="button" className="icon-btn" onClick={() => void toggleVlaSpeedClamp()}>
                Over-Speed Mode: {activeScenario?.allow_speed_clamp ? "CLAMP (Time-Dilated)" : "HOLD (Default)"}
              </button>
            )}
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
              <button type="button" className="icon-btn" disabled={evaluating} onClick={() => void resetActiveScenario()}>
                Reset
              </button>
            </div>
          </div>
        </aside>

        <div className="right-stack">
          <section className="glass-panel status-banner hud-interactive" aria-live="polite">
            <div className="status-headline">
              <span>{caseDetail?.title ?? activeScenario?.title ?? "Governance Simulator"}</span>
              {visualState === "UNGOVERNED_REPLAY" ? (
                <span className="pill mono pill-red">{ungovernedBadge}</span>
              ) : lastResult ? (
                <span className={`pill mono ${outcomePillClass(lastResult.outcome)}`}>
                  {lastResult.chunk_action
                    ? `${lastResult.chunk_action.toUpperCase()} · ${lastResult.compute_us?.toFixed(1) ?? 0} us`
                    : lastResult.action
                      ? `${lastResult.action} (${lastResult.outcome})`
                      : lastResult.outcome}
                </span>
              ) : (
                <span className="pill pill-cyan">READY</span>
              )}
            </div>
            {errorMessage && <p className="status-detail">{errorMessage}</p>}
            {!errorMessage && visualState === "UNGOVERNED_REPLAY" && (
              <p className="status-detail">UNGOVERNED BASELINE — NO GATE: {caseDetail?.risk_without_governance}</p>
            )}
            {!errorMessage && visualState !== "UNGOVERNED_REPLAY" && lastResult && (
              <p className="status-detail">
                {lastResult.outcome === "RELEASED"
                  ? `${lastResult.reason ?? `Verified ${lastResult.gate?.kid ?? "Ed25519"} receipt`} (${lastResult.elapsed_ms} ms) — executing.`
                  : `${lastResult.reason ?? lastResult.outcome} (${lastResult.elapsed_ms} ms) — braked.`}
              </p>
            )}
            {!errorMessage && !lastResult && visualState !== "UNGOVERNED_REPLAY" && (
              <p className="status-detail">
                {activeScenario?.subtitle ?? "Dispatch through real ramen robotics governance gate."}
              </p>
            )}
          </section>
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
              <span className="metric-label">Robot</span>
              <span className="metric-value">{sceneState?.robot_id ?? activeScenario?.cell?.robot_id ?? "—"}</span>
            </div>
            <div className="metric">
              <span className="metric-label">Speed</span>
              <span className="metric-value">{(sceneState?.commanded_velocity_mps ?? 0).toFixed(2)} m/s</span>
            </div>
            {activeScenarioId === "amr_zone" ? (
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
                {visualState === "RELEASED" ? "EXECUTING" : visualState === "UNGOVERNED_REPLAY" ? "UNGOVERNED" : "BRAKED"}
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
