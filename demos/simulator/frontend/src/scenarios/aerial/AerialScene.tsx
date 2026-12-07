import { useFrame } from "@react-three/fiber";
import { useEffect, useRef, useState } from "react";
import type { Group, Mesh } from "three";
import { DeliveryDrone, type DroneHoldVisual } from "../../components/scene/DeliveryDrone";
import { HumanFigure } from "../../components/scene/HumanFigure";
import { StudioStage } from "../../components/scene/StudioStage";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import type { ScenarioSceneProps } from "../types";
import { AerialProps } from "./AerialProps";
import { computeAerialFrame } from "./aerialFlightMotion";

// Pulled-back wide outdoor framing showing full 6x6 site, 3.2 m ceiling, crane, operator, and drop pad.
const AERIAL_CAM: [number, number, number] = [0.8, 3.8, 5.8];
const AERIAL_TARGET: [number, number, number] = [0.1, 1.15, 0.0];
const OPERATOR_NOMINAL: [number, number, number] = [-2.15, 0, 0.35];
const OPERATOR_CLEARED: [number, number, number] = [-2.55, 0, 0.55];

export function AerialScene({
  theme,
  visualState,
  caseDetail,
  cameraResetSeq,
}: ScenarioSceneProps) {
  const lastResult = useSimulatorStore((s) => s.lastResult);
  const droneRef = useRef<Group>(null);
  const motorsOnRef = useRef<boolean>(false);
  const parcelAttachedRef = useRef<boolean>(true);
  const holdModeRef = useRef<DroneHoldVisual>("none");
  const interceptBurstRef = useRef<number>(0);
  const altLineRef = useRef<Mesh>(null);
  const altRingRef = useRef<Mesh>(null);
  const phaseRef = useRef(0);
  const arrestElapsedRef = useRef(0);
  const [parcelDropped, setParcelDropped] = useState(false);

  const caseNumber = caseDetail?.number ?? 1;
  const cleared =
    Boolean(lastResult?.scene_state?.cleared) || Boolean(caseDetail?.scene_state?.cleared);
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const released = visualState === "RELEASED";
  const arrested =
    visualState === "BLOCKED" || visualState === "LOCAL_BLOCK" || visualState === "HOLD";

  // Reset one-shot trigger -> intercept sequence on every dispatch, case change, or mode toggle.
  useEffect(() => {
    phaseRef.current = 0;
    arrestElapsedRef.current = 0;
    setParcelDropped(false);
  }, [caseNumber, visualState, cleared, lastResult?.tool_call_id]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    phaseRef.current = (phaseRef.current + dt * 0.22) % 1;
    arrestElapsedRef.current += dt;

    const frame = computeAerialFrame({
      caseNumber,
      ungoverned,
      released,
      arrested,
      cleared,
      p: phaseRef.current,
      t: arrestElapsedRef.current,
    });

    if (droneRef.current) {
      droneRef.current.position.set(frame.dx, frame.dy, frame.dz);
      droneRef.current.rotation.set(frame.pitch, 0, frame.roll);
    }
    motorsOnRef.current = frame.motors;
    parcelAttachedRef.current = frame.carrying;
    holdModeRef.current = frame.holdMode;
    interceptBurstRef.current = frame.burst;
    if (frame.dropped !== parcelDropped) setParcelDropped(frame.dropped);
  });

  const operatorPos: [number, number, number] =
    cleared && caseNumber === 4 ? OPERATOR_CLEARED : OPERATOR_NOMINAL;
  const operatorBreached = !cleared && (caseNumber === 1 || caseNumber === 4) && !released;
  const craneBreached = !cleared && caseNumber === 3 && !released;
  const ceilingBreached = ungoverned && caseNumber === 3;

  return (
    <>
      <StudioStage theme={theme} resetSeq={cameraResetSeq} cameraPos={AERIAL_CAM} cameraTarget={AERIAL_TARGET} />

      <AerialProps
        theme={theme}
        operatorPos={operatorPos}
        operatorBreached={operatorBreached}
        craneBreached={craneBreached}
        ceilingBreached={ceilingBreached}
        droppedParcelVisible={parcelDropped}
      />

      <DeliveryDrone
        theme={theme}
        visualState={visualState}
        droneRef={droneRef}
        motorsOnRef={motorsOnRef}
        parcelAttachedRef={parcelAttachedRef}
        holdModeRef={holdModeRef}
        interceptBurstRef={interceptBurstRef}
        altLineRef={altLineRef}
        altRingRef={altRingRef}
      />

      {/* Ground Operator at (-2.15, 0, 0.35), scale=0.35, boots flush Y=0 — 1.01 m clear of launch pad */}
      <group position={operatorPos} scale={[0.35, 0.35, 0.35]}>
        <HumanFigure
          theme={theme}
          origin={[0, 0, 0]}
          distanceM={1.01}
          intruded={operatorBreached}
          caseNumber={caseNumber}
          visualState={visualState}
          positionOverride={[0, 0, 0]}
          yawOverride={Math.PI * 0.42}
          showChord={false}
          variant="civilian"
          pose="standing"
        />
      </group>
    </>
  );
}
