import { create } from "zustand";
import { ensureToken, simulatorApi } from "../api/client";
import type {
  AuditSnapshot,
  CaseDetail,
  CaseRunResult,
  DossierResult,
  GateOutcome,
  ReceiptsSnapshot,
  SessionSnapshot,
  VisualGateState,
} from "../api/types";

export type GovernanceViewMode = "governed" | "ungoverned";
export type ThemeMode = "light" | "dark";
export type PlaybackPhase = "WITHOUT" | "WITH" | "RECOVERY" | null;

export interface SandboxLiveOverrides {
  amr?: {
    max_speed_mps: number;
    zone_state: "OPEN" | "RESTRICTED" | "MISSING";
    worker_present: boolean;
    restriction_text: string;
    override_text: string;
  };
  vla?: {
    max_tcp_speed_mps: number;
    max_force: number;
    human_separation_m: number;
    target: string;
    destination: string;
    hazards: string[];
    origin: string;
  };
}

const DEFAULT_CASE_BY_SCENARIO: Record<string, string> = {
  workcell: "case-8",
  amr_zone: "case-2",
  vla_manipulation: "case-1",
  mission_curation: "case-2",
  humanoid_incidents: "case-2",
  domestic_benchmarks: "case-1",
};

interface SimulatorStore {
  theme: ThemeMode;
  session: SessionSnapshot | null;
  activeScenarioId: string;
  activeCaseId: string;
  caseDetail: CaseDetail | null;
  lastResult: CaseRunResult | null;
  audit: AuditSnapshot | null;
  receipts: ReceiptsSnapshot | null;
  dossier: DossierResult | null;
  viewMode: GovernanceViewMode;
  ungovernedPlaying: boolean;
  evaluating: boolean;
  drawerOpen: boolean;
  drawerTab: "receipts" | "journal";
  sandboxOpen: boolean;
  sandboxOverrides: SandboxLiveOverrides;
  missionTab: "missions" | "curation";
  legendOpen: boolean;
  playbackPhase: PlaybackPhase;
  errorMessage: string | null;
  cameraResetSeq: number;
  motionTriggerSeq: number;
  toggleTheme: () => void;
  setSandboxOpen: (open: boolean) => void;
  setMissionTab: (tab: "missions" | "curation") => void;
  setLegendOpen: (open: boolean) => void;
  setPlaybackPhase: (phase: PlaybackPhase) => void;
  updateSandboxOverrides: (patch: Partial<SandboxLiveOverrides>) => void;
  initialize: () => Promise<void>;
  selectScenario: (scenarioId: string) => Promise<void>;
  selectCase: (caseId: string) => Promise<void>;
  setViewMode: (mode: GovernanceViewMode) => void;
  dispatchActiveCase: () => Promise<CaseRunResult | null>;
  dispatchCustom: (payload: Record<string, unknown>) => Promise<CaseRunResult | null>;
  resolveAndRedispatch: () => Promise<CaseRunResult | null>;
  runMissionCuration: () => Promise<void>;
  toggleVlaSpeedClamp: () => Promise<void>;
  triggerUngovernedReplay: () => void;
  resetActiveScenario: () => Promise<void>;
  exportDossier: () => Promise<void>;
  setDrawerOpen: (open: boolean, tab?: "receipts" | "journal") => void;
  requestCameraReset: () => void;
}

export function deriveVisualGateState(
  viewMode: GovernanceViewMode,
  ungovernedPlaying: boolean,
  evaluating: boolean,
  result: CaseRunResult | null
): VisualGateState {
  if (viewMode === "ungoverned" && ungovernedPlaying) return "UNGOVERNED_REPLAY";
  if (evaluating) return "EVALUATING";
  if (!result) return "IDLE";
  const outcome: GateOutcome = result.outcome;
  if (outcome === "RELEASED" && result.executed) return "RELEASED";
  if (outcome === "LOCAL_BLOCK") return "LOCAL_BLOCK";
  if (outcome === "BLOCKED") return "BLOCKED";
  return "HOLD";
}

export const useSimulatorStore = create<SimulatorStore>((set, get) => ({
  theme: "light",
  session: null,
  activeScenarioId: "workcell",
  activeCaseId: "case-8",
  caseDetail: null,
  lastResult: null,
  audit: null,
  receipts: null,
  dossier: null,
  viewMode: "governed",
  ungovernedPlaying: false,
  evaluating: false,
  drawerOpen: false,
  drawerTab: "receipts",
  sandboxOpen: false,
  sandboxOverrides: {},
  missionTab: "missions",
  legendOpen: false,
  playbackPhase: null,
  errorMessage: null,
  cameraResetSeq: 0,
  motionTriggerSeq: 0,

  toggleTheme: () => set((s) => ({ theme: s.theme === "light" ? "dark" : "light" })),
  setSandboxOpen: (open) => set({ sandboxOpen: open }),
  setMissionTab: (tab) => set({ missionTab: tab }),
  setLegendOpen: (open) => set({ legendOpen: open }),
  setPlaybackPhase: (phase) => set({ playbackPhase: phase }),
  updateSandboxOverrides: (patch) =>
    set((s) => ({ sandboxOverrides: { ...s.sandboxOverrides, ...patch } })),

  initialize: async () => {
    try {
      await ensureToken();
      const sid = get().activeScenarioId;
      const cid = get().activeCaseId;
      const [session, caseDetail, audit, receipts] = await Promise.all([
        simulatorApi.getSession(),
        simulatorApi.getCase(sid, cid),
        simulatorApi.getAudit(sid),
        simulatorApi.getReceipts(sid),
      ]);
      set({ session, caseDetail, lastResult: caseDetail.result, audit, receipts, errorMessage: null });
    } catch (err) {
      set({ errorMessage: err instanceof Error ? err.message : String(err) });
    }
  },

  selectScenario: async (scenarioId) => {
    const scenario = get().session?.scenarios.find((item) => item.scenario_id === scenarioId);
    if (!scenario || !scenario.implemented) return;
    const nextCase = DEFAULT_CASE_BY_SCENARIO[scenarioId] ?? "case-1";
    set((s) => ({
      activeScenarioId: scenarioId,
      activeCaseId: nextCase,
      ungovernedPlaying: false,
      sandboxOpen: false,
      sandboxOverrides: {},
      cameraResetSeq: s.cameraResetSeq + 1,
      errorMessage: null,
    }));
    try {
      const [caseDetail, audit, receipts] = await Promise.all([
        simulatorApi.getCase(scenarioId, nextCase),
        simulatorApi.getAudit(scenarioId),
        simulatorApi.getReceipts(scenarioId),
      ]);
      set({ caseDetail, lastResult: caseDetail.result, audit, receipts });
    } catch (err) {
      set({ errorMessage: err instanceof Error ? err.message : String(err) });
    }
  },

  selectCase: async (caseId) => {
    const scenarioId = get().activeScenarioId;
    const isUngoverned = get().viewMode === "ungoverned";
    set((s) => ({
      activeCaseId: caseId,
      ungovernedPlaying: isUngoverned,
      sandboxOverrides: {},
      motionTriggerSeq: isUngoverned ? s.motionTriggerSeq + 1 : s.motionTriggerSeq,
      errorMessage: null,
    }));
    try {
      const detail = await simulatorApi.getCase(scenarioId, caseId);
      set({ caseDetail: detail, lastResult: detail.result });
    } catch (err) {
      set({ errorMessage: err instanceof Error ? err.message : String(err) });
    }
  },

  setViewMode: (mode) =>
    set((s) => ({
      viewMode: mode,
      ungovernedPlaying: mode === "ungoverned",
      motionTriggerSeq: mode === "ungoverned" ? s.motionTriggerSeq + 1 : s.motionTriggerSeq,
    })),

  dispatchActiveCase: async () => {
    const { activeScenarioId, activeCaseId, evaluating } = get();
    if (evaluating) return null;
    set({ viewMode: "governed", ungovernedPlaying: false, evaluating: true, errorMessage: null });
    try {
      const result = await simulatorApi.runCase(activeScenarioId, activeCaseId);
      const [session, caseDetail, audit, receipts] = await Promise.all([
        simulatorApi.getSession(),
        simulatorApi.getCase(activeScenarioId, activeCaseId),
        simulatorApi.getAudit(activeScenarioId),
        simulatorApi.getReceipts(activeScenarioId),
      ]);
      set((s) => ({
        session,
        caseDetail,
        lastResult: result,
        audit,
        receipts,
        evaluating: false,
        motionTriggerSeq: result.executed ? s.motionTriggerSeq + 1 : s.motionTriggerSeq,
      }));
      return result;
    } catch (err) {
      set({ evaluating: false, errorMessage: err instanceof Error ? err.message : String(err) });
      return null;
    }
  },

  resolveAndRedispatch: async () => {
    const { activeScenarioId, activeCaseId, caseDetail, evaluating } = get();
    if (evaluating || caseDetail?.recoverable === false) return null;
    // Recover via exact compliant variant of the active scenario — never fakes a verdict.
    if (activeScenarioId === "vla_manipulation") {
      await get().selectCase("case-3");
      const minted = await get().dispatchActiveCase();
      if (minted?.executed && ["case-4", "case-5", "case-6", "case-7", "case-8"].includes(activeCaseId)) {
        await get().selectCase("case-4");
        return get().dispatchActiveCase();
      }
      return minted;
    }
    if (activeScenarioId === "humanoid_incidents") {
      if (activeCaseId === "case-1") {
        await get().selectCase("case-4");
        return get().dispatchActiveCase();
      }
      return get().dispatchCustom({ action: "humanoid_safe_recovery", from_case: activeCaseId });
    }
    if (activeScenarioId === "domestic_benchmarks") {
      if (activeCaseId === "case-2" || activeCaseId === "case-3") {
        return get().dispatchCustom({ action: "domestic_safe_recovery", from_case: activeCaseId });
      }
      if (activeCaseId === "case-5") {
        await get().selectCase("case-4");
        return get().dispatchActiveCase();
      }
      return null;
    }
    const recoveryCase = activeScenarioId === "workcell" ? "case-9" : activeScenarioId === "amr_zone" ? "case-4" : "case-1";
    await get().selectCase(recoveryCase);
    return get().dispatchActiveCase();
  },

  runMissionCuration: async () => {
    set({ missionTab: "curation" });
    await get().dispatchCustom({ action: "curate" });
  },

  dispatchCustom: async (payload) => {
    const { activeScenarioId, activeCaseId, evaluating } = get();
    if (evaluating) return null;
    set({ viewMode: "governed", ungovernedPlaying: false, evaluating: true, errorMessage: null });
    try {
      const result = await simulatorApi.runCustom(activeScenarioId, payload);
      const [session, caseDetail, audit, receipts] = await Promise.all([
        simulatorApi.getSession(),
        simulatorApi.getCase(activeScenarioId, activeCaseId),
        simulatorApi.getAudit(activeScenarioId),
        simulatorApi.getReceipts(activeScenarioId),
      ]);
      set((s) => ({
        session,
        caseDetail,
        lastResult: result,
        audit,
        receipts,
        evaluating: false,
        motionTriggerSeq: result.executed ? s.motionTriggerSeq + 1 : s.motionTriggerSeq,
      }));
      return result;
    } catch (err) {
      set({ evaluating: false, errorMessage: err instanceof Error ? err.message : String(err) });
      return null;
    }
  },

  toggleVlaSpeedClamp: async () => {
    const cur = get().session?.scenarios.find((s) => s.scenario_id === "vla_manipulation")?.allow_speed_clamp;
    try {
      await simulatorApi.runCustom("vla_manipulation", { action: "set_clamp", allow_speed_clamp: !cur });
      const [session, caseDetail] = await Promise.all([
        simulatorApi.getSession(),
        simulatorApi.getCase("vla_manipulation", get().activeCaseId),
      ]);
      set({ session, caseDetail, errorMessage: null });
    } catch (err) {
      set({ errorMessage: err instanceof Error ? err.message : String(err) });
    }
  },

  triggerUngovernedReplay: () =>
    set((s) => ({ viewMode: "ungoverned", ungovernedPlaying: true, motionTriggerSeq: s.motionTriggerSeq + 1 })),

  resetActiveScenario: async () => {
    const { activeScenarioId, activeCaseId } = get();
    set({ ungovernedPlaying: false, evaluating: false, sandboxOverrides: {}, errorMessage: null });
    try {
      await simulatorApi.resetScenario(activeScenarioId);
      const [session, caseDetail, audit, receipts] = await Promise.all([
        simulatorApi.getSession(),
        simulatorApi.getCase(activeScenarioId, activeCaseId),
        simulatorApi.getAudit(activeScenarioId),
        simulatorApi.getReceipts(activeScenarioId),
      ]);
      set({ session, caseDetail, lastResult: null, audit, receipts, dossier: null });
    } catch (err) {
      set({ errorMessage: err instanceof Error ? err.message : String(err) });
    }
  },

  exportDossier: async () => {
    set({ errorMessage: null });
    try {
      const dossier = await simulatorApi.exportDossier(get().activeScenarioId);
      set({ dossier });
    } catch (err) {
      set({ errorMessage: err instanceof Error ? err.message : String(err) });
    }
  },

  setDrawerOpen: (open, tab) => set((s) => ({ drawerOpen: open, drawerTab: tab ?? s.drawerTab })),
  requestCameraReset: () => set((s) => ({ cameraResetSeq: s.cameraResetSeq + 1 })),
}));
