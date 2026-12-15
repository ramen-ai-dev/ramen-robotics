import { useConsoleStore } from "../../state/useConsoleStore";

function shortDigest(value: string): string {
  if (!value) return "—";
  return value.length > 18 ? `${value.slice(0, 10)}...${value.slice(-6)}` : value;
}

function outcomeBadge(outcome: string): string {
  if (outcome === "RELEASED" || outcome === "COMPLETED") return "pill-green";
  if (outcome === "BLOCKED" || outcome === "LOCAL_BLOCK") return "pill-red";
  return "pill-amber";
}

export function ComplianceAuditView() {
  const {
    compliance,
    verification,
    dossier,
    sourceFilter,
    outcomeFilter,
    busy,
    error,
    setSourceFilter,
    setOutcomeFilter,
    refreshCompliance,
    verifyReceipts,
    exportDossier,
  } = useConsoleStore();

  const events = (compliance?.events ?? []).filter((ev) => {
    if (sourceFilter !== "all" && ev.source !== sourceFilter) return false;
    if (outcomeFilter !== "ALL" && ev.outcome !== outcomeFilter) return false;
    return true;
  });

  const totals = compliance?.shadow_report.totals ?? {};
  const outcomes = Array.from(new Set((compliance?.events ?? []).map((e) => e.outcome)));

  return (
    <div className="console-main" aria-label="Compliance and Shadow Audit console">
      <div className="console-toolbar">
        <div>
          <h3 className="console-section-title">
            Compliance &amp; Shadow Audit · WorkcellJournal / SqliteBlockStore / SqliteCheckpointStore
          </h3>
        </div>
        <div className="console-filters">
          <button
            type="button"
            className="icon-btn"
            disabled={busy}
            onClick={() => void refreshCompliance()}
          >
            Refresh
          </button>
          <button
            type="button"
            className="icon-btn pill-cyan"
            disabled={busy}
            onClick={() => void verifyReceipts()}
          >
            Verify Ed25519 Receipts
          </button>
          <button
            type="button"
            className="icon-btn pill-green"
            disabled={busy}
            onClick={() => void exportDossier()}
          >
            Export EU 2023/1230 Dossier
          </button>
        </div>
      </div>

      {error && <div className="pill pill-red">{error}</div>}

      <div className="console-kpi-row">
        <div className="console-kpi-card">
          <span className="console-kpi-label">Shadow Occurrences</span>
          <span className="console-kpi-value mono">{totals.occurrences ?? 0}</span>
        </div>
        <div className="console-kpi-card">
          <span className="console-kpi-label">Deduplicated Candidates</span>
          <span className="console-kpi-value mono">{totals.candidates ?? 0}</span>
        </div>
        <div className="console-kpi-card">
          <span className="console-kpi-label">Distinct Block Classes</span>
          <span className="console-kpi-value mono">{totals.distinct_classes ?? 0}</span>
        </div>
        <div className="console-kpi-card">
          <span className="console-kpi-label">Ed25519 Receipt Status</span>
          <span className="console-kpi-value mono" style={{ fontSize: 14 }}>
            {verification
              ? `${verification.verified}/${verification.total} ${verification.all_verified ? "VERIFIED" : "CHECK"}`
              : "Click Verify"}
          </span>
        </div>
      </div>

      {(verification || dossier) && (
        <div className="console-toolbar console-card">
          {verification && (
            <span className={`pill mono ${verification.all_verified ? "pill-green" : "pill-red"}`}>
              Receipts: {verification.verified}/{verification.total} OK ({verification.production} prod ·{" "}
              {verification.trial} trial)
            </span>
          )}
          {dossier && (
            <span className={`pill mono ${dossier.intact ? "pill-green" : "pill-amber"}`}>
              EU 2023/1230 Dossier: {dossier.intact ? "INTACT" : "CHECK"} · {dossier.decisions} decisions
            </span>
          )}
        </div>
      )}

      <div className="console-toolbar">
        <div className="console-filters">
          <span className="console-section-title">Filter Events</span>
          <select
            className="console-select"
            aria-label="Filter by source"
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value as typeof sourceFilter)}
          >
            <option value="all">All Sources</option>
            <option value="journal">Workcell / Scenario Journals</option>
            <option value="block_store">SqliteBlockStore</option>
            <option value="checkpoint">SqliteCheckpointStore</option>
          </select>
          <select
            className="console-select"
            aria-label="Filter by outcome"
            value={outcomeFilter}
            onChange={(e) => setOutcomeFilter(e.target.value)}
          >
            <option value="ALL">All Outcomes</option>
            {outcomes.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
        </div>
        <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
          Showing {events.length} events · Block store:{" "}
          {compliance?.block_store.enabled ? `${compliance.block_store.count} rows` : "disabled"}
        </span>
      </div>

      <div className="console-table-wrap">
        <table className="console-table">
          <thead>
            <tr>
              <th>Source</th>
              <th>Scenario / Run</th>
              <th>Stage</th>
              <th>Outcome</th>
              <th>Detail / Findings</th>
              <th>Digest</th>
            </tr>
          </thead>
          <tbody>
            {events.length === 0 ? (
              <tr>
                <td colSpan={6} style={{ color: "var(--text-muted)", textAlign: "center", padding: 18 }}>
                  No audit events yet. Dispatch a scenario in 3D Viewport or run a System 2 Trace to
                  populate journals, block candidates, and SQLite checkpoints.
                </td>
              </tr>
            ) : (
              events
                .slice()
                .reverse()
                .map((ev) => (
                  <tr key={ev.id}>
                    <td className="mono">{ev.source}</td>
                    <td className="mono">{ev.scenario_id}</td>
                    <td className="mono">{ev.stage}</td>
                    <td>
                      <span className={`pill mono ${outcomeBadge(ev.outcome)}`}>{ev.outcome}</span>
                    </td>
                    <td>
                      {ev.detail}
                      {ev.codes.length > 0 && (
                        <span className="mono" style={{ color: "var(--text-muted)", marginLeft: 6 }}>
                          [{ev.codes.join(", ")}]
                        </span>
                      )}
                    </td>
                    <td className="mono">{shortDigest(ev.digest)}</td>
                  </tr>
                ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
