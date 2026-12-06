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
}

const WHEEL_RADIUS = 0.09; // Center at Y = 0.09 -> tires planted flush at Y = 0.000.
const WHEEL_OFFSETS: [number, number][] = [
  [-0.27, -0.32],
  [-0.27, 0.32],
  [0.27, -0.32],
  [0.27, 0.32],
];

/**
 * Reusable procedural CAD autonomous mobile robot (AMR-SIM-01, 0.84 m x 0.64 m).
 * Wheels contact the floor cleanly at Y = 0.00 and cargo carton sits flush on deck Y = 0.34.
 */
export function MobileRobot({ theme, visualState, motionRef }: MobileRobotProps) {
  const rootRef = useRef<Group>(null);
  const wheelRefs = useRef<(Mesh | null)[]>([]);
  const cartonRef = useRef<Group>(null);

  const light = theme === "light";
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

  useFrame(() => {
    const m = motionRef.current;
    if (rootRef.current) {
      rootRef.current.position.set(m.x, 0, m.z);
      rootRef.current.rotation.y = m.yaw;
    }
    wheelRefs.current.forEach((wheel) => {
      if (wheel) wheel.rotation.y = -m.wheelAngle;
    });
    if (cartonRef.current) {
      cartonRef.current.visible = m.carryingCarton;
    }
  });

  return (
    <group ref={rootRef} position={[-2.75, 0, 0]}>
      {/* Four drive/caster wheels flush on floor Y = 0.00 */}
      {WHEEL_OFFSETS.map(([wx, wz], idx) => (
        <mesh
          key={idx}
          ref={(el) => {
            wheelRefs.current[idx] = el;
          }}
          position={[wx, WHEEL_RADIUS, wz]}
          rotation={[Math.PI / 2, 0, 0]}
          castShadow
        >
          <cylinderGeometry args={[WHEEL_RADIUS, WHEEL_RADIUS, 0.055, 16]} />
          <meshStandardMaterial color="#1E293B" roughness={0.82} metalness={0.18} />
        </mesh>
      ))}

      {/* Lower safety bumper skirt (Y = 0.07..0.15) */}
      <mesh position={[0, 0.11, 0]} castShadow receiveShadow>
        <boxGeometry args={[0.84, 0.08, 0.64]} />
        <meshStandardMaterial color={bumperCol} roughness={0.55} metalness={0.42} />
      </mesh>

      {/* Main CAD chassis body (Y = 0.15..0.32) */}
      <mesh position={[0, 0.235, 0]} castShadow receiveShadow>
        <boxGeometry args={[0.78, 0.17, 0.58]} />
        <meshStandardMaterial color={bodyCol} roughness={0.36} metalness={0.28} />
      </mesh>

      {/* Perimeter governance status LED strip */}
      <mesh position={[0, 0.21, 0]}>
        <boxGeometry args={[0.805, 0.024, 0.605]} />
        <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.75} />
      </mesh>

      {/* Machined top lift deck plate (top flush at Y = 0.34) */}
      <mesh position={[0, 0.33, 0]} castShadow receiveShadow>
        <boxGeometry args={[0.68, 0.02, 0.5]} />
        <meshStandardMaterial color={metalCol} roughness={0.34} metalness={0.75} />
      </mesh>

      {/* Front safety LiDAR scanner dome */}
      <mesh position={[0.37, 0.24, 0]} castShadow>
        <cylinderGeometry args={[0.048, 0.054, 0.08, 16]} />
        <meshStandardMaterial color="#0F172A" roughness={0.25} metalness={0.6} />
      </mesh>
      <mesh position={[0.37, 0.24, 0]}>
        <cylinderGeometry args={[0.052, 0.052, 0.022, 16]} />
        <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.8} />
      </mesh>

      {/* Cargo carton seated flush on deck Y = 0.34..0.62 (zero floating) */}
      <group ref={cartonRef} position={[0, 0.34 + 0.14, 0]}>
        <mesh castShadow receiveShadow>
          <boxGeometry args={[0.42, 0.28, 0.34]} />
          <meshStandardMaterial color={cartonCol} roughness={0.84} />
        </mesh>
        {/* Packing tape seam & barcode label */}
        <mesh position={[0, 0.142, 0]}>
          <boxGeometry args={[0.42, 0.004, 0.055]} />
          <meshStandardMaterial color="#E2E8F0" roughness={0.5} />
        </mesh>
        <mesh position={[0.212, 0.02, 0]}>
          <boxGeometry args={[0.004, 0.09, 0.12]} />
          <meshStandardMaterial color="#F8FAFC" roughness={0.4} />
        </mesh>
      </group>
    </group>
  );
}
