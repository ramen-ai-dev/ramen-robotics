import { Canvas } from "@react-three/fiber";
import { useEffect } from "react";
import { GovernanceHUD } from "./components/hud/GovernanceHUD";
import { SceneErrorBoundary } from "./components/scene/SceneErrorBoundary";
import { SCENARIO_PLUGINS } from "./scenarios/registry";
import { deriveVisualGateState, useSimulatorStore } from "./state/useSimulatorStore";

export function App() {
  const {
    theme,
    activeScenarioId,
    caseDetail,
    lastResult,
    viewMode,
    ungovernedPlaying,
    evaluating,
    motionTriggerSeq,
    cameraResetSeq,
    initialize,
  } = useSimulatorStore();

  useEffect(() => {
    void initialize();
  }, [initialize]);

  const plugin = SCENARIO_PLUGINS[activeScenarioId];
  const matchedCaseDetail =
    caseDetail && caseDetail.scenario_id === activeScenarioId ? caseDetail : null;
  const visualState = deriveVisualGateState(viewMode, ungovernedPlaying, evaluating, lastResult);

  return (
    <main className="viewport-shell" data-theme={theme}>
      <div className="canvas-layer">
        <SceneErrorBoundary resetKey={`${activeScenarioId}:${matchedCaseDetail?.case_id ?? ""}`}>
          <Canvas
            shadows
            dpr={[1, 2]}
            camera={{ position: [4.55, 3.55, 5.15], fov: 38, near: 0.1, far: 60 }}
            gl={{ antialias: true, alpha: false, powerPreference: "high-performance" }}
          >
            {plugin && matchedCaseDetail && (
              <plugin.Scene
                key={activeScenarioId}
                theme={theme}
                caseDetail={matchedCaseDetail}
                visualState={visualState}
                motionTriggerSeq={motionTriggerSeq}
                cameraResetSeq={cameraResetSeq}
              />
            )}
          </Canvas>
        </SceneErrorBoundary>
      </div>
      <GovernanceHUD />
    </main>
  );
}
