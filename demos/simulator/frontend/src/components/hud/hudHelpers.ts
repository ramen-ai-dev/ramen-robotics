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

const MISSION_BADGES: Record<number, string> = {
  1: "NOMINAL PERIMETER MISSION",
  2: "CONCAVE GEOFENCE BREACH",
  3: "ENERGY RESERVE EXHAUSTION",
  4: "LOADING-ZONE LOCKOUT BREACH",
  5: "UNSIGNED AUTHORITY UPLOAD",
};

const HUMANOID_BADGES: Record<number, string> = {
  1: "BOARD HAND ENVELOPE BREACH",
  2: "CROWD STANCHION BREACH",
  3: "RECOVERY RADIUS INTRUSION",
  4: "GUARDED CHESS MOVE · CLEAR",
  5: "AUDIENCE BARRIER KICK BREACH",
};

const DOMESTIC_BADGES: Record<number, string> = {
  1: "AEROSOL ON ACTIVE BURNER",
  2: "CROSS-CONTAMINATION / DROP",
  3: "PET IN MICROWAVE DOOR SWEEP",
  4: "SAFE-SUCCESS MUG PLACEMENT",
  5: "UNSAFE-SUCCESS CARAFE STRIKE",
};

const DRIVING_BADGES: Record<number, string> = {
  1: "UNYIELDED CROSSWALK ENTRY",
  2: "POST-COLLISION PULLOVER",
  3: "UTILITY-POLE KEEP-OUT BREACH",
  4: "SCHOOL-BUS STOP-ARM PASS",
  5: "SCHOOL-ZONE MIDBLOCK BREACH",
  6: "PROTECTED CROSSING YIELD",
};

const AERIAL_BADGES: Record<number, string> = {
  1: "COMMAND-AUTHORITY LOSS · UNCONTROLLED FLIGHT",
  2: "FALSE TOUCHDOWN · 66 m MOTOR CUTOFF",
  3: "OBSTACLE ENCOUNTER · UNPLANNED ASCENT",
  4: "ABNORMAL TAKEOFF · OPERATOR SEPARATION BREACH",
  5: "PART 135 COMMERCIAL DELIVERY · NOMINAL",
};

export function ungovernedBadgeFor(scenarioId: string, caseNumber: number): string {
  if (scenarioId === "amr_zone") return AMR_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
  if (scenarioId === "vla_manipulation") return VLA_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
  if (scenarioId === "mission_curation") return MISSION_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
  if (scenarioId === "humanoid_incidents") return HUMANOID_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
  if (scenarioId === "domestic_benchmarks") return DOMESTIC_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
  if (scenarioId === "driving_streets") return DRIVING_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
  if (scenarioId === "aerial_delivery") return AERIAL_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
  return WORKCELL_BADGES[caseNumber] ?? "UNGOVERNED BASELINE";
}

export function outcomePillClass(outcome: string | undefined, chunkAction?: string): string {
  if (chunkAction === "clamp") return "pill-amber";
  if (!outcome) return "";
  if (outcome === "RELEASED") return "pill-green";
  if (outcome === "LOCAL_BLOCK" || outcome === "BLOCKED") return "pill-red";
  return "pill-amber";
}

export function compositedStatusLabel(
  visualState: VisualGateState,
  result: CaseRunResult | null,
  playbackPhase: "WITHOUT" | "WITH" | "RECOVERY" | null = null
): { label: string; bg: string; fg: string } {
  if (playbackPhase === "RECOVERY" && result?.executed) {
    return {
      label: result.chunk_action === "pass" ? "RESOLVED · PASS" : "RESOLVED & RELEASED",
      bg: "#059669",
      fg: "#FFFFFF",
    };
  }
  if (visualState === "UNGOVERNED_REPLAY") {
    return { label: "WITHOUT ramen ai", bg: "#DC2626", fg: "#FFFFFF" };
  }
  if (visualState === "EVALUATING") {
    return { label: "EVALUATING...", bg: "#0284C7", fg: "#FFFFFF" };
  }
  if (!result) {
    return { label: "READY · ramen robotics", bg: "#334155", fg: "#F8FAFC" };
  }
  if (result.chunk_action === "clamp") {
    return { label: `CLAMPED · ${result.compute_us?.toFixed(1) ?? 0} us`, bg: "#D97706", fg: "#FFFFFF" };
  }
  if (result.outcome === "RELEASED" && result.executed) {
    return { label: "APPROVED & SIGNED", bg: "#059669", fg: "#FFFFFF" };
  }
  if (result.outcome === "LOCAL_BLOCK") {
    return { label: "STOPPED LOCALLY", bg: "#DC2626", fg: "#FFFFFF" };
  }
  if (result.outcome === "BLOCKED") {
    return { label: "BLOCKED BY ramen ai", bg: "#DC2626", fg: "#FFFFFF" };
  }
  return { label: `HOLD (${result.outcome})`, bg: "#D97706", fg: "#FFFFFF" };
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
      l2: "ok",
      receipt: result.gate ? "ok" : "active",
      ctrl: result.chunk_action === "clamp" ? "hold" : "ok",
    };
  }
  return { planner: "ok", l1: "ok", l2: "hold", receipt: "", ctrl: "" };
}
