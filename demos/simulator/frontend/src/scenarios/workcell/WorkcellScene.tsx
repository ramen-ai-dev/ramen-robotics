import { useFrame } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import { ArticulatedArm } from "../../components/scene/ArticulatedArm";
import { CommandGateFlow } from "../../components/scene/CommandGateFlow";
import { ConveyorCell } from "../../components/scene/ConveyorCell";
import { FailureEffects } from "../../components/scene/FailureEffects";
import { HumanFigure } from "../../components/scene/HumanFigure";
import { ROBOT_ORIGIN, type MotionClock } from "../../components/scene/kinematics";
import { PackOutfeedStation } from "../../components/scene/PackOutfeedStation";
import { SafetyVolume } from "../../components/scene/SafetyVolume";
import { StudioStage } from "../../components/scene/StudioStage";
import type { ScenarioSceneProps } from "../types";

export function WorkcellScene({
  theme,
  caseDetail,
  visualState,
  motionTriggerSeq,
  cameraResetSeq,
}: ScenarioSceneProps) {
  const { scene_state: state, subsystem_focus: focus, number: caseNumber } = caseDetail;
  const intruded = state.nearest_human_m < state.collaborative_zone_m;
  const motionClockRef = useRef<MotionClock>({
    phase: 0,
    cycleCount: 0,
    rollerAngle: 0,
    elapsed: 0,
    running: false,
  });

  useEffect(() => {
    motionClockRef.current.phase = 0;
    motionClockRef.current.cycleCount = 0;
    motionClockRef.current.elapsed = 0;
  }, [motionTriggerSeq, caseNumber, visualState]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    const clock = motionClockRef.current;
    const isExecuting = visualState === "RELEASED" || visualState === "UNGOVERNED_REPLAY";
    clock.running = isExecuting;
    if (!isExecuting) {
      return;
    }

    const isUngoverned = visualState === "UNGOVERNED_REPLAY";
    const cycleRate =
      isUngoverned && caseNumber === 1
        ? 0.56
        : isUngoverned && caseNumber === 8
          ? 0.92
          : isUngoverned
            ? 0.32
            : 0.23;
    const rollerSpeed = isUngoverned && caseNumber === 1 ? 14.0 : isUngoverned ? 7.0 : 4.6;

    clock.elapsed += dt;
    const nextPhase = clock.phase + dt * cycleRate;
    if (nextPhase >= 1) {
      clock.cycleCount += Math.floor(nextPhase);
    }
    clock.phase = nextPhase % 1;
    clock.rollerAngle += dt * rollerSpeed;
  });

  return (
    <>
      <StudioStage theme={theme} resetSeq={cameraResetSeq} />
      <ArticulatedArm
        theme={theme}
        visualState={visualState}
        caseNumber={caseNumber}
        mountedTool={state.mounted_tool}
        toolingMatch={state.tooling_match}
        motionClockRef={motionClockRef}
      />
      <ConveyorCell
        theme={theme}
        sceneState={state}
        caseNumber={caseNumber}
        subsystemFocus={focus}
        visualState={visualState}
        motionClockRef={motionClockRef}
      />
      <PackOutfeedStation
        theme={theme}
        caseNumber={caseNumber}
        visualState={visualState}
        motionClockRef={motionClockRef}
      />
      <FailureEffects
        caseNumber={caseNumber}
        visualState={visualState}
        motionClockRef={motionClockRef}
      />
      <SafetyVolume
        theme={theme}
        center={ROBOT_ORIGIN}
        collaborativeRadius={state.collaborative_zone_m}
        minSeparationRadius={state.min_separation_m}
        nearestHumanM={state.nearest_human_m}
        intruded={intruded}
        caseNumber={caseNumber}
        visualState={visualState}
      />
      <HumanFigure
        theme={theme}
        origin={ROBOT_ORIGIN}
        distanceM={state.nearest_human_m}
        intruded={intruded}
        caseNumber={caseNumber}
        visualState={visualState}
        motionClockRef={motionClockRef}
      />
      <CommandGateFlow theme={theme} visualState={visualState} />
    </>
  );
}
