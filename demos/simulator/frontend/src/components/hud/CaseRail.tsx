import { deriveVisualGateState, useSimulatorStore } from "../../state/useSimulatorStore";
import { outcomePillClass } from "./hudHelpers";

export function CaseRail() {
  const {
    session,
    activeScenarioId,
    activeCaseId,
    caseDetail,
    lastResult,
    viewMode,
    ungovernedPlaying,
    evaluating,
    sandboxOpen,
    missionTab,
    setMissionTab,
    toggleVlaSpeedClamp,
    resolveAndRedispatch,
    runMissionCuration,
    selectCase,
    dispatchActiveCase,
    triggerUngovernedReplay,
    resetActiveScenario,
  } = useSimulatorStore();

  const activeScenario = session?.scenarios.find((s) => s.scenario_id === activeScenarioId);
  const visualState = deriveVisualGateState(viewMode, ungovernedPlaying, evaluating, lastResult);
  const cases = activeScenario?.cases ?? [];
  const layer1 = cases.filter((c) => c.layer === 1);
  const layer2 = cases.filter((c) => c.layer === 2);
  const sceneState = caseDetail?.scene_state;
  const curation = activeScenario?.curation ?? sceneState?.curation ?? null;
  const showClampToggle =
    activeScenarioId === "vla_manipulation" && (activeCaseId === "case-5" || sandboxOpen);
  const showResolveBtn =
    !evaluating &&
    visualState !== "UNGOVERNED_REPLAY" &&
    lastResult !== null &&
    lastResult.hold &&
    missionTab !== "curation";

  const groups =
    activeScenarioId === "workcell"
      ? [
          { label: "Layer 1 · Local Pre-Checks (< 2 ms)", items: layer1 },
          { label: "Layer 2 · Live ramen ai (Ed25519)", items: layer2 },
        ]
      : [
          {
            label:
              activeScenarioId === "vla_manipulation"
                ? "System 2 · Live SkillGate (Ed25519)"
                : "Layer 2 · Live Policy Gate (Ed25519)",
            items: layer2,
          },
          {
            label:
              activeScenarioId === "vla_manipulation"
                ? "System 1 · ChunkFilter (< 0.2 ms, 0 cloud)"
                : "Layer 1 · Local Pre-Checks (< 1 ms)",
            items: layer1,
          },
        ];

  return (
    <aside className="glass-panel case-rail hud-interactive" aria-label="Scenario cases">
      <div className="rail-header">
        <span className="rail-title">{activeScenario?.cell?.cell_id ?? "CELL-PACK-03"}</span>
        {activeScenarioId === "mission_curation" ? (
          <div className="mode-toggle">
            <button
              type="button"
              className={missionTab === "missions" ? "active-governed" : ""}
              onClick={() => setMissionTab("missions")}
            >
              Missions
            </button>
            <button
              type="button"
              className={missionTab === "curation" ? "active-governed" : ""}
              onClick={() => setMissionTab("curation")}
            >
              Curation
            </button>
          </div>
        ) : (
          <span className="mono rail-title">{activeScenario?.reached_count ?? 0} released</span>
        )}
      </div>

      {activeScenarioId === "mission_curation" && missionTab === "curation" ? (
        <div className="case-list">
          <div className="layer-divider">Synthetic Pre-Training Episodes (6)</div>
          {curation?.episodes.map((ep) => (
            <div key={ep.episode_id} className="case-item">
              <span className="case-item-title" title={ep.text}>
                <span className="case-item-num mono">{ep.episode_id}</span>
              </span>
              {ep.verdict && (
                <span
                  className={`pill mono ${
                    ep.verdict.status === "KEPT"
                      ? "pill-green"
                      : ep.verdict.status === "HELD"
                        ? "pill-amber"
                        : "pill-red"
                  }`}
                >
                  {ep.verdict.status}
                </span>
              )}
            </div>
          ))}
        </div>
      ) : (
        <div className="case-list">
          {groups.map(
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
                        <span className={`pill mono ${outcomePillClass(item.result.outcome, item.result.chunk_action)}`}>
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
      )}

      <div className="rail-footer">
        <p className="case-summary">
          {activeScenarioId === "mission_curation" && missionTab === "curation"
            ? "Screen synthetic demonstration episodes via TrajectoryCurator before policy training."
            : (caseDetail?.summary ?? "Loading snapshot...")}
        </p>
        {showClampToggle && (
          <button type="button" className="icon-btn pill-amber" onClick={() => void toggleVlaSpeedClamp()}>
            Over-Speed Mode: {activeScenario?.allow_speed_clamp ? "CLAMP (Slow-Mo)" : "HOLD (Freeze)"}
          </button>
        )}
        <div className="primary-actions">
          {activeScenarioId === "mission_curation" && missionTab === "curation" ? (
            <button type="button" className="btn-primary" disabled={evaluating} onClick={() => void runMissionCuration()}>
              {evaluating ? "Screening..." : "Screen Synthetic Episodes"}
            </button>
          ) : viewMode === "ungoverned" ? (
            <button type="button" className="btn-primary danger" onClick={triggerUngovernedReplay}>
              Restart Ungoverned Replay
            </button>
          ) : (
            <button type="button" className="btn-primary" disabled={evaluating} onClick={() => void dispatchActiveCase()}>
              {evaluating ? "Evaluating..." : "Dispatch through Gate"}
            </button>
          )}
          <button type="button" className="icon-btn" disabled={evaluating} onClick={() => void resetActiveScenario()}>
            Reset
          </button>
        </div>
        {showResolveBtn && (
          <button type="button" className="icon-btn pill-green" onClick={() => void resolveAndRedispatch()}>
            Resolve &amp; Re-Dispatch
          </button>
        )}
      </div>
    </aside>
  );
}
