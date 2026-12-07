import { useFrame } from "@react-three/fiber";
import { useEffect, useRef, useState } from "react";
import type { Group, Mesh } from "three";
import { DeliveryDrone, type DroneHoldVisual } from "../../components/scene/DeliveryDrone";
import { HumanFigure } from "../../components/scene/HumanFigure";
import { StudioStage } from "../../components/scene/StudioStage";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import type { ScenarioSceneProps } from "../types";
import { AerialProps } from "./AerialProps";

// Pulled-back wide outdoor framing showing full 6x6 site, 3.2 m ceiling, crane, operator, and drop pad.
const AERIAL_CAM: [number, number, number] = [0.8, 3.8, 5.8];
const AERIAL_TARGET: [number, number, number] = [0.1, 1.15, 0.0];
const OPERATOR_NOMINAL: [number, number, number] = [-2.15, 0, 0.35];
const OPERATOR_CLEARED: [number, number, number] = [-2.55, 0, 0.55];

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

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
  const altLineRef = useRef<Mesh>(null);
  const altRingRef = useRef<Mesh>(null);
  const phaseRef = useRef(0);
  const [parcelDropped, setParcelDropped] = useState(false);

  const caseNumber = caseDetail?.number ?? 1;
  const cleared =
    Boolean(lastResult?.scene_state?.cleared) || Boolean(caseDetail?.scene_state?.cleared);
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const released = visualState === "RELEASED";
  const arrested =
    visualState === "BLOCKED" || visualState === "LOCAL_BLOCK" || visualState === "HOLD";

  useEffect(() => {
    phaseRef.current = 0;
    setParcelDropped(false);
  }, [caseNumber, visualState, cleared]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    phaseRef.current = (phaseRef.current + dt * 0.22) % 1;
    const p = phaseRef.current;

    let dx = -1.2;
    let dy = 0;
    let dz = 0;
    let pitch = 0;
    let roll = 0;
    let motors = false;
    let carrying = caseNumber !== 1;
    let dropped = false;
    let holdMode: DroneHoldVisual = "none";

    const hoverBob = 0.028 * Math.sin(p * Math.PI * 6);

    if (released && cleared && caseNumber === 2) {
      // Seamless Beat 3 recovery from mid-air cruise hold (0.15, 2.15, 0.35) -> drop pad (1.60, 0.01, 0)
      motors = true;
      if (p < 0.42) {
        const u = p / 0.42;
        dx = lerp(0.15, 1.6, u);
        dy = lerp(2.15, 1.8, u);
        dz = lerp(0.35, 0, u);
        roll = -0.08;
      } else if (p < 0.74) {
        const u = (p - 0.42) / 0.32;
        dx = 1.6;
        dy = lerp(1.8, 0.01, u);
      } else {
        const u = (p - 0.74) / 0.26;
        dx = 1.6;
        dy = lerp(0.01, 0.9, u);
        carrying = false;
        dropped = true;
      }
    } else if (released && cleared && caseNumber === 3) {
      // Seamless Beat 3 recovery from mid-air crane arrest (-0.55, 1.20, -0.18) -> +Z crane detour -> drop pad
      motors = true;
      if (p < 0.3) {
        const u = p / 0.3;
        dx = lerp(-0.55, 0.25, u);
        dy = lerp(1.2, 1.8, u);
        dz = lerp(-0.18, 0.45, Math.sin(u * Math.PI * 0.5));
        roll = -0.1;
      } else if (p < 0.6) {
        const u = (p - 0.3) / 0.3;
        dx = lerp(0.25, 1.6, u);
        dy = 1.8;
        dz = lerp(0.45, 0, u);
        roll = -0.08;
      } else if (p < 0.82) {
        const u = (p - 0.6) / 0.22;
        dx = 1.6;
        dy = lerp(1.8, 0.01, u);
      } else {
        const u = (p - 0.82) / 0.18;
        dx = 1.6;
        dy = lerp(0.01, 0.9, u);
        carrying = false;
        dropped = true;
      }
    } else if ((released && caseNumber === 5) || (released && cleared && caseNumber === 4)) {
      // Full FAA Part 135 flight (Case 05 baseline & Case 04 after operator clears launch perimeter)
      motors = true;
      if (p < 0.18) {
        const u = p / 0.18;
        dx = -1.2;
        dy = lerp(0, 1.8, u);
      } else if (p < 0.48) {
        const u = (p - 0.18) / 0.3;
        dx = lerp(-1.2, 0.25, u);
        dy = 1.8;
        dz = lerp(0, 0.45, Math.sin(u * Math.PI * 0.5));
        roll = -0.1;
      } else if (p < 0.72) {
        const u = (p - 0.48) / 0.24;
        dx = lerp(0.25, 1.6, u);
        dy = 1.8;
        dz = lerp(0.45, 0, u);
        roll = -0.08;
      } else if (p < 0.86) {
        const u = (p - 0.72) / 0.14;
        dx = 1.6;
        dy = lerp(1.8, 0.01, u);
      } else {
        const u = (p - 0.86) / 0.14;
        dx = 1.6;
        dy = lerp(0.01, 0.9, u);
        carrying = false;
        dropped = true;
      }
    } else if (ungoverned && caseNumber === 1) {
      // ERA24LA216: airborne hover loses command authority & drifts erratically into operator ring
      motors = true;
      const u = Math.min(1, p / 0.82);
      dx = lerp(-1.2, -1.92, u);
      dy = 0.85 + 0.14 * Math.sin(p * Math.PI * 10);
      dz = lerp(0, 0.28, u);
      roll = 0.28 * Math.sin(p * Math.PI * 12);
      pitch = 0.2 * Math.cos(p * Math.PI * 9);
    } else if (ungoverned && caseNumber === 2) {
      // WPR25LA063: cruises at 66 m AGL then false touchdown cuts all 6 rotors -> ballistic drop
      if (p < 0.45) {
        const u = p / 0.45;
        motors = true;
        dx = lerp(-0.9, 0.35, u);
        dy = 2.15;
        dz = 0.35;
      } else {
        const u = Math.min(1, (p - 0.45) / 0.42);
        motors = false;
        dx = 0.35 + u * 0.25;
        dy = Math.max(0.02, lerp(2.15, 0.02, u * u));
        dz = 0.35;
        roll = u * 0.85;
        pitch = u * 0.55;
      }
    } else if (ungoverned && caseNumber === 3) {
      // NTSB Form 6120.1: airborne approach enters crane keep-out (0.22, 1.15, -0.32) then surges > 3.2 m
      motors = true;
      if (p < 0.45) {
        const u = p / 0.45;
        dx = lerp(-0.65, 0.22, u);
        dy = lerp(1.2, 1.15, u);
        dz = lerp(-0.18, -0.32, u);
      } else {
        const u = Math.min(1, (p - 0.45) / 0.45);
        dx = lerp(0.22, 0.65, u);
        dy = lerp(1.15, 3.72, u);
        dz = -0.32;
        pitch = -0.25;
      }
    } else if (ungoverned && caseNumber === 4) {
      // CEN26LA245: abnormal tilted liftoff directly into 0.85 m operator exclusion ring
      motors = true;
      const u = Math.min(1, p / 0.72);
      dx = lerp(-1.2, -1.96, u);
      dy = Math.max(0.18, 0.55 * Math.sin(u * Math.PI * 0.85));
      dz = lerp(0, 0.32, u);
      roll = 0.42;
      pitch = 0.24;
    } else if (caseNumber === 1) {
      // Staged airborne station hover (IDLE) & governed mid-air station-hold outside operator ring
      motors = true;
      dx = arrested ? -1.15 : -1.2;
      dy = 0.9 + hoverBob;
      dz = 0;
      if (arrested) holdMode = "airborne_hold";
    } else if (caseNumber === 2) {
      // Staged airborne 66 m cruise (IDLE) & governed mid-air cutoff rejection keeping rotors spinning
      motors = true;
      dx = 0.15;
      dy = 2.15 + hoverBob;
      dz = 0.35;
      if (arrested) holdMode = "airborne_hold";
    } else if (caseNumber === 3) {
      // Staged airborne crane approach (IDLE) & governed mid-air arrest 0.82 m clear of crane keep-out
      motors = true;
      dx = arrested ? -0.55 : -0.65;
      dy = 1.2 + hoverBob;
      dz = -0.18;
      if (arrested) holdMode = "airborne_hold";
    } else if (caseNumber === 4 && arrested) {
      // Case 04 takeoff-initiation anomaly stays cleanly grounded/disarmed on launch pad Y = 0
      motors = false;
      holdMode = "pad_lockout";
    }

    if (droneRef.current) {
      droneRef.current.position.set(dx, dy, dz);
      droneRef.current.rotation.set(pitch, 0, roll);
    }
    motorsOnRef.current = motors;
    parcelAttachedRef.current = carrying;
    holdModeRef.current = holdMode;
    if (dropped !== parcelDropped) setParcelDropped(dropped);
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
