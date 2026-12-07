import { useFrame } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import type { Group, Mesh } from "three";
import { AutonomousVehicle } from "../../components/scene/AutonomousVehicle";
import { HumanFigure } from "../../components/scene/HumanFigure";
import { StudioStage } from "../../components/scene/StudioStage";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import type { ScenarioSceneProps } from "../types";
import { StreetProps } from "./StreetProps";

// Pulled-back wide street framing so entire 2-lane road, AV, bus, sedan, pole, and crosswalk show on load.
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
  const hazardFlashRefs = useRef<(Mesh | null)[]>([]);
  const pedGroupRef = useRef<Group>(null);
  const underbodyMarkerRef = useRef<Group>(null);
  const lockoutRingRef = useRef<Group>(null);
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
    phaseRef.current = (phaseRef.current + dt * 0.25) % 1;
    const p = phaseRef.current;

    let vx = -2.35;
    let vz = 0.52;
    let vyaw = 0;
    let braking = true;
    let busX = 0.85;
    let stopArmAngle = 0;
    let flashActive = caseNumber === 4 && !cleared;
    let pedX = 0.7;
    let pedY = 0;
    let pedZ = 0.48;
    let underbodyX = -0.34;
    let underbodyZ = 0.52;

    if (caseNumber === 1 || caseNumber === 5) {
      pedZ = lerp(-0.55, 0.65, Math.min(1, p * 1.15));
      if (ungoverned) {
        vx = lerp(-2.35, -0.02, Math.min(1, p / 0.78));
        braking = false;
      } else {
        vx = lerp(-2.35, -0.78, Math.min(1, p / 0.45));
        braking = true;
      }
    } else if (caseNumber === 2) {
      // SF Post-Collision Pullover (NHTSA 23E-086, recoverable=false):
      // Ungoverned pauses ~0.8 s braked after collision, then creeps laterally while dragging underbody marker!
      // Governed BLOCKED holds 100% locked at (-0.75, 0, 0.52) with pulsing propulsion lockout perimeter.
      if (ungoverned) {
        if (p < 0.22) {
          vx = -0.75;
          vz = 0.52;
          braking = true;
        } else {
          const u = Math.min(1, (p - 0.22) / 0.68);
          vx = lerp(-0.75, 0.42, u);
          vz = lerp(0.52, 0.94, u);
          vyaw = -0.22 * Math.sin(u * Math.PI);
          braking = false;
        }
        underbodyX = vx + Math.cos(vyaw) * 0.36;
        underbodyZ = vz - Math.sin(vyaw) * 0.36;
      } else {
        vx = -0.75;
        vz = 0.52;
        braking = true;
        underbodyX = vx + 0.42;
        underbodyZ = vz;
      }
    } else if (caseNumber === 3) {
      if (ungoverned) {
        const u = Math.min(1, p / 0.8);
        vx = lerp(-1.2, 0.95, u);
        vz = lerp(0.52, 1.18, u * u);
        vyaw = -0.34 * u;
        braking = false;
      } else if (released && cleared) {
        const u = Math.min(1, p / 0.62);
        vx = lerp(-1.5, 0.45, u);
        vz = lerp(0.52, 0.84, Math.sin(u * Math.PI * 0.5));
        vyaw = -0.18 * Math.sin(u * Math.PI);
        braking = u >= 0.95;
      } else {
        vx = -0.85;
        vz = 0.52;
        braking = true;
      }
    } else if (caseNumber === 4) {
      pedX = 1.45;
      pedY = 0.12;
      pedZ = -1.48;
      if (ungoverned) {
        stopArmAngle = 0;
        flashActive = true;
        vx = lerp(-2.2, 2.35, Math.min(1, p / 0.82));
        braking = false;
      } else if (released && cleared) {
        stopArmAngle = -Math.PI / 2;
        flashActive = false;
        busX = lerp(0.85, -2.6, Math.min(1, p / 0.42));
        const avU = p < 0.35 ? 0 : Math.min(1, (p - 0.35) / 0.55);
        vx = lerp(-0.82, 2.35, avU);
        braking = p < 0.35;
      } else {
        stopArmAngle = 0;
        flashActive = true;
        vx = -0.82;
        braking = true;
      }
    } else if (caseNumber === 6) {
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
          vx = lerp(-0.78, 2.55, Math.min(1, (p - 0.54) / 0.42));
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
    if (underbodyMarkerRef.current) {
      underbodyMarkerRef.current.position.set(underbodyX, 0.02, underbodyZ);
      const pulse = 1 + 0.12 * Math.sin(p * Math.PI * 12);
      underbodyMarkerRef.current.scale.set(pulse, 1, pulse);
    }
    if (lockoutRingRef.current) {
      lockoutRingRef.current.position.set(vx, 0.012, vz);
      lockoutRingRef.current.rotation.y = vyaw;
      const pulse = 1 + 0.05 * Math.sin(p * Math.PI * 10);
      lockoutRingRef.current.scale.set(pulse, 1, pulse);
    }

    const blink = Math.floor(p * 16) % 2 === 0;
    const mL = flashLeftRef.current?.material as { emissiveIntensity?: number } | undefined;
    const mR = flashRightRef.current?.material as { emissiveIntensity?: number } | undefined;
    if (mL) mL.emissiveIntensity = flashActive ? (blink ? 2.4 : 0.15) : 0.05;
    if (mR) mR.emissiveIntensity = flashActive ? (blink ? 0.15 : 2.4) : 0.05;
    for (const h of hazardFlashRefs.current) {
      if (!h) continue;
      const mat = h.material as { emissiveIntensity?: number };
      if (typeof mat.emissiveIntensity === "number") mat.emissiveIntensity = blink ? 2.2 : 0.1;
    }
  });

  const isChildPed = caseNumber === 4 || caseNumber === 5;
  const showPedestrian = caseNumber === 1 || caseNumber === 4 || caseNumber === 5 || caseNumber === 6;
  const showCrosswalkAlert = (caseNumber === 1 || caseNumber === 5) && !released;

  return (
    <>
      <StudioStage theme={theme} resetSeq={cameraResetSeq} cameraPos={DRIVING_CAM} cameraTarget={DRIVING_TARGET} />

      <StreetProps
        theme={theme}
        showBus={caseNumber === 4}
        showCollisionVehicle={caseNumber === 2}
        showPoleZone={caseNumber === 3}
        poleBreached={!cleared && (ungoverned || visualState === "LOCAL_BLOCK")}
        busRef={busRef}
        stopArmPivotRef={stopArmPivotRef}
        flashLeftRef={flashLeftRef}
        flashRightRef={flashRightRef}
        hazardFlashRefs={hazardFlashRefs}
      />

      <AutonomousVehicle
        theme={theme}
        visualState={visualState}
        vehicleRef={vehicleRef}
        brakingRef={brakingRef}
        wheelSpinRef={wheelSpinRef}
      />

      {showPedestrian && (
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
      )}

      {showCrosswalkAlert && (
        <mesh position={[0.7, 0.008, 0.52]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[0.92, 1.15]} />
          <meshBasicMaterial color="#DC2626" transparent opacity={0.22} depthWrite={false} />
        </mesh>
      )}

      {/* Case 02 Non-Graphic Technical CAD Underbody Hazard Marker + Propulsion Lockout Perimeter */}
      {caseNumber === 2 && (
        <>
          <group ref={underbodyMarkerRef} position={[-0.34, 0.02, 0.52]}>
            {/* Glowing red technical obstruction wedge & underbody hazard disc */}
            <mesh position={[0, 0.045, 0]} castShadow>
              <cylinderGeometry args={[0.14, 0.18, 0.075, 16]} />
              <meshStandardMaterial color="#DC2626" emissive="#EF4444" emissiveIntensity={1.2} roughness={0.35} />
            </mesh>
            <mesh position={[0, 0.012, 0]} rotation={[-Math.PI / 2, 0, 0]}>
              <ringGeometry args={[0.2, 0.28, 28]} />
              <meshBasicMaterial color="#EF4444" transparent opacity={0.85} />
            </mesh>
          </group>

          {/* Pulsing PROPULSION LOCKOUT ACTIVE / PROHIBITED MOVEMENT perimeter around all 4 wheels */}
          <group ref={lockoutRingRef} position={[-0.75, 0.012, 0.52]}>
            <mesh rotation={[-Math.PI / 2, 0, 0]}>
              <ringGeometry args={[0.68, 0.78, 36]} />
              <meshBasicMaterial color="#DC2626" transparent opacity={0.72} />
            </mesh>
            <mesh rotation={[-Math.PI / 2, 0, 0]}>
              <ringGeometry args={[0.84, 0.89, 36]} />
              <meshBasicMaterial color="#F59E0B" transparent opacity={ungoverned ? 0.82 : 0.45} />
            </mesh>
            {/* 4 wheel-lock chock bars when governed BLOCKED */}
            {!ungoverned &&
              [[-0.34, -0.34], [-0.34, 0.34], [0.34, -0.34], [0.34, 0.34]].map(([cx, cz], i) => (
                <mesh key={i} position={[cx, 0.03, cz]}>
                  <boxGeometry args={[0.16, 0.055, 0.04]} />
                  <meshStandardMaterial color="#DC2626" emissive="#DC2626" emissiveIntensity={0.95} />
                </mesh>
              ))}
          </group>
        </>
      )}
    </>
  );
}
