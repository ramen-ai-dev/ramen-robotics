import { useCallback, useRef, useState } from "react";
import { deriveVisualGateState, useSimulatorStore } from "../../state/useSimulatorStore";
import { compositedStatusLabel } from "./hudHelpers";

/**
 * 2D-composited WebM MediaRecorder capturing the live WebGL viewport plus a self-explanatory
 * plain-English headline, evidentiary grounding badge, and live WITHOUT / BLOCKED / HOLD /
 * RESOLVED & RELEASED status pill. Saves strictly via browser Downloads (outside git).
 */
export function useCompositedRecorder() {
  const [recording, setRecording] = useState(false);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const rafRef = useRef<number | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  const stopRecording = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      recorderRef.current.stop();
    }
    setRecording(false);
  }, []);

  const startRecording = useCallback((filenameTag: string): boolean => {
    const webglCanvas = document.querySelector<HTMLCanvasElement>(".canvas-layer canvas");
    if (!webglCanvas || typeof MediaRecorder === "undefined") {
      return false;
    }
    const width = Math.max(960, webglCanvas.width);
    const height = Math.max(540, webglCanvas.height);
    const comp = document.createElement("canvas");
    comp.width = width;
    comp.height = height;
    const ctx = comp.getContext("2d");
    if (!ctx) return false;

    const drawFrame = () => {
      const state = useSimulatorStore.getState();
      const scenario = state.session?.scenarios.find((s) => s.scenario_id === state.activeScenarioId);
      const visualState = deriveVisualGateState(
        state.viewMode,
        state.ungovernedPlaying,
        state.evaluating,
        state.lastResult
      );
      const pill = compositedStatusLabel(visualState, state.lastResult, state.playbackPhase);
      const story = state.caseDetail?.story;
      const isCuration = state.activeScenarioId === "mission_curation" && state.missionTab === "curation";
      const badge = isCuration ? "SYNTHETIC TRAINING DATA" : (story?.badge ?? "INDUSTRY WORKFLOW");
      const headline = isCuration
        ? "Pre-Training Data Filter: Screening Synthetic Demos"
        : (story?.headline ?? state.caseDetail?.title ?? state.activeCaseId);

      ctx.drawImage(webglCanvas, 0, 0, width, height);

      // 2-line composited executive banner for standalone clip sharing with zero voiceover.
      const barH = Math.round(height * 0.115);
      ctx.fillStyle = "rgba(15, 23, 42, 0.90)";
      ctx.fillRect(0, 0, width, barH);

      // Right-edge status pill.
      const pillFont = Math.max(14, Math.round(barH * 0.25));
      ctx.font = `700 ${pillFont}px ui-monospace, SFMono-Regular, Menlo, monospace`;
      const textW = ctx.measureText(pill.label).width;
      const padX = 16;
      const pillW = textW + padX * 2;
      const pillH = Math.round(barH * 0.52);
      const pillX = width - pillW - 18;
      const pillY = (barH - pillH) / 2;
      ctx.fillStyle = pill.bg;
      ctx.fillRect(pillX, pillY, pillW, pillH);
      ctx.fillStyle = pill.fg;
      ctx.textBaseline = "middle";
      ctx.fillText(pill.label, pillX + padX, barH / 2);

      // Top line: plain-English headline.
      const maxTitleW = Math.max(200, pillX - 36);
      const titleFont = Math.max(15, Math.round(barH * 0.27));
      ctx.font = `700 ${titleFont}px -apple-system, BlinkMacSystemFont, Inter, sans-serif`;
      ctx.fillStyle = "#F8FAFC";
      const heading = `ramen robotics · ${scenario?.title ?? state.activeScenarioId} — ${headline}`;
      ctx.fillText(heading, 20, Math.round(barH * 0.34), maxTitleW);

      // Second line: truthful evidentiary grounding badge.
      const subFont = Math.max(11, Math.round(barH * 0.19));
      ctx.font = `600 ${subFont}px ui-monospace, SFMono-Regular, Menlo, monospace`;
      ctx.fillStyle = badge.startsWith("REAL INCIDENT") ? "#FCA5A5" : "#93C5FD";
      ctx.fillText(badge, 20, Math.round(barH * 0.72), maxTitleW);

      rafRef.current = requestAnimationFrame(drawFrame);
    };

    drawFrame();

    const stream = comp.captureStream(30);
    const mimeType = MediaRecorder.isTypeSupported("video/webm;codecs=vp9")
      ? "video/webm;codecs=vp9"
      : "video/webm";
    const recorder = new MediaRecorder(stream, { mimeType });
    chunksRef.current = [];
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunksRef.current.push(event.data);
    };
    recorder.onstop = () => {
      const blob = new Blob(chunksRef.current, { type: "video/webm" });
      const url = URL.createObjectURL(blob);
      const stamp = new Date().toISOString().replace(/[:.]/g, "-");
      const link = document.createElement("a");
      link.href = url;
      link.download = `ramen-robotics-${filenameTag}-${stamp}.webm`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      stream.getTracks().forEach((track) => track.stop());
    };

    recorderRef.current = recorder;
    recorder.start();
    setRecording(true);
    return true;
  }, []);

  return { recording, startRecording, stopRecording };
}

export function ClipRecorder({ scenarioId }: { scenarioId: string }) {
  const { recording, startRecording, stopRecording } = useCompositedRecorder();
  return (
    <button
      type="button"
      className={`icon-btn ${recording ? "recording" : ""}`}
      onClick={() => (recording ? stopRecording() : startRecording(scenarioId))}
      title="Record composited WebM clip directly to your local Downloads folder"
    >
      {recording ? "Stop Clip" : "Manual Clip"}
    </button>
  );
}
