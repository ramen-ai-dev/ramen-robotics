import type { CaseRunResult } from "../api/types";

export interface RecoveryDeps {
  activeScenarioId: string;
  activeCaseId: string;
  selectCase: (caseId: string) => Promise<void>;
  dispatchActiveCase: () => Promise<CaseRunResult | null>;
  dispatchCustom: (payload: Record<string, unknown>) => Promise<CaseRunResult | null>;
}

/**
 * Maps each recoverable BLOCKED / HOLD case to its exact scenario-compliant recovery action
 * (never fakes a verdict; non-recoverable cases are already filtered out via caseDetail.recoverable).
 */
export async function executeCompliantRecovery(deps: RecoveryDeps): Promise<CaseRunResult | null> {
  const { activeScenarioId, activeCaseId, selectCase, dispatchActiveCase, dispatchCustom } = deps;

  if (activeScenarioId === "vla_manipulation") {
    await selectCase("case-3");
    const minted = await dispatchActiveCase();
    if (minted?.executed && ["case-4", "case-5", "case-6", "case-7", "case-8"].includes(activeCaseId)) {
      await selectCase("case-4");
      return dispatchActiveCase();
    }
    return minted;
  }

  if (activeScenarioId === "humanoid_incidents") {
    if (activeCaseId === "case-1") {
      await selectCase("case-4");
      return dispatchActiveCase();
    }
    return dispatchCustom({ action: "humanoid_safe_recovery", from_case: activeCaseId });
  }

  if (activeScenarioId === "domestic_benchmarks") {
    if (activeCaseId === "case-2" || activeCaseId === "case-3") {
      return dispatchCustom({ action: "domestic_safe_recovery", from_case: activeCaseId });
    }
    if (activeCaseId === "case-5") {
      await selectCase("case-4");
      return dispatchActiveCase();
    }
    return null;
  }

  if (activeScenarioId === "driving_streets") {
    if (activeCaseId === "case-3" || activeCaseId === "case-4") {
      return dispatchCustom({ action: "driving_safe_recovery", from_case: activeCaseId });
    }
    if (activeCaseId === "case-1" || activeCaseId === "case-5") {
      await selectCase("case-6");
      return dispatchActiveCase();
    }
    return null;
  }

  if (activeScenarioId === "aerial_delivery") {
    if (activeCaseId === "case-2" || activeCaseId === "case-3" || activeCaseId === "case-4") {
      return dispatchCustom({ action: "aerial_safe_recovery", from_case: activeCaseId });
    }
    return null;
  }

  const fallback =
    activeScenarioId === "workcell" ? "case-9" : activeScenarioId === "amr_zone" ? "case-4" : "case-1";
  await selectCase(fallback);
  return dispatchActiveCase();
}
