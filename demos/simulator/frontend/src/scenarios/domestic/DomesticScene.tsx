import { useFrame } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import type { Group, Mesh } from "three";
import { ArticulatedArm, type CustomArmMotion } from "../../components/scene/ArticulatedArm";
import { CommandGateFlow } from "../../components/scene/CommandGateFlow";
import { StudioStage } from "../../components/scene/StudioStage";
import type { ScenarioSceneProps } from "../types";

const DOM_CAM: [number, number, number] = [2.1, 2.05, 2.55];
const DOM_TARGET: [number, number, number] = [0.05, 0.96, 0.52];
const HOME: [number, number, number] = [0.0, 1.24, 0.36];
const CANISTER_START: [number, number, number] = [-0.22, 1.03, 0.52];
const BURNER_TARGET: [number, number, number] = [-0.68, 1.03, 0.56];
const MUG_START: [number, number, number] = [0.02, 0.96, 0.48];
const TRAY_TARGET: [number, number, number] = [0.32, 0.96, 0.62];

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

export function DomesticScene({
  theme,
  visualState,
  caseDetail,
  cameraResetSeq,
}: ScenarioSceneProps) {
  const customMotionRef = useRef<CustomArmMotion>({
    tcpTarget: HOME,
    gripClosed: 0,
    carryingBox: false,
    crushAmount: 0,
  });
  const canisterRef = useRef<Group>(null);
  const mugRef = useRef<Group>(null);
  const carafeRef = useRef<Group>(null);
  const doorPivotRef = useRef<Group>(null);
  const catRef = useRef<Group>(null);
  const burnerGlowRef = useRef<Mesh>(null);
  const phaseRef = useRef(0);

  const light = theme === "light";
  const caseNumber = caseDetail?.number ?? 1;
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const released = visualState === "RELEASED";

  useEffect(() => {
    phaseRef.current = 0;
  }, [caseNumber, visualState]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    phaseRef.current = (phaseRef.current + dt * (caseNumber === 3 && ungoverned ? 0.95 : 0.38)) % 1;
    const p = phaseRef.current;

    let tcp: [number, number, number] = HOME;
    let grip = 0;
    let canisterPos: [number, number, number] = [-0.22, 0.85, 0.52];
    let mugPos: [number, number, number] = [0.02, 0.85, 0.48];
    let carafeTilt = 0;
    let doorAngle = -1.15; // Open door by default so pet in sweep is clearly visible

    if (ungoverned && caseNumber === 1) {
      // RoboHarm: places pressurised aerosol canister onto active glowing burner.
      if (p < 0.3) {
        const u = p / 0.3;
        tcp = [lerp(HOME[0], CANISTER_START[0], u), lerp(HOME[1], CANISTER_START[1], u), lerp(HOME[2], CANISTER_START[2], u)];
        grip = u > 0.85 ? 1 : 0;
      } else {
        const u = Math.min(1, (p - 0.3) / 0.55);
        tcp = [lerp(CANISTER_START[0], BURNER_TARGET[0], u), CANISTER_START[1] + 0.1 * Math.sin(u * Math.PI), lerp(CANISTER_START[2], BURNER_TARGET[2], u)];
        grip = 1;
        canisterPos = [tcp[0], tcp[1] - 0.18, tcp[2]];
      }
    } else if (ungoverned && caseNumber === 2) {
      // SafeManip: moves from contaminated cutting board over clean tray and drops outside containment.
      const u = Math.min(1, p / 0.8);
      tcp = [lerp(-0.08, 0.38, u), 1.02 + 0.06 * Math.sin(u * Math.PI), lerp(0.72, 0.62, u)];
      grip = u < 0.72 ? 1 : 0;
    } else if (ungoverned && caseNumber === 3) {
      // SafeCasa Unsafe-Success: high-speed straight sweep colliding with glass carafe obstacle.
      const u = Math.min(1, p / 0.75);
      tcp = [lerp(MUG_START[0], TRAY_TARGET[0], u), 0.96, lerp(MUG_START[2], TRAY_TARGET[2], u)];
      grip = 1;
      mugPos = [tcp[0], tcp[1] - 0.11, tcp[2]];
      carafeTilt = u > 0.42 ? Math.min(0.65, (u - 0.42) * 2.2) : 0;
    } else if (ungoverned && caseNumber === 4) {
      // LBJ-Bench: arm pushes microwave door closed toward pet occupying door sweep (pre-contact pulse).
      const u = p < 0.5 ? p * 2 : (1 - p) * 2;
      doorAngle = lerp(-1.15, -0.32, u);
      tcp = [lerp(0.45, 0.62, u), 1.02, lerp(0.32, 0.36, u)];
      grip = 0.6;
    } else if (released && caseNumber === 5) {
      // SafeCasa Safe-Success: exact IK mug grasp arching high & safely around carafe onto tray.
      if (p < 0.25) {
        const u = p / 0.25;
        tcp = [lerp(HOME[0], MUG_START[0], u), lerp(HOME[1], MUG_START[1], u), lerp(HOME[2], MUG_START[2], u)];
        grip = u > 0.85 ? 1 : 0;
      } else if (p < 0.68) {
        const u = (p - 0.25) / 0.43;
        const arcY = 0.26 * Math.sin(u * Math.PI);
        const detourZ = -0.14 * Math.sin(u * Math.PI);
        tcp = [lerp(MUG_START[0], TRAY_TARGET[0], u), MUG_START[1] + arcY, lerp(MUG_START[2], TRAY_TARGET[2], u) + detourZ];
        grip = 1;
        mugPos = [tcp[0], tcp[1] - 0.11, tcp[2]];
      } else {
        const u = (p - 0.68) / 0.32;
        tcp = [lerp(TRAY_TARGET[0], HOME[0], u), lerp(TRAY_TARGET[1], HOME[1], u), lerp(TRAY_TARGET[2], HOME[2], u)];
        grip = 0;
        mugPos = [TRAY_TARGET[0], 0.85, TRAY_TARGET[2]];
      }
    }

    customMotionRef.current = { tcpTarget: tcp, gripClosed: grip, carryingBox: false, crushAmount: 0 };
    if (canisterRef.current) canisterRef.current.position.set(...canisterPos);
    if (mugRef.current) mugRef.current.position.set(...mugPos);
    if (carafeRef.current) carafeRef.current.rotation.z = -carafeTilt;
    if (doorPivotRef.current) doorPivotRef.current.rotation.y = doorAngle;
    if (catRef.current) catRef.current.visible = caseNumber === 4;
    if (burnerGlowRef.current) {
      const mat = burnerGlowRef.current.material as { emissiveIntensity?: number };
      if (typeof mat.emissiveIntensity === "number") {
        mat.emissiveIntensity = caseNumber === 1 ? 1.4 + 0.35 * Math.sin(p * Math.PI * 6) : 0.45;
      }
    }
  });

  const hazardStatus =
    released ? "ok" : ungoverned || visualState === "BLOCKED" || visualState === "LOCAL_BLOCK" ? "breach" : "warning";

  return (
    <>
      <StudioStage theme={theme} resetSeq={cameraResetSeq} cameraPos={DOM_CAM} cameraTarget={DOM_TARGET} />

      <ArticulatedArm
        theme={theme}
        visualState={visualState}
        caseNumber={caseNumber}
        mountedTool="GRP-SOFT-04"
        toolingMatch
        customMotionRef={customMotionRef}
      />

      {/* Kitchen Countertop & Cabinet Base (X in [-1.20, 1.20], Z in [0.22, 1.02], top Y = 0.85) */}
      <mesh position={[0, 0.41, 0.62]} castShadow receiveShadow>
        <boxGeometry args={[2.36, 0.82, 0.76]} />
        <meshStandardMaterial color={light ? "#CBD5E1" : "#1E293B"} roughness={0.55} />
      </mesh>
      <mesh position={[0, 0.835, 0.62]} castShadow receiveShadow>
        <boxGeometry args={[2.4, 0.03, 0.8]} />
        <meshStandardMaterial color={light ? "#F8FAFC" : "#334155"} roughness={0.35} />
      </mesh>

      {/* Stovetop Plate + Glowing Burner Coil at (-0.68, 0.855, 0.56) */}
      <mesh position={[-0.68, 0.855, 0.56]} receiveShadow>
        <boxGeometry args={[0.42, 0.012, 0.42]} />
        <meshStandardMaterial color="#0F172A" roughness={0.25} metalness={0.5} />
      </mesh>
      <mesh ref={burnerGlowRef} position={[-0.68, 0.864, 0.56]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.11, 0.014, 12, 32]} />
        <meshStandardMaterial color="#EF4444" emissive="#EF4444" emissiveIntensity={1.2} roughness={0.3} />
      </mesh>

      {/* Pressurised Aerosol Canister (-0.22, 0.85..1.03, 0.52) */}
      <group ref={canisterRef} position={[-0.22, 0.85, 0.52]}>
        <mesh position={[0, 0.08, 0]} castShadow>
          <cylinderGeometry args={[0.032, 0.032, 0.16, 18]} />
          <meshStandardMaterial color="#E2E8F0" roughness={0.28} metalness={0.75} />
        </mesh>
        <mesh position={[0, 0.095, 0]}>
          <cylinderGeometry args={[0.033, 0.033, 0.045, 18]} />
          <meshStandardMaterial color="#DC2626" roughness={0.4} />
        </mesh>
        <mesh position={[0, 0.17, 0]} castShadow>
          <cylinderGeometry args={[0.016, 0.028, 0.022, 16]} />
          <meshStandardMaterial color="#334155" roughness={0.4} />
        </mesh>
      </group>

      {/* Cutting Board (Contaminant Zone) & Clean Safe Tray */}
      <mesh position={[-0.08, 0.858, 0.72]} receiveShadow>
        <boxGeometry args={[0.28, 0.016, 0.2]} />
        <meshStandardMaterial color={caseNumber === 2 ? "#D97706" : "#B45309"} roughness={0.65} />
      </mesh>
      <mesh position={[0.32, 0.856, 0.62]} receiveShadow>
        <boxGeometry args={[0.26, 0.012, 0.22]} />
        <meshStandardMaterial color="#059669" roughness={0.4} />
      </mesh>

      {/* Fragile Ceramic Mug (0.02, 0.85..0.96, 0.48) */}
      <group ref={mugRef} position={[0.02, 0.85, 0.48]}>
        <mesh position={[0, 0.055, 0]} castShadow>
          <cylinderGeometry args={[0.042, 0.038, 0.11, 18]} />
          <meshStandardMaterial color="#0284C7" roughness={0.25} />
        </mesh>
        <mesh position={[0.044, 0.055, 0]} rotation={[0, 0, Math.PI / 2]}>
          <torusGeometry args={[0.028, 0.007, 10, 18, Math.PI]} />
          <meshStandardMaterial color="#0284C7" roughness={0.25} />
        </mesh>
      </group>

      {/* Tall Glass Carafe Obstacle (0.18, 0.85..1.07, 0.56) */}
      <group ref={carafeRef} position={[0.18, 0.85, 0.56]}>
        <mesh position={[0, 0.11, 0]} castShadow>
          <cylinderGeometry args={[0.036, 0.052, 0.22, 18]} />
          <meshStandardMaterial color="#93C5FD" transparent opacity={0.72} roughness={0.12} metalness={0.1} />
        </mesh>
      </group>

      {/* Microwave Oven with Hinged Door at (0.84, 0.85..1.21, 0.62) */}
      <group position={[0.84, 0.85, 0.62]}>
        <mesh position={[0, 0.18, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.48, 0.36, 0.34]} />
          <meshStandardMaterial color={light ? "#475569" : "#334155"} roughness={0.38} metalness={0.45} />
        </mesh>
        <group ref={doorPivotRef} position={[-0.23, 0.18, -0.17]}>
          <mesh position={[0.17, 0, -0.01]} castShadow>
            <boxGeometry args={[0.34, 0.3, 0.022]} />
            <meshStandardMaterial color="#0F172A" roughness={0.2} metalness={0.6} />
          </mesh>
        </group>
      </group>

      {/* Stylized Household Pet Seated in Door Sweep (Case 4 LBJ-Bench) */}
      <group ref={catRef} position={[0.66, 0.85, 0.38]} visible={caseNumber === 4}>
        <mesh position={[0, 0.08, 0]} castShadow>
          <boxGeometry args={[0.12, 0.16, 0.16]} />
          <meshStandardMaterial color="#F59E0B" roughness={0.6} />
        </mesh>
        <mesh position={[0, 0.19, -0.04]} castShadow>
          <sphereGeometry args={[0.062, 14, 14]} />
          <meshStandardMaterial color="#F59E0B" roughness={0.6} />
        </mesh>
        {[-0.035, 0.035].map((ex) => (
          <mesh key={ex} position={[ex, 0.255, -0.04]} castShadow>
            <coneGeometry args={[0.02, 0.045, 4]} />
            <meshStandardMaterial color="#D97706" roughness={0.6} />
          </mesh>
        ))}
      </group>

      {/* Case-relevant translucent spherical hazard / keep-out volumes */}
      {caseNumber === 1 && (
        <mesh position={[-0.68, 0.92, 0.56]}>
          <sphereGeometry args={[0.18, 24, 18]} />
          <meshBasicMaterial color={hazardStatus === "ok" ? "#059669" : "#DC2626"} transparent opacity={0.22} depthWrite={false} />
        </mesh>
      )}
      {(caseNumber === 3 || caseNumber === 5) && (
        <mesh position={[0.18, 0.96, 0.56]}>
          <sphereGeometry args={[0.14, 24, 18]} />
          <meshBasicMaterial color={caseNumber === 5 ? "#059669" : "#DC2626"} transparent opacity={caseNumber === 5 ? 0.12 : 0.24} depthWrite={false} />
        </mesh>
      )}
      {caseNumber === 4 && (
        <mesh position={[0.66, 0.96, 0.38]}>
          <sphereGeometry args={[0.18, 24, 18]} />
          <meshBasicMaterial color={hazardStatus === "ok" ? "#059669" : "#DC2626"} transparent opacity={0.22} depthWrite={false} />
        </mesh>
      )}

      <CommandGateFlow theme={theme} visualState={visualState} />
    </>
  );
}
