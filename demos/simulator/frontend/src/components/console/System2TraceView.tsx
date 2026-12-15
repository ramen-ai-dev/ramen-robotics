import { useConsoleStore } from "../../state/useConsoleStore";

function stagePill(stage: string): string {
  if (stage === "RELEASED") return "pill-green";
  if (stage === "BLOCKED") return "pill-red";
  if (stage === "RECOVERY" || stage === "MASKED" || stage === "HOLD") return "pill-amber";
  return "pill-cyan";
}

export function System2TraceView() {
  const {
    traceSnapshot,
    lastTrace,
    selectedTraceId,
    estopActive,
    lotoActive,
    useLiveLlm,
    busy,
    error,
    setSelectedTraceId,
    setEstopActive,
    setLotoActive,
    setUseLiveLlm,
    runTrace,
  } = useConsoleStore();

  const scenarios = traceSnapshot?.scenarios ?? [];
  const interlockActive = estopActive || lotoActive;

  return (
    <div className="console-grid">
      <section className="console-sidebar" aria-label="System 2 Trace controls">
        <h3 className="console-section-title">System 2 BrainHarness</h3>
        {scenarios.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`console-scenario-btn ${selectedTraceId === item.id ? "active" : ""}`}
            onClick={() => setSelectedTraceId(item.id)}
          >
            <strong>{item.title}</strong>
            <span className="mono" style={{ fontSize: 11, color: "var(--cyan)" }}>
              {item.module}
            </span>
            <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{item.summary}</span>
          </button>
        ))}

        <div className="console-card">
          <h4 className="console-section-title">Safety Interlocks & Tool Masking</h4>
          <label className="toggle-line">
            <span>E-STOP Interlock</span>
            <input
              type="checkbox"
              checked={estopActive}
              onChange={(e) => setEstopActive(e.target.checked)}
            />
          </label>
          <label className="toggle-line">
            <span>LOTO Lockout</span>
            <input
              type="checkbox"
              checked={lotoActive}
              onChange={(e) => setLotoActive(e.target.checked)}
            />
          </label>
          {traceSnapshot?.mode === "keyed" && (
            <label className="toggle-line">
              <span>Use Live --keyed LLM</span>
              <input
                type="checkbox"
                checked={useLiveLlm}
                onChange={(e) => setUseLiveLlm(e.target.checked)}
              />
            </label>
          )}
          <div className="mask-chip-row">
            <span className={`pill mono ${interlockActive ? "pill-red" : "pill-green"}`}>
              {interlockActive ? "INTERLOCK ACTIVE · WRITE TOOLS MASKED" : "INTERLOCK CLEAR"}
            </span>
          </div>
        </div>

        <button
          type="button"
          className="icon-btn pill-cyan"
          disabled={busy}
          onClick={() => void runTrace()}
          style={{ padding: "8px 12px", fontWeight: 700 }}
        >
          {busy ? "Running System 2 Harness..." : "Run System 2 Trace"}
        </button>

        {traceSnapshot?.llm_base_url && (
          <div className="console-card mono" style={{ fontSize: 11 }}>
            LLM: {traceSnapshot.llm_model} @ {traceSnapshot.llm_base_url}
          </div>
        )}
      </section>

      <section className="console-main" aria-label="System 2 execution trace">
        <div className="console-toolbar">
          <h3 className="console-section-title">
            Proposed Action -&gt; BLOCK (steering_directive) -&gt; In-Loop Recovery -&gt; RELEASED
          </h3>
          {lastTrace && (
            <span className={`pill mono ${lastTrace.status === "COMPLETED" ? "pill-green" : "pill-amber"}`}>
              {lastTrace.status} · {lastTrace.planner_mode}
            </span>
          )}
        </div>

        {error && <div className="pill pill-red">{error}</div>}

        {!lastTrace ? (
          <div className="console-card">
            <p style={{ margin: 0, color: "var(--text-muted)" }}>
              Select a System 2 scenario on the left and click <strong>Run System 2 Trace</strong> to
              execute <code>BrainHarness</code> against real <code>system2_harness</code> domain modules
              and persist SQLite checkpoints.
            </p>
          </div>
        ) : (
          <>
            <div className="console-kpi-row">
              <div className="console-kpi-card">
                <span className="console-kpi-label">Planner Turns</span>
                <span className="console-kpi-value mono">{lastTrace.turns}</span>
              </div>
              <div className="console-kpi-card">
                <span className="console-kpi-label">Autonomous Repairs</span>
                <span className="console-kpi-value mono">{lastTrace.repair_loops}</span>
              </div>
              <div className="console-kpi-card">
                <span className="console-kpi-label">Released Actions</span>
                <span className="console-kpi-value mono">{lastTrace.executed_count}</span>
              </div>
              <div className="console-kpi-card">
                <span className="console-kpi-label">SQLite Checkpoints</span>
                <span className="console-kpi-value mono">{lastTrace.checkpoint_count}</span>
              </div>
            </div>

            <div className="console-card">
              <span className="console-section-title">Dynamic Tool Masking (allowed_actions)</span>
              <div className="mask-chip-row">
                {lastTrace.allowed_actions.length > 0 ? (
                  lastTrace.allowed_actions.map((tool) => (
                    <span key={tool} className="pill mono pill-cyan">
                      {tool}
                    </span>
                  ))
                ) : (
                  <span className="pill mono pill-amber">No write tools exposed</span>
                )}
              </div>
            </div>

            <div className="trace-timeline">
              {lastTrace.steps.map((step) => (
                <article key={`${step.step}-${step.stage}`} className={`trace-step-card stage-${step.stage}`}>
                  <div className="console-toolbar">
                    <span className={`pill mono ${stagePill(step.stage)}`}>
                      #{step.step} {step.stage}
                    </span>
                    <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                      Turn {step.turn} · {step.code}
                      {step.receipt_id ? ` · ${step.receipt_id}` : ""}
                    </span>
                  </div>
                  <div>{step.summary}</div>
                  {step.steering_directive && (
                    <div className="mono" style={{ fontSize: 11, color: "var(--amber)" }}>
                      steering_directive: {step.steering_directive}
                    </div>
                  )}
                </article>
              ))}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
