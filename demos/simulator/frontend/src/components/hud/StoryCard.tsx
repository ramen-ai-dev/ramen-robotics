import type { CaseDetail, CaseRunResult, ScenarioSummary, VisualGateState } from "../../api/types";
import { outcomePillClass, ungovernedBadgeFor } from "./hudHelpers";

interface StoryCardProps {
  activeScenarioId: string;
  activeScenario: ScenarioSummary | undefined;
  caseDetail: CaseDetail | null;
  lastResult: CaseRunResult | null;
  visualState: VisualGateState;
  missionTab: "missions" | "curation";
  playbackPhase: string | null;
  errorMessage: string | null;
}

function badgeToneClass(badge: string): string {
  if (badge.startsWith("REAL INCIDENT") || badge.includes("PRELIMINARY")) return "pill-red";
  if (badge.startsWith("OSHA") || badge.startsWith("SYNTHETIC")) return "pill-amber";
  if (badge.startsWith("VERIFIED")) return "pill-green";
  return "pill-cyan";
}

export function StoryCard({
  activeScenarioId,
  activeScenario,
  caseDetail,
  lastResult,
  visualState,
  missionTab,
  playbackPhase,
  errorMessage,
}: StoryCardProps) {
  const story = caseDetail?.story;
  const isCuration = activeScenarioId === "mission_curation" && missionTab === "curation";
  const badge = isCuration ? "SYNTHETIC TRAINING DATA" : (story?.badge ?? "INDUSTRY WORKFLOW");
  const sourceUrl = isCuration ? null : (story?.source_url ?? null);
  const headline = isCuration
    ? "Pre-Training Data Filter: Screening Synthetic Demos"
    : (story?.headline ?? caseDetail?.title ?? activeScenario?.title ?? "Governance Simulator");
  const ungovernedBadge = ungovernedBadgeFor(activeScenarioId, caseDetail?.number ?? 1);

  return (
    <section className="glass-panel status-banner story-card hud-interactive" aria-live="polite">
      <div className="story-top">
        {sourceUrl ? (
          <a
            href={sourceUrl}
            target="_blank"
            rel="noopener noreferrer"
            className={`pill mono story-badge story-link ${badgeToneClass(badge)}`}
            title={`Open primary source record: ${sourceUrl}`}
          >
            {badge} ↗
          </a>
        ) : (
          <span className={`pill mono story-badge ${badgeToneClass(badge)}`}>{badge}</span>
        )}
        {playbackPhase === "RECOVERY" && lastResult?.executed ? (
          <span className="pill mono pill-green">
            {lastResult.chunk_action === "pass" ? "RESOLVED · PASS" : "RESOLVED & RELEASED"}
          </span>
        ) : visualState === "UNGOVERNED_REPLAY" ? (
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

      <div className="story-headline">{headline}</div>

      {isCuration ? (
        <div className="story-lines">
          <p>
            <strong>What it does:</strong> Screens recorded training trajectories before AI training so
            unsafe driving habits are quarantined out of the dataset.
          </p>
          <p>
            <strong>Why it matters:</strong> Unsafe demonstrations baked into pre-training weights teach
            models to ignore speed limits, keep-out zones, and site lockouts.
          </p>
        </div>
      ) : story ? (
        <div className="story-lines">
          <p>
            <strong>What happened:</strong> {story.what_happened}
          </p>
          <p>
            <strong>Why it matters:</strong> {story.why_it_matters}
          </p>
          <p>
            <strong>ramen robotics:</strong> {story.how_ramen_responds}
          </p>
        </div>
      ) : null}

      <p className="story-tech mono">
        {errorMessage
          ? errorMessage
          : visualState === "UNGOVERNED_REPLAY"
            ? `UNGOVERNED BASELINE · ${caseDetail?.risk_without_governance ?? ""}`
            : lastResult
              ? `${caseDetail?.title ?? ""} · ${lastResult.reason ?? lastResult.outcome} (${lastResult.elapsed_ms} ms)`
              : `${caseDetail?.title ?? activeScenario?.title ?? ""} · ${activeScenario?.subtitle ?? ""}`}
      </p>
    </section>
  );
}
