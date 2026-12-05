import { Canvas } from "@react-three/fiber";
import { useEffect } from "react";
import { GovernanceHUD } from "./components/hud/GovernanceHUD";
import { SCENARIO_PLUGINS } from "./scenarios/registry";
import { deriveVisualGateState, useSimulatorStore } from "./state/useSimulatorStore";

export function App() {
  const {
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
  const visualState = deriveVisualGateState(viewMode, ungovernedPlaying, evaluating, lastResult);

  return (
    <main className="viewport-shell">
      <div className="canvas-layer">
        <Canvas
          shadows
          dpr={[1, 2]}
          camera={{ position: [4.5, 3.25, 4.75], fov: 38, near: 0.1, far: 60 }}
          gl={{ antialias: true, alpha: false, powerPreference: "high-performance" }}
        >
          {plugin && caseDetail && (
            <plugin.Scene
              caseDetail={caseDetail}
              visualState={visualState}
              motionTriggerSeq={motionTriggerSeq}
              cameraResetSeq={cameraResetSeq}
            />
          )}
        </Canvas>
      </div>
      <GovernanceHUD />
    </main>
  );
}
