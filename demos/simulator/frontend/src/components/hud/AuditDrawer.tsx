import { useSimulatorStore } from "../../state/useSimulatorStore";

function shortHash(value: string | null | undefined): string {
  if (!value) return "—";
  return value.length > 18 ? `${value.slice(0, 10)}...${value.slice(-6)}` : value;
}

function outcomeClass(outcome: string): string {
  if (outcome === "RELEASED") return "pill-green";
  if (outcome === "LOCAL_BLOCK" || outcome === "BLOCKED") return "pill-red";
  return "pill-amber";
}

export function AuditDrawer() {
  const {
    drawerOpen,
    drawerTab,
    setDrawerOpen,
    audit,
    receipts,
    dossier,
    exportDossier,
    errorMessage,
  } = useSimulatorStore();

  if (!drawerOpen) {
    return null;
  }

  return (
    <aside className="drawer-backdrop hud-interactive" aria-label="Verified receipts and audit trail">
      <div className="drawer-header">
        <div className="scenario-tabs">
          <button
            type="button"
            className={`tab-btn ${drawerTab === "receipts" ? "active" : ""}`}
            onClick={() => setDrawerOpen(true, "receipts")}
          >
            Schema V5 Receipts ({receipts?.receipts.length ?? 0})
          </button>
          <button
            type="button"
            className={`tab-btn ${drawerTab === "journal" ? "active" : ""}`}
            onClick={() => setDrawerOpen(true, "journal")}
          >
            Hash Chain ({audit?.entries.length ?? 0})
          </button>
        </div>
        <button type="button" className="icon-btn" onClick={() => setDrawerOpen(false)}>
          Close
        </button>
      </div>

      <div className="drawer-body">
        {errorMessage && <div className="pill pill-amber">{errorMessage}</div>}

        {drawerTab === "receipts" && (
          <>
            <div className="drawer-card">
              <div className="drawer-kv">
                <span>Production / Trial</span>
                <span className="mono">
                  {receipts?.production ?? 0} prod · {receipts?.trial ?? 0} trial
                </span>
              </div>
              <div className="drawer-kv">
                <span>Local Ed25519 Verification</span>
                <span className={`mono ${receipts?.all_verified ? "pill-green" : "pill-red"}`}>
                  {receipts && receipts.receipts.length > 0
                    ? receipts.all_verified
                      ? "ALL VERIFIED"
                      : "FAILED"
                    : "0 LIVE RECEIPTS"}
                </span>
              </div>
            </div>

            {receipts && receipts.receipts.length === 0 && (
              <p className="case-summary">
                No live ramen ai evaluations recorded yet. Run a Layer 2 case under --trial or --keyed
                to inspect locally verified Schema V5 Ed25519 receipts.
              </p>
            )}

            {receipts?.receipts.map((item) => (
              <div key={item.tool_call_id} className="drawer-card">
                <div className="status-headline">
                  <span className={`pill ${outcomeClass(item.outcome)}`}>{item.outcome}</span>
                  <span className={`pill ${item.verified ? "pill-green" : "pill-red"}`}>
                    {item.verified ? `Ed25519 ${item.kid} OK` : item.problem || "UNVERIFIED"}
                  </span>
                </div>
                <div className="drawer-kv">
                  <span>Receipt ID</span>
                  <span className="mono">{shortHash(item.receipt_id)}</span>
                </div>
                <div className="drawer-kv">
                  <span>Schema / Class</span>
                  <span className="mono">
                    v{item.schema_version ?? "?"} · {item.receipt_class ?? "—"}
                  </span>
                </div>
                <div className="drawer-kv">
                  <span>Payload SHA-256</span>
                  <span className="mono">{shortHash(item.payload_hash)}</span>
                </div>
                {item.steering && <p className="case-summary">Steering: {item.steering}</p>}
              </div>
            ))}
          </>
        )}

        {drawerTab === "journal" && (
          <>
            <div className="drawer-card">
              <div className="drawer-kv">
                <span>Chain Integrity</span>
                <span className="mono">{audit?.chain_ok ? "INTACT" : "BROKEN"}</span>
              </div>
              <div className="drawer-kv">
                <span>Chain Head</span>
                <span className="mono">{shortHash(audit?.head)}</span>
              </div>
              <div className="primary-actions">
                <button
                  type="button"
                  className="icon-btn"
                  disabled={!audit || audit.entries.length === 0}
                  onClick={() => void exportDossier()}
                >
                  Export Verified Dossier
                </button>
              </div>
              {dossier?.exported && (
                <div className="drawer-kv">
                  <span>Dossier Exported</span>
                  <span className="mono">
                    {dossier.intact ? "INTACT" : "ERR"} · {dossier.decisions} decisions
                  </span>
                </div>
              )}
            </div>

            {audit?.entries
              .slice()
              .reverse()
              .map((entry) => (
                <div key={entry.tool_call_id} className="drawer-card">
                  <div className="status-headline">
                    <span className="mono">#{entry.seq} {entry.request_kind}</span>
                    <span className={`pill ${outcomeClass(entry.outcome)}`}>{entry.outcome}</span>
                  </div>
                  <div className="drawer-kv">
                    <span>Stage / Executed</span>
                    <span className="mono">
                      {entry.stage} · {entry.executed ? "EXECUTED" : "HELD"}
                    </span>
                  </div>
                  {entry.codes.length > 0 && (
                    <div className="drawer-kv">
                      <span>Findings</span>
                      <span className="mono">{entry.codes.join(", ")}</span>
                    </div>
                  )}
                  <div className="drawer-kv">
                    <span>Entry SHA-256</span>
                    <span className="mono">{shortHash(entry.entry_sha256)}</span>
                  </div>
                </div>
              ))}
          </>
        )}
      </div>
    </aside>
  );
}
