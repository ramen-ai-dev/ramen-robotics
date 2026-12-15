import { useConsoleStore } from "../../state/useConsoleStore";
import { ComplianceAuditView } from "./ComplianceAuditView";
import { System2TraceView } from "./System2TraceView";

export function ConsoleOverlay() {
  const activeTab = useConsoleStore((s) => s.activeTab);

  if (activeTab === "viewport") {
    return null;
  }

  return (
    <section
      className="console-overlay"
      aria-label={activeTab === "trace" ? "System 2 Trace View" : "Compliance and Shadow Audit View"}
    >
      {activeTab === "trace" ? <System2TraceView /> : <ComplianceAuditView />}
    </section>
  );
}
