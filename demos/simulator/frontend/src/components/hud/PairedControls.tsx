import { useCallback, useRef, useState } from "react";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import { useCompositedRecorder } from "./ClipRecorder";

type PendingAction = "autoplay" | "record_pair" | "record_full" | null;

const VLA_CHUNK_IDS = new Set(["case-4", "case-5", "case-6", "case-7", "case-8"]);

function needsEnvelopePreMint(scenarioId: string, caseId: string): boolean {
  if (scenarioId === "vla_manipulation") return VLA_CHUNK_IDS.has(caseId);
  if (scenarioId === "humanoid_incidents") return caseId === "case-5";
  if (scenarioId === "domestic_benchmarks") return caseId === "case-5";
  return false;
}

function waitMs(ms: number, signal: { cancelled: boolean }): Promise<boolean> {
  return new Promise((resolve) => {
    const step = 100;
    let elapsed = 0;
    const tick = () => {
      if (signal.cancelled) {
        resolve(false);
        return;
      }
      if (elapsed >= ms) {
        resolve(true);
        return;
      }
      elapsed += step;
      window.setTimeout(tick, step);
    };
    window.setTimeout(tick, step);
  });
}

/**
 * 3-Beat Closed-Loop Autoplay & Smart Video Recording across all 4 scenarios:
 * Beat 1: Without Governance (~3.5 s) -> Beat 2: With ramen robotics real gate (~3.5 s)
 * -> optional Beat 3: Resolve & Re-Dispatch verified recovery (~3.0 s).
 * In Scene 3, automatically re-mints the case-3 SkillEnvelope before each System 1 chunk
 * so Cases 05–07 each demonstrate their exact specific violation rather than NO_ENVELOPE.
 */
export function PairedControls() {
  const session = useSimulatorStore((s) => s.session);
  const activeScenarioId = useSimulatorStore((s) => s.activeScenarioId);
  const activeCaseId = useSimulatorStore((s) => s.activeCaseId);
  const { recording, startRecording, stopRecording } = useCompositedRecorder();

  const [running, setRunning] = useState(false);
  const [statusLabel, setStatusLabel] = useState<string | null>(null);
  const [includeRecovery, setIncludeRecovery] = useState(true);
  const [menuOpen, setMenuOpen] = useState(false);
  const [trialConfirm, setTrialConfirm] = useState<PendingAction>(null);
  const cancelRef = useRef<{ cancelled: boolean }>({ cancelled: false });

  const activeScenario = session?.scenarios.find((s) => s.scenario_id === activeScenarioId);
  const allCases = activeScenario?.cases ?? [];

  const estimateLiveCalls = useCallback(
    (targetCases: string[]) => {
      let calls = 0;
      for (const cid of targetCases) {
        const item = allCases.find((c) => c.case_id === cid);
        if (!item) continue;
        if (needsEnvelopePreMint(activeScenarioId, cid)) {
          // May auto-re-mint 60 s envelope before System 1 chunk case.
          calls += 1;
        }
        if (item.live) calls += 1;
        if (includeRecovery && item.recoverable !== false && item.expected !== "RELEASED") {
          calls += 1;
        }
      }
      return calls;
    },
    [activeScenarioId, allCases, includeRecovery]
  );

  const stopAll = useCallback(() => {
    cancelRef.current.cancelled = true;
    stopRecording();
    useSimulatorStore.getState().setPlaybackPhase(null);
    setRunning(false);
    setStatusLabel(null);
    setTrialConfirm(null);
  }, [stopRecording]);

  const executeSequence = useCallback(
    async (caseIds: string[], withRecording: boolean, tag: string) => {
      const signal = { cancelled: false };
      cancelRef.current = signal;
      setRunning(true);
      setTrialConfirm(null);
      if (withRecording) {
        startRecording(tag);
      }

      try {
        for (let i = 0; i < caseIds.length; i += 1) {
          const cid = caseIds[i];
          if (signal.cancelled) break;

          // Ensure a fresh 60 s SkillEnvelope before System 1 chunk cases (Scenes 3, 5, 6)
          // so each case demonstrates its exact specific violation rather than NO_ENVELOPE.
          const currentState = useSimulatorStore.getState();
          if (needsEnvelopePreMint(currentState.activeScenarioId, cid)) {
            const sc = currentState.session?.scenarios.find(
              (s) => s.scenario_id === currentState.activeScenarioId
            );
            if (!sc?.envelope || sc.envelope.expired) {
              setStatusLabel(`${i + 1}/${caseIds.length} · Refreshing 60 s Envelope`);
              if (currentState.activeScenarioId === "humanoid_incidents") {
                await currentState.dispatchCustom({ action: "mint_humanoid_envelope", from_case: cid });
              } else {
                const mintCase = currentState.activeScenarioId === "domestic_benchmarks" ? "case-4" : "case-3";
                await currentState.selectCase(mintCase);
                await useSimulatorStore.getState().dispatchActiveCase();
              }
              if (signal.cancelled) break;
            }
          }

          // Beat 1: Without Governance
          useSimulatorStore.getState().setPlaybackPhase("WITHOUT");
          setStatusLabel(`${i + 1}/${caseIds.length} · Without ramen ai`);
          await useSimulatorStore.getState().selectCase(cid);
          useSimulatorStore.getState().setViewMode("ungoverned");
          if (!(await waitMs(3500, signal))) break;

          // Transition
          setStatusLabel(`${i + 1}/${caseIds.length} · Transition`);
          useSimulatorStore.getState().setViewMode("governed");
          if (!(await waitMs(400, signal))) break;

          // Beat 2: With ramen robotics (real gate arrest or release)
          useSimulatorStore.getState().setPlaybackPhase("WITH");
          setStatusLabel(`${i + 1}/${caseIds.length} · With ramen robotics`);
          const result = await useSimulatorStore.getState().dispatchActiveCase();
          if (!(await waitMs(3500, signal))) break;

          // Beat 3: Optional Resolve & Re-Dispatch ONLY on cases with an exact compliant recovery variant
          const caseRecoverable = useSimulatorStore.getState().caseDetail?.recoverable !== false;
          const recoverable =
            includeRecovery &&
            caseRecoverable &&
            result !== null &&
            !result.executed &&
            result.outcome !== "HOLD_UNAVAILABLE" &&
            result.outcome !== "HOLD_TRIAL_LIMIT";
          if (recoverable && !signal.cancelled) {
            setStatusLabel(`${i + 1}/${caseIds.length} · Resolve & Re-Dispatch`);
            useSimulatorStore.getState().setPlaybackPhase("RECOVERY");
            await useSimulatorStore.getState().resolveAndRedispatch();
            if (!(await waitMs(3000, signal))) break;
          }
        }
      } finally {
        useSimulatorStore.getState().setPlaybackPhase(null);
        if (withRecording) {
          stopRecording();
        }
        setRunning(false);
        setStatusLabel(null);
      }
    },
    [includeRecovery, startRecording, stopRecording]
  );

  const requestAction = (kind: Exclude<PendingAction, null>) => {
    const targetCases = kind === "record_pair" ? [activeCaseId] : allCases.map((c) => c.case_id);
    const liveCount = estimateLiveCalls(targetCases);
    if (session?.mode === "trial" && liveCount > 0 && trialConfirm !== kind) {
      setTrialConfirm(kind);
      return;
    }
    const tag = `${activeScenarioId}-${kind === "record_pair" ? activeCaseId : "full"}`;
    void executeSequence(targetCases, kind !== "autoplay", tag);
  };

  if (running) {
    return (
      <div className="paired-controls">
        <span className="pill mono pill-cyan">{statusLabel ?? "Running..."}</span>
        <button type="button" className="icon-btn recording" onClick={stopAll}>
          {recording ? "Stop & Save Clip" : "Stop Autoplay"}
        </button>
      </div>
    );
  }

  return (
    <div className="paired-controls">
      {trialConfirm ? (
        <div className="paired-confirm">
          <span className="mono">
            Uses ≤{estimateLiveCalls(trialConfirm === "record_pair" ? [activeCaseId] : allCases.map((c) => c.case_id))}{" "}
            trial calls{includeRecovery ? " (incl. Recovery Beat)" : ""}. Proceed?
          </span>
          <button type="button" className="icon-btn pill-cyan" onClick={() => requestAction(trialConfirm)}>
            Confirm
          </button>
          <button type="button" className="icon-btn" onClick={() => setTrialConfirm(null)}>
            Cancel
          </button>
        </div>
      ) : (
        <>
          <button
            type="button"
            className="icon-btn"
            onClick={() => {
              setMenuOpen(false);
              requestAction("autoplay");
            }}
            title="Autoplay every sub-scenario: Without ramen ai -> With ramen robotics -> Recovery"
          >
            Autoplay
          </button>
          <div className="scenario-picker">
            <button
              type="button"
              className={`icon-btn ${menuOpen ? "pill-cyan" : ""}`}
              onClick={() => setMenuOpen((v) => !v)}
              title="Record composited WebM clip or toggle Beat 3 Recovery"
            >
              Record ▾
            </button>
            {menuOpen && (
              <div className="glass-panel picker-menu" style={{ width: 220, right: 0, left: "auto" }}>
                <label className="recovery-toggle">
                  <input
                    type="checkbox"
                    checked={includeRecovery}
                    onChange={(e) => setIncludeRecovery(e.target.checked)}
                  />
                  <span>Include Recovery Beat</span>
                </label>
                <button
                  type="button"
                  className="picker-option"
                  onClick={() => {
                    setMenuOpen(false);
                    requestAction("record_pair");
                  }}
                >
                  <span className="picker-opt-title">Record Pair</span>
                  <span className="picker-opt-sub">Current case Without → With → Recovery</span>
                </button>
                <button
                  type="button"
                  className="picker-option"
                  onClick={() => {
                    setMenuOpen(false);
                    requestAction("record_full");
                  }}
                >
                  <span className="picker-opt-title">Record Full Scenario</span>
                  <span className="picker-opt-sub">All cases in active scenario</span>
                </button>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
