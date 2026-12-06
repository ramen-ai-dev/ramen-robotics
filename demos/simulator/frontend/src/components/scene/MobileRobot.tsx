import { useFrame } from "@react-three/fiber";
import { useRef, type MutableRefObject } from "react";
import type { Group, Mesh } from "three";
import type { VisualGateState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";

export interface MobileRobotMotion {
  x: number;
  z: number;
  yaw: number;
  wheelAngle: number;
  carryingCarton: boolean;
}

interface MobileRobotProps {
  theme: ThemeMode;
  visualState: VisualGateState;
  motionRef: MutableRefObject<MobileRobotMotion>;
  variant?: "amr" | "outdoor";
  energyRatio?: number;
}

const WHEEL_OFFSETS_AMR: [number, number][] = [
  [-0.27, -0.32],
  [-0.27, 0.32],
  [0.27, -0.32],
  [0.27, 0.32],
];

const WHEEL_OFFSETS_OUTDOOR: [number, number][] = [
  [-0.3, -0.26],
  [-0.3, 0.26],
  [0.3, -0.26],
  [0.3, 0.26],
];

/**
 * Reusable procedural CAD mobile platform:
 * - variant="amr": indoor warehouse AMR (0.84x0.64 m, wheel r=0.09 flush at Y=0.00).
 * - variant="outdoor": outdoor autonomous wheeled vehicle (PLAT-G1, wheel r=0.11 flush at Y=0.00).
 */
export function MobileRobot({
  theme,
  visualState,
  motionRef,
  variant = "amr",
  energyRatio = 0.72,
}: MobileRobotProps) {
  const rootRef = useRef<Group>(null);
  const wheelRefs = useRef<(Mesh | null)[]>([]);
  const cartonRef = useRef<Group>(null);
  const turretRef = useRef<Mesh>(null);

  const light = theme === "light";
  const outdoor = variant === "outdoor";
  const wheelRadius = outdoor ? 0.11 : 0.09;
  const wheelOffsets = outdoor ? WHEEL_OFFSETS_OUTDOOR : WHEEL_OFFSETS_AMR;

  const accent =
    visualState === "RELEASED"
      ? "#059669"
      : visualState === "BLOCKED" || visualState === "LOCAL_BLOCK" || visualState === "UNGOVERNED_REPLAY"
        ? "#DC2626"
        : visualState === "HOLD"
          ? "#D97706"
          : light
            ? "#0284C7"
            : "#35A9DB";

  const bodyCol = light ? "#E2E8F0" : "#334457";
  const bumperCol = light ? "#334155" : "#1D2836";
  const metalCol = light ? "#94A3B8" : "#6D7E91";
  const cartonCol = light ? "#C79E70" : "#8F6D48";
  const batteryCol = energyRatio < 0.25 ? "#DC2626" : energyRatio < 0.45 ? "#D97706" : "#059669";

  useFrame((_, delta) => {
    const m = motionRef.current;
    if (rootRef.current) {
      rootRef.current.position.set(m.x, 0, m.z);
      rootRef.current.rotation.y = m.yaw;
    }
    wheelRefs.current.forEach((wheel) => {
      if (wheel) wheel.rotation.y = -m.wheelAngle;
    });
    if (cartonRef.current) {
      cartonRef.current.visible = !outdoor && m.carryingCarton;
    }
    if (turretRef.current) {
      turretRef.current.rotation.y += delta * 2.4;
    }
  });

  return (
    <group ref={rootRef} position={[-2.75, 0, 0]}>
      {/* Four drive/caster wheels planted flush on floor Y = 0.00 */}
      {wheelOffsets.map(([wx, wz], idx) => (
        <mesh
          key={idx}
          ref={(el) => {
            wheelRefs.current[idx] = el;
          }}
          position={[wx, wheelRadius, wz]}
          rotation={[Math.PI / 2, 0, 0]}
          castShadow
        >
          <cylinderGeometry args={[wheelRadius, wheelRadius, outdoor ? 0.075 : 0.055, 16]} />
          <meshStandardMaterial color="#1E293B" roughness={0.82} metalness={0.18} />
        </mesh>
      ))}

      {/* Lower bumper skirt */}
      <mesh position={[0, outdoor ? 0.14 : 0.11, 0]} castShadow receiveShadow>
        <boxGeometry args={[outdoor ? 0.92 : 0.84, 0.08, outdoor ? 0.56 : 0.64]} />
        <meshStandardMaterial color={bumperCol} roughness={0.55} metalness={0.42} />
      </mesh>

      {/* Main CAD chassis body */}
      <mesh position={[0, outdoor ? 0.28 : 0.235, 0]} castShadow receiveShadow>
        <boxGeometry args={[outdoor ? 0.84 : 0.78, outdoor ? 0.2 : 0.17, outdoor ? 0.5 : 0.58]} />
        <meshStandardMaterial color={bodyCol} roughness={0.36} metalness={0.28} />
      </mesh>

      {/* Perimeter governance status LED strip */}
      <mesh position={[0, outdoor ? 0.24 : 0.21, 0]}>
        <boxGeometry args={[outdoor ? 0.86 : 0.805, 0.024, outdoor ? 0.52 : 0.605]} />
        <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.75} />
      </mesh>

      {outdoor ? (
        <>
          {/* Outdoor Autonomous Sensor Roof Pod & 360-deg LiDAR Turret */}
          <mesh position={[-0.04, 0.42, 0]} castShadow>
            <boxGeometry args={[0.42, 0.08, 0.34]} />
            <meshStandardMaterial color={bumperCol} roughness={0.45} metalness={0.48} />
          </mesh>
          <mesh ref={turretRef} position={[-0.04, 0.51, 0]} castShadow>
            <cylinderGeometry args={[0.065, 0.075, 0.1, 16]} />
            <meshStandardMaterial color="#0F172A" roughness={0.25} metalness={0.65} />
          </mesh>
          <mesh position={[-0.04, 0.52, 0]}>
            <cylinderGeometry args={[0.07, 0.07, 0.025, 16]} />
            <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.85} />
          </mesh>
          {/* Side Energy Reserve Bar */}
          <mesh position={[0.02, 0.32, 0.255]}>
            <boxGeometry args={[0.38 * Math.max(0.1, energyRatio), 0.036, 0.012]} />
            <meshStandardMaterial color={batteryCol} emissive={batteryCol} emissiveIntensity={0.7} />
          </mesh>
        </>
      ) : (
        <>
          <mesh position={[0, 0.33, 0]} castShadow receiveShadow>
            <boxGeometry args={[0.68, 0.02, 0.5]} />
            <meshStandardMaterial color={metalCol} roughness={0.34} metalness={0.75} />
          </mesh>
          <mesh position={[0.37, 0.24, 0]} castShadow>
            <cylinderGeometry args={[0.048, 0.054, 0.08, 16]} />
            <meshStandardMaterial color="#0F172A" roughness={0.25} metalness={0.6} />
          </mesh>
          <mesh position={[0.37, 0.24, 0]}>
            <cylinderGeometry args={[0.052, 0.052, 0.022, 16]} />
            <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.8} />
          </mesh>
          <group ref={cartonRef} position={[0, 0.34 + 0.14, 0]}>
            <mesh castShadow receiveShadow>
              <boxGeometry args={[0.42, 0.28, 0.34]} />
              <meshStandardMaterial color={cartonCol} roughness={0.84} />
            </mesh>
            <mesh position={[0, 0.142, 0]}>
              <boxGeometry args={[0.42, 0.004, 0.055]} />
              <meshStandardMaterial color="#E2E8F0" roughness={0.5} />
            </mesh>
          </group>
        </>
      )}
    </group>
  );
}
