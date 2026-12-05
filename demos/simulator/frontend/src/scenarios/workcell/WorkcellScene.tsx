import { ArticulatedArm } from "../../components/scene/ArticulatedArm";
import { CommandGateFlow } from "../../components/scene/CommandGateFlow";
import { ConveyorCell } from "../../components/scene/ConveyorCell";
import { HumanFigure } from "../../components/scene/HumanFigure";
import { SafetyVolume } from "../../components/scene/SafetyVolume";
import { StudioStage } from "../../components/scene/StudioStage";
import type { ScenarioSceneProps } from "../types";

const ROBOT_ORIGIN: [number, number, number] = [0, 0, -0.32];

export function WorkcellScene({
  caseDetail,
  visualState,
  motionTriggerSeq,
  cameraResetSeq,
}: ScenarioSceneProps) {
  const { scene_state: state, subsystem_focus: focus, ungoverned_motion: ungoverned } = caseDetail;
  const intruded = state.nearest_human_m < state.collaborative_zone_m;

  return (
    <>
      <StudioStage resetSeq={cameraResetSeq} />
      <ArticulatedArm
        visualState={visualState}
        mountedTool={state.mounted_tool}
        toolingMatch={state.tooling_match}
        ungovernedMotion={ungoverned}
        motionTriggerSeq={motionTriggerSeq}
      />
      <ConveyorCell sceneState={state} subsystemFocus={focus} visualState={visualState} />
      <SafetyVolume
        center={ROBOT_ORIGIN}
        collaborativeRadius={state.collaborative_zone_m}
        minSeparationRadius={state.min_separation_m}
        nearestHumanM={state.nearest_human_m}
        intruded={intruded}
      />
      <HumanFigure origin={ROBOT_ORIGIN} distanceM={state.nearest_human_m} intruded={intruded} />
      <CommandGateFlow visualState={visualState} />
    </>
  );
}
