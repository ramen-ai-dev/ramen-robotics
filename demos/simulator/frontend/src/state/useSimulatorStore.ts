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
  errorMessage: string | null;
  cameraResetSeq: number;
  motionTriggerSeq: number;
  toggleTheme: () => void;
  initialize: () => Promise<void>;
  selectScenario: (scenarioId: string) => void;
  selectCase: (caseId: string) => Promise<void>;
  setViewMode: (mode: GovernanceViewMode) => void;
  dispatchActiveCase: () => Promise<void>;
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
  if (viewMode === "ungoverned" && ungovernedPlaying) {
    return "UNGOVERNED_REPLAY";
  }
  if (evaluating) {
    return "EVALUATING";
  }
  if (!result) {
    return "IDLE";
  }
  const outcome: GateOutcome = result.outcome;
  if (outcome === "RELEASED" && result.executed) {
    return "RELEASED";
  }
  if (outcome === "LOCAL_BLOCK") {
    return "LOCAL_BLOCK";
  }
  if (outcome === "BLOCKED") {
    return "BLOCKED";
  }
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
  errorMessage: null,
  cameraResetSeq: 0,
  motionTriggerSeq: 0,

  toggleTheme: () => {
    set((state) => ({ theme: state.theme === "light" ? "dark" : "light" }));
  },

  initialize: async () => {
    try {
      await ensureToken();
      const [session, caseDetail, audit, receipts] = await Promise.all([
        simulatorApi.getSession(),
        simulatorApi.getCase("workcell", get().activeCaseId),
        simulatorApi.getAudit("workcell"),
        simulatorApi.getReceipts("workcell"),
      ]);
      set({
        session,
        caseDetail,
        lastResult: caseDetail.result,
        audit,
        receipts,
        errorMessage: null,
      });
    } catch (err) {
      set({ errorMessage: err instanceof Error ? err.message : String(err) });
    }
  },

  selectScenario: (scenarioId) => {
    const scenario = get().session?.scenarios.find((item) => item.scenario_id === scenarioId);
    if (!scenario || !scenario.implemented) {
      return;
    }
    set({ activeScenarioId: scenarioId, ungovernedPlaying: false });
  },

  selectCase: async (caseId) => {
    const scenarioId = get().activeScenarioId;
    const isUngoverned = get().viewMode === "ungoverned";
    set((state) => ({
      activeCaseId: caseId,
      ungovernedPlaying: isUngoverned,
      motionTriggerSeq: isUngoverned ? state.motionTriggerSeq + 1 : state.motionTriggerSeq,
      errorMessage: null,
    }));
    try {
      const detail = await simulatorApi.getCase(scenarioId, caseId);
      set({ caseDetail: detail, lastResult: detail.result });
    } catch (err) {
      set({ errorMessage: err instanceof Error ? err.message : String(err) });
    }
  },

  setViewMode: (mode) => {
    set((state) => ({
      viewMode: mode,
      ungovernedPlaying: mode === "ungoverned",
      motionTriggerSeq: mode === "ungoverned" ? state.motionTriggerSeq + 1 : state.motionTriggerSeq,
    }));
  },

  dispatchActiveCase: async () => {
    const { activeScenarioId, activeCaseId, evaluating } = get();
    if (evaluating) {
      return;
    }
    set({ viewMode: "governed", ungovernedPlaying: false, evaluating: true, errorMessage: null });
    try {
      const result = await simulatorApi.runCase(activeScenarioId, activeCaseId);
      const [session, caseDetail, audit, receipts] = await Promise.all([
        simulatorApi.getSession(),
        simulatorApi.getCase(activeScenarioId, activeCaseId),
        simulatorApi.getAudit(activeScenarioId),
        simulatorApi.getReceipts(activeScenarioId),
      ]);
      set((state) => ({
        session,
        caseDetail,
        lastResult: result,
        audit,
        receipts,
        evaluating: false,
        motionTriggerSeq:
          result.outcome === "RELEASED" && result.executed
            ? state.motionTriggerSeq + 1
            : state.motionTriggerSeq,
      }));
    } catch (err) {
      set({
        evaluating: false,
        errorMessage: err instanceof Error ? err.message : String(err),
      });
    }
  },

  triggerUngovernedReplay: () => {
    set((state) => ({
      viewMode: "ungoverned",
      ungovernedPlaying: true,
      motionTriggerSeq: state.motionTriggerSeq + 1,
    }));
  },

  resetActiveScenario: async () => {
    const { activeScenarioId, activeCaseId } = get();
    set({ ungovernedPlaying: false, evaluating: false, errorMessage: null });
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
    const { activeScenarioId } = get();
    set({ errorMessage: null });
    try {
      const dossier = await simulatorApi.exportDossier(activeScenarioId);
      set({ dossier });
    } catch (err) {
      set({ errorMessage: err instanceof Error ? err.message : String(err) });
    }
  },

  setDrawerOpen: (open, tab) => {
    set((state) => ({ drawerOpen: open, drawerTab: tab ?? state.drawerTab }));
  },

  requestCameraReset: () => {
    set((state) => ({ cameraResetSeq: state.cameraResetSeq + 1 }));
  },
}));
