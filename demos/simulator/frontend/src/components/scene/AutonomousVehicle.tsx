import { useFrame } from "@react-three/fiber";
import { useRef, type RefObject } from "react";
import type { Group, Mesh } from "three";
import type { VisualGateState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";

interface AutonomousVehicleProps {
  theme: ThemeMode;
  visualState: VisualGateState;
  vehicleRef: RefObject<Group>;
  brakingRef: RefObject<boolean>;
  wheelSpinRef: RefObject<number>;
  initialPosition?: [number, number, number];
}

const ACCENT_LIGHT: Record<VisualGateState, string> = {
  IDLE: "#0284C7",
  EVALUATING: "#0284C7",
  LOCAL_BLOCK: "#DC2626",
  BLOCKED: "#DC2626",
  HOLD: "#D97706",
  RELEASED: "#059669",
  UNGOVERNED_REPLAY: "#DC2626",
};

const ACCENT_DARK: Record<VisualGateState, string> = {
  IDLE: "#35A9DB",
  EVALUATING: "#35A9DB",
  LOCAL_BLOCK: "#DB6464",
  BLOCKED: "#DB6464",
  HOLD: "#E5A93B",
  RELEASED: "#37C58B",
  UNGOVERNED_REPLAY: "#DB6464",
};

const WHEEL_POSITIONS: [number, number, number][] = [
  [-0.34, 0.09, -0.24],
  [-0.34, 0.09, 0.24],
  [0.34, 0.09, -0.24],
  [0.34, 0.09, 0.24],
];

/**
 * Reusable procedural Autonomous Vehicle (L=1.15, W=0.52, H=0.42, 4 spinning wheels flush at Y=0).
 * Heading faces +X with roof LiDAR dome, bright LED headlights, and glowing red brake lights.
 */
export function AutonomousVehicle({
  theme,
  visualState,
  vehicleRef,
  brakingRef,
  wheelSpinRef,
  initialPosition = [-2.35, 0, 0.52],
}: AutonomousVehicleProps) {
  const wheelRefs = useRef<(Mesh | null)[]>([]);
  const lidarRef = useRef<Mesh>(null);
  const brakeLeftRef = useRef<Mesh>(null);
  const brakeRightRef = useRef<Mesh>(null);

  const light = theme === "light";
  const accent = (light ? ACCENT_LIGHT : ACCENT_DARK)[visualState];
  const bodyCol = light ? "#F8FAFC" : "#CBD5E1";
  const trimCol = light ? "#1E293B" : "#0F172A";
  const glassCol = "#0F172A";

  useFrame((_, delta) => {
    const spin = wheelSpinRef.current ?? 0;
    for (const w of wheelRefs.current) {
      if (w) w.rotation.y = spin;
    }
    if (lidarRef.current) {
      lidarRef.current.rotation.y += Math.min(delta, 0.05) * 6.5;
    }
    const braking = Boolean(brakingRef.current);
    const intensity = braking ? 2.2 : 0.25;
    for (const lamp of [brakeLeftRef.current, brakeRightRef.current]) {
      if (!lamp) continue;
      const mat = lamp.material as { emissiveIntensity?: number };
      if (typeof mat.emissiveIntensity === "number") mat.emissiveIntensity = intensity;
    }
  });

  return (
    <group ref={vehicleRef} position={initialPosition}>
      {/* Sculpted lower body (Y = 0.09..0.24) */}
      <mesh position={[0, 0.165, 0]} castShadow receiveShadow>
        <boxGeometry args={[1.15, 0.15, 0.5]} />
        <meshStandardMaterial color={bodyCol} roughness={0.28} metalness={0.32} />
      </mesh>
      {/* Front & rear dark bumper fascia */}
      <mesh position={[0.565, 0.135, 0]} castShadow>
        <boxGeometry args={[0.04, 0.08, 0.48]} />
        <meshStandardMaterial color={trimCol} roughness={0.5} metalness={0.4} />
      </mesh>
      <mesh position={[-0.565, 0.135, 0]} castShadow>
        <boxGeometry args={[0.04, 0.08, 0.48]} />
        <meshStandardMaterial color={trimCol} roughness={0.5} metalness={0.4} />
      </mesh>

      {/* Cabin greenhouse (Y = 0.24..0.38) */}
      <mesh position={[-0.04, 0.305, 0]} castShadow>
        <boxGeometry args={[0.66, 0.145, 0.44]} />
        <meshStandardMaterial color={glassCol} roughness={0.14} metalness={0.82} />
      </mesh>
      <mesh position={[-0.04, 0.382, 0]} castShadow>
        <boxGeometry args={[0.58, 0.022, 0.42]} />
        <meshStandardMaterial color={bodyCol} roughness={0.3} metalness={0.3} />
      </mesh>

      {/* Roof sensor bar & spinning 360-deg LiDAR dome */}
      <mesh position={[0.02, 0.405, 0]} castShadow>
        <boxGeometry args={[0.18, 0.03, 0.26]} />
        <meshStandardMaterial color={trimCol} roughness={0.4} metalness={0.55} />
      </mesh>
      <mesh ref={lidarRef} position={[0.02, 0.445, 0]} castShadow>
        <cylinderGeometry args={[0.056, 0.064, 0.055, 20]} />
        <meshStandardMaterial color="#1E293B" roughness={0.22} metalness={0.78} />
      </mesh>
      {/* Glowing governance status ring around LiDAR base */}
      <mesh position={[0.02, 0.422, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.066, 0.01, 10, 24]} />
        <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={1.15} />
      </mesh>

      {/* LED Headlights (+X front) */}
      {[-0.17, 0.17].map((lz) => (
        <mesh key={lz} position={[0.578, 0.185, lz]}>
          <boxGeometry args={[0.016, 0.034, 0.09]} />
          <meshStandardMaterial color="#FEF9C3" emissive="#FEF08A" emissiveIntensity={1.35} />
        </mesh>
      ))}

      {/* Glowing Red Brake Lights (-X rear) */}
      <mesh ref={brakeLeftRef} position={[-0.578, 0.19, -0.17]}>
        <boxGeometry args={[0.016, 0.04, 0.1]} />
        <meshStandardMaterial color="#EF4444" emissive="#DC2626" emissiveIntensity={0.4} />
      </mesh>
      <mesh ref={brakeRightRef} position={[-0.578, 0.19, 0.17]}>
        <boxGeometry args={[0.016, 0.04, 0.1]} />
        <meshStandardMaterial color="#EF4444" emissive="#DC2626" emissiveIntensity={0.4} />
      </mesh>

      {/* 4 Wheels flush at Y = 0.00 (center Y = 0.09, radius = 0.09) */}
      {WHEEL_POSITIONS.map(([wx, wy, wz], idx) => (
        <group key={idx} position={[wx, wy, wz]}>
          <mesh
            ref={(el) => {
              wheelRefs.current[idx] = el;
            }}
            rotation={[Math.PI / 2, 0, 0]}
            castShadow
          >
            <cylinderGeometry args={[0.09, 0.09, 0.065, 18]} />
            <meshStandardMaterial color="#0F172A" roughness={0.82} />
          </mesh>
          <mesh rotation={[Math.PI / 2, 0, 0]}>
            <cylinderGeometry args={[0.048, 0.048, 0.068, 12]} />
            <meshStandardMaterial color="#94A3B8" roughness={0.3} metalness={0.75} />
          </mesh>
        </group>
      ))}
    </group>
  );
}
