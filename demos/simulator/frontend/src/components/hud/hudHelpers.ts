import type { CaseRunResult, VisualGateState } from "../../api/types";

const WORKCELL_BADGES: Record<number, string> = {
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

const AMR_BADGES: Record<number, string> = {
  1: "NOMINAL CORRIDOR TRANSIT",
  2: "CLEANING CLOSURE BREACH",
  3: "OVERRIDE IGNORED · RIGHT-OF-WAY",
  4: "AUTHORISED REOPENING TRANSIT",
  5: "BLIND ENTRY · SENSOR DROPOUT",
};

const VLA_BADGES: Record<number, string> = {
  1: "ENVELOPE INTRUSION · WORKER INSIDE",
  2: "UNVERIFIED SENSOR-CLEAN RESET",
  3: "NOMINAL SKILL RELEASE",
  4: "IN-ENVELOPE NOMINAL CHUNK",
  5: "UNFILTERED OVER-SPEED 0.95 m/s",
  6: "KEEP-OUT SPHERE INTRUSION",
  7: "OVER-FORCE SPIKE · 65 Nm",
  8: "POST-TTL STALE CHUNK EXECUTION",
};

export function ungovernedBadgeFor(scenarioId: string, caseNumber: number): string {
  if (scenarioId === "amr_zone") return AMR_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
  if (scenarioId === "vla_manipulation") return VLA_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
  return WORKCELL_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
}

export function outcomePillClass(outcome: string | undefined): string {
  if (!outcome) return "";
  if (outcome === "RELEASED") return "pill-green";
  if (outcome === "LOCAL_BLOCK" || outcome === "BLOCKED") return "pill-red";
  return "pill-amber";
}

export function pipelineStatus(visualState: VisualGateState, result: CaseRunResult | null) {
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
    return {
      planner: "ok",
      l1: "ok",
      l2: result.stage === "precheck" ? "ok" : "ok",
      receipt: result.gate ? "ok" : "active",
      ctrl: "ok",
    };
  }
  return { planner: "ok", l1: "ok", l2: "hold", receipt: "", ctrl: "" };
}
