import { create } from "zustand";
import { consoleApi } from "../api/consoleClient";
import type { DossierResult } from "../api/types";
import type {
  ComplianceSnapshot,
  ConsoleTab,
  ReceiptVerificationSummary,
  TraceRunResult,
  TraceSnapshot,
} from "../api/consoleTypes";

interface ConsoleStore {
  activeTab: ConsoleTab;
  traceSnapshot: TraceSnapshot | null;
  lastTrace: TraceRunResult | null;
  compliance: ComplianceSnapshot | null;
  verification: ReceiptVerificationSummary | null;
  dossier: DossierResult | null;
  selectedTraceId: string;
  estopActive: boolean;
  lotoActive: boolean;
  useLiveLlm: boolean;
  sourceFilter: "all" | "journal" | "block_store" | "checkpoint";
  outcomeFilter: string;
  busy: boolean;
  error: string | null;
  setActiveTab: (tab: ConsoleTab) => Promise<void>;
  setSelectedTraceId: (id: string) => void;
  setEstopActive: (value: boolean) => void;
  setLotoActive: (value: boolean) => void;
  setUseLiveLlm: (value: boolean) => void;
  setSourceFilter: (source: "all" | "journal" | "block_store" | "checkpoint") => void;
  setOutcomeFilter: (outcome: string) => void;
  refreshTrace: () => Promise<void>;
  runTrace: () => Promise<void>;
  refreshCompliance: () => Promise<void>;
  verifyReceipts: () => Promise<void>;
  exportDossier: () => Promise<void>;
}

export const useConsoleStore = create<ConsoleStore>((set, get) => ({
  activeTab: "viewport",
  traceSnapshot: null,
  lastTrace: null,
  compliance: null,
  verification: null,
  dossier: null,
  selectedTraceId: "nav_reroute",
  estopActive: false,
  lotoActive: false,
  useLiveLlm: false,
  sourceFilter: "all",
  outcomeFilter: "ALL",
  busy: false,
  error: null,

  setActiveTab: async (tab) => {
    set({ activeTab: tab, error: null });
    if (tab === "trace") {
      await get().refreshTrace();
    } else if (tab === "compliance") {
      await get().refreshCompliance();
    }
  },

  setSelectedTraceId: (id) =>
    set({
      selectedTraceId: id,
      estopActive: id === "estop_loto_masking" ? true : get().estopActive,
    }),
  setEstopActive: (value) => set({ estopActive: value }),
  setLotoActive: (value) => set({ lotoActive: value }),
  setUseLiveLlm: (value) => set({ useLiveLlm: value }),
  setSourceFilter: (source) => set({ sourceFilter: source }),
  setOutcomeFilter: (outcome) => set({ outcomeFilter: outcome }),

  refreshTrace: async () => {
    try {
      const snap = await consoleApi.traceView();
      set({ traceSnapshot: snap, lastTrace: snap.last_trace, error: null });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : String(err) });
    }
  },

  runTrace: async () => {
    const { selectedTraceId, estopActive, lotoActive, useLiveLlm } = get();
    set({ busy: true, error: null });
    try {
      const result = await consoleApi.runTrace({
        scenario_id: selectedTraceId,
        estop_active: estopActive,
        loto_active: lotoActive,
        use_live_llm: useLiveLlm,
      });
      set({ lastTrace: result, busy: false });
    } catch (err) {
      set({ busy: false, error: err instanceof Error ? err.message : String(err) });
    }
  },

  refreshCompliance: async () => {
    try {
      const snap = await consoleApi.complianceView();
      set({ compliance: snap, verification: snap.verification, error: null });
    } catch (err) {
      set({ error: err instanceof Error ? err.message : String(err) });
    }
  },

  verifyReceipts: async () => {
    set({ busy: true, error: null });
    try {
      const summary = await consoleApi.verifyReceipts();
      const snap = await consoleApi.complianceView();
      set({ verification: summary, compliance: snap, busy: false });
    } catch (err) {
      set({ busy: false, error: err instanceof Error ? err.message : String(err) });
    }
  },

  exportDossier: async () => {
    set({ busy: true, error: null });
    try {
      const dossier = await consoleApi.exportDossier();
      set({ dossier, busy: false });
    } catch (err) {
      set({ busy: false, error: err instanceof Error ? err.message : String(err) });
    }
  },
}));
