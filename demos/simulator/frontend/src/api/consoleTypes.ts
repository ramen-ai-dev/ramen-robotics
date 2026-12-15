export type ConsoleTab = "viewport" | "trace" | "compliance";

export interface TraceScenarioInfo {
  id: string;
  title: string;
  module: string;
  summary: string;
}

export interface TraceStep {
  step: number;
  stage: "PROPOSED" | "BLOCKED" | "RECOVERY" | "RELEASED" | "HOLD" | "MASKED";
  turn: number;
  action_type: string;
  code: string;
  steering_directive: string | null;
  receipt_id: string | null;
  summary: string;
}

export interface TraceRunResult {
  scenario_id: string;
  status: string;
  planner_mode: string;
  turns: number;
  repair_loops: number;
  executed_count: number;
  checkpoint_count: number;
  estop_active: boolean;
  loto_active: boolean;
  allowed_actions: string[];
  seen_tools_by_turn: string[][];
  final_message: string;
  steps: TraceStep[];
}

export interface TraceSnapshot {
  mode: string;
  llm_base_url: string | null;
  llm_model: string | null;
  scenarios: TraceScenarioInfo[];
  last_trace: TraceRunResult | null;
}

export interface ComplianceEvent {
  id: string;
  source: "journal" | "block_store" | "checkpoint";
  scenario_id: string;
  outcome: string;
  stage: string;
  detail: string;
  codes: string[];
  digest: string;
}

export interface ShadowClassRow {
  verdict_class?: string;
  name?: string;
  occurrences?: number;
  candidates?: number;
}

export interface ShadowReportSummary {
  totals: {
    occurrences?: number;
    candidates?: number;
    distinct_classes?: number;
  };
  classes: ShadowClassRow[];
}

export interface ReceiptVerificationSummary {
  total: number;
  verified: number;
  production: number;
  trial: number;
  all_verified: boolean;
  scenarios: Array<{ scenario_id: string; count: number; all_verified: boolean }>;
}

export interface ComplianceSnapshot {
  mode: string;
  block_store: { enabled: boolean; count: number };
  shadow_report: ShadowReportSummary;
  verification: ReceiptVerificationSummary | null;
  events: ComplianceEvent[];
}
