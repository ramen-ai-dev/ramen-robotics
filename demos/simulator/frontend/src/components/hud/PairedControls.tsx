import { useCallback, useRef, useState } from "react";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import { useCompositedRecorder } from "./ClipRecorder";

type PendingAction = "autoplay" | "record_pair" | "record_full" | null;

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
 * Smart Paired Autoplay & Smart Paired Video Recording across all 4 scenarios:
 * plays Without ramen ai (~3.5 s) -> brief transition -> real With ramen robotics dispatch (~3.5 s).
 * In --trial mode, prompts before spending daily trial calls.
 */
export function PairedControls() {
  const session = useSimulatorStore((s) => s.session);
  const activeScenarioId = useSimulatorStore((s) => s.activeScenarioId);
  const activeCaseId = useSimulatorStore((s) => s.activeCaseId);
  const { recording, startRecording, stopRecording } = useCompositedRecorder();

  const [running, setRunning] = useState(false);
  const [statusLabel, setStatusLabel] = useState<string | null>(null);
  const [trialConfirm, setTrialConfirm] = useState<PendingAction>(null);
  const cancelRef = useRef<{ cancelled: boolean }>({ cancelled: false });

  const activeScenario = session?.scenarios.find((s) => s.scenario_id === activeScenarioId);
  const allCases = activeScenario?.cases ?? [];

  const stopAll = useCallback(() => {
    cancelRef.current.cancelled = true;
    stopRecording();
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

          const store = useSimulatorStore.getState();
          setStatusLabel(`${i + 1}/${caseIds.length} · Without ramen ai`);
          await store.selectCase(cid);
          useSimulatorStore.getState().setViewMode("ungoverned");
          if (!(await waitMs(3500, signal))) break;

          setStatusLabel(`${i + 1}/${caseIds.length} · Transition`);
          useSimulatorStore.getState().setViewMode("governed");
          if (!(await waitMs(400, signal))) break;

          setStatusLabel(`${i + 1}/${caseIds.length} · With ramen robotics`);
          await useSimulatorStore.getState().dispatchActiveCase();
          if (!(await waitMs(3500, signal))) break;
        }
      } finally {
        if (withRecording) {
          stopRecording();
        }
        setRunning(false);
        setStatusLabel(null);
      }
    },
    [startRecording, stopRecording]
  );

  const requestAction = (kind: Exclude<PendingAction, null>) => {
    const targetCases = kind === "record_pair" ? [activeCaseId] : allCases.map((c) => c.case_id);
    const liveCount = allCases.filter((c) => targetCases.includes(c.case_id) && c.live).length;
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
            Uses trial quota ({trialConfirm === "record_pair" ? "≤1" : allCases.filter((c) => c.live).length} live). Proceed?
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
            onClick={() => requestAction("autoplay")}
            title="Autoplay every sub-scenario: Without ramen ai -> With ramen robotics"
          >
            Autoplay Scenario
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => requestAction("record_pair")}
            title="Record ~8 s composited WebM of current case Without -> With pair"
          >
            Record Pair
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => requestAction("record_full")}
            title="Record composited WebM of full scenario sequence"
          >
            Record Full
          </button>
        </>
      )}
    </div>
  );
}
