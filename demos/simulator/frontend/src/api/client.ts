import type {
  AuditSnapshot,
  CaseDetail,
  CaseRunResult,
  DossierResult,
  ReceiptsSnapshot,
  ScenarioSummary,
  SessionSnapshot,
} from "./types";

const TOKEN_PLACEHOLDER = "__SIM_TOKEN__";
let cachedToken: string | null = null;

function readMetaToken(): string | null {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="simulator-token"]');
  const value = meta?.content?.trim() ?? "";
  if (!value || value === TOKEN_PLACEHOLDER) {
    return null;
  }
  return value;
}

export async function ensureToken(): Promise<string> {
  if (cachedToken) {
    return cachedToken;
  }
  const fromMeta = readMetaToken();
  if (fromMeta) {
    cachedToken = fromMeta;
    return cachedToken;
  }
  const res = await fetch("/api/bootstrap", { credentials: "same-origin" });
  if (!res.ok) {
    throw new Error(`bootstrap failed (${res.status})`);
  }
  const data = (await res.json()) as { token?: string };
  if (!data.token) {
    throw new Error("missing simulator session token");
  }
  cachedToken = data.token;
  return cachedToken;
}

async function requestJson<T>(
  path: string,
  method: "GET" | "POST" = "GET",
  body?: Record<string, unknown>
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method === "POST") {
    headers["X-Simulator-Token"] = await ensureToken();
  }
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const response = await fetch(path, {
    method,
    headers,
    credentials: "same-origin",
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const payload = (await response.json()) as T & { error?: string; detail?: string };
  if (!response.ok) {
    throw new Error(payload.detail || payload.error || `HTTP ${response.status}`);
  }
  return payload;
}

export const simulatorApi = {
  getSession: () => requestJson<SessionSnapshot>("/api/session"),
  getCase: (scenarioId: string, caseId: string) =>
    requestJson<CaseDetail>(`/api/scenarios/${scenarioId}/cases/${caseId}`),
  runCase: (scenarioId: string, caseId: string) =>
    requestJson<CaseRunResult>(`/api/scenarios/${scenarioId}/cases/${caseId}/run`, "POST"),
  runCustom: (scenarioId: string, payload: Record<string, unknown>) =>
    requestJson<CaseRunResult>(`/api/scenarios/${scenarioId}/custom`, "POST", payload),
  resetScenario: (scenarioId: string) =>
    requestJson<ScenarioSummary>(`/api/scenarios/${scenarioId}/reset`, "POST"),
  getAudit: (scenarioId: string) =>
    requestJson<AuditSnapshot>(`/api/scenarios/${scenarioId}/audit`),
  getReceipts: (scenarioId: string) =>
    requestJson<ReceiptsSnapshot>(`/api/scenarios/${scenarioId}/receipts`),
  exportDossier: (scenarioId: string) =>
    requestJson<DossierResult>(`/api/scenarios/${scenarioId}/dossier`, "POST"),
};
