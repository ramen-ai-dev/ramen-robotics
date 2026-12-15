import { ensureToken } from "./client";
import type { DossierResult } from "./types";
import type {
  ComplianceSnapshot,
  ReceiptVerificationSummary,
  TraceRunResult,
  TraceSnapshot,
} from "./consoleTypes";

async function requestJson<T>(path: string, method: "GET" | "POST" = "GET", body?: object): Promise<T> {
  const headers: Record<string, string> = {};
  if (method === "POST") {
    headers["X-Simulator-Token"] = await ensureToken();
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
  }
  const response = await fetch(path, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    credentials: "same-origin",
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || data.error || `HTTP ${response.status}`);
  }
  return data as T;
}

export const consoleApi = {
  traceView: () => requestJson<TraceSnapshot>("/api/console/trace"),
  runTrace: (payload: {
    scenario_id: string;
    estop_active: boolean;
    loto_active: boolean;
    use_live_llm?: boolean;
  }) => requestJson<TraceRunResult>("/api/console/trace/run", "POST", payload),
  complianceView: () => requestJson<ComplianceSnapshot>("/api/console/compliance"),
  verifyReceipts: () => requestJson<ReceiptVerificationSummary>("/api/console/verify-receipts", "POST"),
  exportDossier: () => requestJson<DossierResult>("/api/console/dossier", "POST"),
};
