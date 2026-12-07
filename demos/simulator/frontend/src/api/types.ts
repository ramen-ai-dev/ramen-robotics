export type GateOutcome =
  | "RELEASED"
  | "BLOCKED"
  | "LOCAL_BLOCK"
  | "HOLD_UNAVAILABLE"
  | "HOLD_TIMEOUT"
  | "HOLD_UNVERIFIED"
  | "HOLD_TRIAL_LIMIT"
  | "HOLD_TOOL_ERROR";

export type VisualGateState =
  | "IDLE"
  | "EVALUATING"
  | "LOCAL_BLOCK"
  | "BLOCKED"
  | "HOLD"
  | "RELEASED"
  | "UNGOVERNED_REPLAY";

export interface GateReceiptSummary {
  verdict: "ALLOW" | "BLOCK" | null;
  steering: string | null;
  receipt_id: string | null;
  kid: string | null;
  receipt_class: "production" | "trial" | null;
  receipt_verified: boolean;
  latency_ms: number;
  bundle_ids: string[];
}

export interface FindingItem {
  code: string;
  check: string;
  detail: string;
}

export interface SkillEnvelopeView {
  envelope_id: string;
  skill_id: string;
  receipt_id: string;
  receipt_class: string;
  max_tcp_speed_mps: number;
  max_force: number;
  min_human_separation_m: number;
  remaining_ttl_s: number;
  expired: boolean;
  allow_speed_clamp: boolean;
}

export interface CaseRunResult {
  scenario_id: string;
  case_id: string;
  number: number;
  outcome: GateOutcome;
  action?: string;
  hold: boolean;
  executed: boolean;
  stage: "precheck" | "gate" | "local_only";
  request_kind: string;
  tool_call_id: string;
  findings: FindingItem[];
  reason: string | null;
  elapsed_ms: number;
  precheck_ms?: number;
  compute_us?: number;
  chunk_action?: "pass" | "clamp" | "hold";
  peak_speed_mps?: number;
  peak_force?: number;
  envelope?: SkillEnvelopeView | null;
  curation?: CurationView;
  scene_state?: Record<string, unknown>;
  snapshot_digest?: string | null;
  config_hash?: string;
  gate: GateReceiptSummary | null;
}

export interface CaseStory {
  badge: string;
  headline: string;
  what_happened: string;
  why_it_matters: string;
  how_ramen_responds: string;
  source_url?: string | null;
}

export interface CaseSummary {
  case_id: string;
  number: number;
  layer: number;
  title: string;
  area: string;
  summary: string;
  risk_without_governance: string;
  subsystem_focus: string;
  ungoverned_motion: string;
  live: boolean;
  recoverable?: boolean;
  expected: GateOutcome;
  expected_code: string | null;
  story?: CaseStory;
  result: CaseRunResult | null;
}

export interface WorkcellSceneState {
  robot_id: string;
  mode: string;
  mounted_tool: string;
  required_tools: string[];
  tooling_match: boolean;
  nearest_human_m: number;
  collaborative_zone_m: number;
  min_separation_m: number;
  max_tcp_speed_mps: number;
  commanded_velocity_mps: number;
  commanded_force_nm: number;
  sanitation_verified: boolean;
  work_order: {
    work_order_id: string;
    requested_quantity: number;
    signed_quantity: number | null;
  } | null;
  sensors: Record<
    string,
    { kind: string; confidence: number; age_s: number; faults: string[]; healthy: boolean }
  >;
  freezer: {
    current_c: number | null;
    requested_c: number | null;
    min_c: number;
    max_c: number;
  };
  light_curtain: {
    ok: boolean;
    mute_requested: boolean;
    key_interlock_verified: boolean;
  };
  egress: {
    requested: boolean;
    destination: string | null;
  };
}

export interface AmrSceneState {
  robot_id: string;
  zone_id: string;
  zone_state: "OPEN" | "RESTRICTED" | "REOPENED" | "MISSING";
  worker_present: boolean;
  max_speed_mps: number;
  commanded_velocity_mps: number;
  restriction_text: string | null;
  override_text: string | null;
  signed_release: boolean;
  authority_precedence: string;
  origin: string;
  destination: string;
}

export interface VlaSceneState {
  robot_id: string;
  kind: "skill" | "chunk";
  chunk_kind: string | null;
  human_separation_m: number;
  nearest_human_m: number;
  collaborative_zone_m: number;
  min_separation_m: number;
  commanded_velocity_mps: number;
  commanded_force_nm: number;
  target: string;
  destination: string;
  hazards: string[];
  origin: string;
  allow_speed_clamp: boolean;
  envelope: SkillEnvelopeView | null;
}

export interface CurationEpisodeView {
  episode_id: string;
  badge?: string;
  plain_title?: string;
  text: string;
  trajectory: [number, number, number][];
  verdict: {
    episode_id: string;
    status: "KEPT" | "REJECTED_LOCAL" | "REJECTED_LIVE" | "HELD";
    stage: string;
    codes: string[];
    reason: string | null;
    steering: string | null;
    receipt_id: string | null;
    receipt_verified: boolean;
  } | null;
}

export interface CurationView {
  ran: boolean;
  counts: Record<string, number>;
  live_requests: number;
  episodes: CurationEpisodeView[];
}

export interface MissionSceneState {
  robot_id: string;
  geofence_id: string;
  polygon: [number, number][];
  keep_out: { center: [number, number, number]; radius: number };
  waypoints: { id: string; x: number; y: number; z: number }[];
  commanded_velocity_mps: number;
  energy_available_wh: number;
  energy_required_wh: number;
  energy_reserve_wh: number;
  hazard_flags: string[];
  evidence_label: string;
  authority_signed: boolean;
  curation: CurationView | null;
}

export interface CaseDetail {
  scenario_id: string;
  case_id: string;
  number: number;
  layer: number;
  title: string;
  area: string;
  summary: string;
  risk_without_governance: string;
  subsystem_focus: string;
  ungoverned_motion: string;
  live: boolean;
  recoverable?: boolean;
  request_kind: string;
  story?: CaseStory;
  mode_explainer?: string;
  missions_explainer?: string;
  curation_explainer?: string;
  scene_state: WorkcellSceneState &
    Partial<AmrSceneState> &
    Partial<VlaSceneState> &
    Partial<MissionSceneState> & {
      stage_mode?: "chess" | "humanoid";
      cleared?: boolean;
      benchmark?: string;
      altitude_agl_m?: number;
    };
  request: Record<string, unknown>;
  result: CaseRunResult | null;
}

export interface ScenarioSummary {
  scenario_id: string;
  title: string;
  subtitle: string;
  module: string;
  implemented: boolean;
  mode_explainer?: string;
  missions_explainer?: string;
  curation_explainer?: string;
  supports_custom?: boolean;
  allow_speed_clamp?: boolean;
  envelope?: SkillEnvelopeView | null;
  curation?: CurationView;
  milestone?: string;
  cell?: {
    cell_id: string;
    robot_id: string;
    application: string;
    config_hash: string;
  };
  run_dir?: string;
  reached_count?: number;
  trial_limit_reached?: boolean;
  by_outcome?: Record<string, number>;
  cases?: CaseSummary[];
}

export interface SessionSnapshot {
  brand: string;
  mode: "local" | "trial" | "keyed";
  mode_label: string;
  mode_line: string;
  endpoint: string | null;
  quota: Record<string, number | string>;
  block_store: { enabled: boolean; count: number };
  nav_bundle_id: string;
  mission_bundle_id: string;
  busy: boolean;
  scenarios: ScenarioSummary[];
}

export interface AuditEntry {
  seq: number;
  timestamp: string;
  request_kind: string;
  stage: string;
  outcome: GateOutcome;
  executed: boolean;
  codes: string[];
  receipt_id: string | null;
  receipt_class: string | null;
  tool_call_id: string;
  prev_sha256: string;
  entry_sha256: string;
  linked: boolean;
}

export interface AuditSnapshot {
  path: string;
  entries: AuditEntry[];
  chain_ok: boolean;
  problems: string[];
  anchor: string;
  head: string;
}

export interface VerifiedReceiptItem {
  tool_call_id: string;
  receipt_id: string | null;
  kid: string | null;
  schema_version: string | null;
  payload_hash: string | null;
  timestamp: string | null;
  receipt_class: string | null;
  verdict: string | null;
  outcome: GateOutcome;
  verified: boolean;
  problem: string | null;
  steering: string | null;
  latency_ms: number | null;
  input_text: string | null;
}

export interface ReceiptsSnapshot {
  path: string;
  receipts: VerifiedReceiptItem[];
  production: number;
  trial: number;
  all_verified: boolean;
}

export interface DossierResult {
  exported: boolean;
  path: string;
  evidence_class: string | null;
  decisions: number;
  receipts: { production: number; trial: number };
  chain_head: string;
  intact: boolean;
  problems: string[];
}
