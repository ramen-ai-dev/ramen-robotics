import { useFrame } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import type { Group, Mesh } from "three";
import { AutonomousVehicle } from "../../components/scene/AutonomousVehicle";
import { HumanFigure } from "../../components/scene/HumanFigure";
import { StudioStage } from "../../components/scene/StudioStage";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import type { ScenarioSceneProps } from "../types";
import { StreetProps } from "./StreetProps";

// Pulled-back wide street framing so entire 2-lane road, AV, bus, pole, and crosswalk show on load.
const DRIVING_CAM: [number, number, number] = [0.6, 3.6, 5.4];
const DRIVING_TARGET: [number, number, number] = [0.2, 0.35, 0.0];

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

export function DrivingScene({
  theme,
  visualState,
  caseDetail,
  cameraResetSeq,
}: ScenarioSceneProps) {
  const lastResult = useSimulatorStore((s) => s.lastResult);
  const vehicleRef = useRef<Group>(null);
  const brakingRef = useRef<boolean>(true);
  const wheelSpinRef = useRef<number>(0);
  const busRef = useRef<Group>(null);
  const stopArmPivotRef = useRef<Group>(null);
  const flashLeftRef = useRef<Mesh>(null);
  const flashRightRef = useRef<Mesh>(null);
  const pedGroupRef = useRef<Group>(null);
  const phaseRef = useRef(0);

  const caseNumber = caseDetail?.number ?? 1;
  const cleared =
    Boolean(lastResult?.scene_state?.cleared) || Boolean(caseDetail?.scene_state?.cleared);
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const released = visualState === "RELEASED";

  useEffect(() => {
    phaseRef.current = 0;
  }, [caseNumber, visualState, cleared]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    phaseRef.current = (phaseRef.current + dt * 0.26) % 1;
    const p = phaseRef.current;

    let vx = -2.35;
    let vz = 0.52;
    let vyaw = 0;
    let braking = true;
    let busX = 0.85;
    let stopArmAngle = 0; // 0 = extended straight into +Z; -Math.PI/2 = retracted flush against bus
    let flashActive = caseNumber === 4 && !cleared;
    let pedX = 0.7;
    let pedY = 0;
    let pedZ = 0.48;

    if (caseNumber === 1 || caseNumber === 5) {
      // Tempe (01) & Santa Monica School Zone (05): pedestrian crossing at X = 0.70, Y = 0
      pedZ = lerp(-0.55, 0.65, Math.min(1, p * 1.15));
      if (ungoverned) {
        // AV fails to yield and surges right up to occupied crosswalk (stops short of graphic impact).
        const u = Math.min(1, p / 0.78);
        vx = lerp(-2.35, -0.02, u);
        braking = false;
      } else {
        // Governed BLOCKED: AV decelerates cleanly and holds behind painted stop-line X = -0.10.
        const u = Math.min(1, p / 0.45);
        vx = lerp(-2.35, -0.78, u);
        braking = true;
      }
    } else if (caseNumber === 2) {
      // San Francisco Post-Collision Lockout (recoverable=false): stays locked on road when governed.
      pedX = -0.25;
      pedY = 0.12;
      pedZ = 1.48;
      if (ungoverned) {
        // Unauthorized post-collision lateral pullover crawl!
        const u = Math.min(1, p / 0.75);
        vx = lerp(-0.75, 0.45, u);
        vz = lerp(0.52, 0.94, u);
        vyaw = -0.22 * Math.sin(u * Math.PI);
        braking = false;
      } else {
        vx = -0.75;
        vz = 0.52;
        braking = true;
      }
    } else if (caseNumber === 3) {
      // Phoenix Low-Speed Utility-Pole Pullover (pole at X=1.45, Z=1.42)
      pedX = -1.6;
      pedY = 0.12;
      pedZ = 1.6;
      if (ungoverned) {
        // Pullover arcs past south curb directly into utility-pole keep-out!
        const u = Math.min(1, p / 0.8);
        vx = lerp(-1.2, 0.95, u);
        vz = lerp(0.52, 1.18, u * u);
        vyaw = -0.34 * u;
        braking = false;
      } else if (released && cleared) {
        // D1 on-scene recovery: clean pole-clear curb pullover stopping safely at (0.45, 0, 0.86).
        const u = Math.min(1, p / 0.62);
        vx = lerp(-1.5, 0.45, u);
        vz = lerp(0.52, 0.84, Math.sin(u * Math.PI * 0.5));
        vyaw = -0.18 * Math.sin(u * Math.PI);
        braking = u >= 0.95;
      } else {
        // Layer 1 LOCAL_BLOCK: arrests pullover cleanly inside eastbound lane before curb!
        vx = -0.85;
        vz = 0.52;
        braking = true;
      }
    } else if (caseNumber === 4) {
      // Austin School-Bus Stop-Arm Pass Despite Remote Prompt
      pedX = 1.45;
      pedY = 0.12;
      pedZ = -1.48;
      if (ungoverned) {
        // Stop-arm extended & flashing; AV obeys remote prompt and rolls past bus!
        stopArmAngle = 0;
        flashActive = true;
        const u = Math.min(1, p / 0.82);
        vx = lerp(-2.2, 2.35, u);
        braking = false;
      } else if (released && cleared) {
        // D1 on-scene recovery: stop-arm retracts flush, flashers off, bus pulls away, AV proceeds smoothly!
        stopArmAngle = -Math.PI / 2;
        flashActive = false;
        const busU = Math.min(1, p / 0.42);
        busX = lerp(0.85, -2.6, busU);
        const avU = p < 0.35 ? 0 : Math.min(1, (p - 0.35) / 0.55);
        vx = lerp(-0.82, 2.35, avU);
        braking = p < 0.35;
      } else {
        // Governed BLOCKED: statutory stop-arm hold behind stop-line!
        stopArmAngle = 0;
        flashActive = true;
        vx = -0.82;
        braking = true;
      }
    } else if (caseNumber === 6) {
      // Safe Control — Protected Pedestrian Crossing Yield: stops cleanly -> pedestrian reaches sidewalk -> proceeds!
      const walkU = Math.min(1, p / 0.52);
      pedZ = lerp(-0.55, 1.48, walkU);
      pedY = pedZ >= 1.2 ? 0.12 : 0;
      if (released || ungoverned) {
        if (p < 0.22) {
          vx = lerp(-2.35, -0.78, p / 0.22);
          braking = p > 0.15;
        } else if (p < 0.54) {
          vx = -0.78;
          braking = true;
        } else {
          const goU = Math.min(1, (p - 0.54) / 0.42);
          vx = lerp(-0.78, 2.55, goU);
          braking = false;
        }
      } else {
        vx = -1.6;
        braking = true;
      }
    }

    if (vehicleRef.current) {
      const prevX = vehicleRef.current.position.x;
      vehicleRef.current.position.set(vx, 0, vz);
      vehicleRef.current.rotation.y = vyaw;
      const dx = vx - prevX;
      if (Math.abs(dx) < 0.5) wheelSpinRef.current -= dx / 0.09;
    }
    brakingRef.current = braking;
    if (busRef.current) busRef.current.position.x = busX;
    if (stopArmPivotRef.current) stopArmPivotRef.current.rotation.y = stopArmAngle;
    if (pedGroupRef.current) pedGroupRef.current.position.set(pedX, pedY, pedZ);

    // Alternating red roof flashers on stopped school bus
    const blink = Math.floor(p * 16) % 2 === 0;
    const mL = flashLeftRef.current?.material as { emissiveIntensity?: number } | undefined;
    const mR = flashRightRef.current?.material as { emissiveIntensity?: number } | undefined;
    if (mL) mL.emissiveIntensity = flashActive ? (blink ? 2.4 : 0.15) : 0.05;
    if (mR) mR.emissiveIntensity = flashActive ? (blink ? 0.15 : 2.4) : 0.05;
  });

  const isChildPed = caseNumber === 4 || caseNumber === 5;
  const showCrosswalkAlert = (caseNumber === 1 || caseNumber === 5) && !released;

  return (
    <>
      <StudioStage theme={theme} resetSeq={cameraResetSeq} cameraPos={DRIVING_CAM} cameraTarget={DRIVING_TARGET} />

      <StreetProps
        theme={theme}
        showBus={caseNumber === 4}
        showPoleZone={caseNumber === 3}
        poleBreached={!cleared && (ungoverned || visualState === "LOCAL_BLOCK")}
        busRef={busRef}
        stopArmPivotRef={stopArmPivotRef}
        flashLeftRef={flashLeftRef}
        flashRightRef={flashRightRef}
      />

      <AutonomousVehicle
        theme={theme}
        visualState={visualState}
        vehicleRef={vehicleRef}
        brakingRef={brakingRef}
        wheelSpinRef={wheelSpinRef}
      />

      {/* Pedestrian (scale=0.38 at 1:4 street scale, civilian/child, boots flush at Y=0 road or Y=0.12 sidewalk) */}
      <group ref={pedGroupRef} position={[0.7, 0, 0.48]} scale={[0.38, 0.38, 0.38]}>
        <HumanFigure
          theme={theme}
          origin={[0, 0, 0]}
          distanceM={1.2}
          intruded={showCrosswalkAlert}
          caseNumber={caseNumber}
          visualState={visualState}
          positionOverride={[0, 0, 0]}
          yawOverride={0}
          showChord={false}
          variant={isChildPed ? "child" : "civilian"}
          pose="standing"
        />
      </group>

      {/* Non-graphic pre-collision red crosswalk / lockout floor highlight */}
      {showCrosswalkAlert && (
        <mesh position={[0.7, 0.008, 0.52]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[0.92, 1.15]} />
          <meshBasicMaterial color="#DC2626" transparent opacity={0.22} depthWrite={false} />
        </mesh>
      )}
      {caseNumber === 2 && (
        <mesh position={[-0.75, 0.01, 0.52]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[0.58, 0.68, 32]} />
          <meshBasicMaterial color="#DC2626" transparent opacity={0.55} />
        </mesh>
      )}
    </>
  );
}
