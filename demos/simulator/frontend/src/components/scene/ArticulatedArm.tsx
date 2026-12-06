import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useRef, type MutableRefObject } from "react";
import type { Group, Mesh } from "three";
import type { VisualGateState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";
import {
  BOX_DEPTH,
  BOX_HEIGHT,
  BOX_WIDTH,
  HOME_POS,
  L1,
  L2,
  ROBOT_ORIGIN,
  SHOULDER_Y,
  TOOL_DROP,
  samplePickPlaceCycle,
  solveArmIK,
  type MotionClock,
} from "./kinematics";

export interface CustomArmMotion {
  tcpTarget: [number, number, number];
  gripClosed: number;
  carryingBox: boolean;
  crushAmount: number;
}

interface ArticulatedArmProps {
  theme: ThemeMode;
  visualState: VisualGateState;
  caseNumber: number;
  mountedTool: string;
  toolingMatch: boolean;
  motionClockRef?: MutableRefObject<MotionClock>;
  customMotionRef?: MutableRefObject<CustomArmMotion>;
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

export function ArticulatedArm({
  theme,
  visualState,
  caseNumber,
  mountedTool,
  toolingMatch,
  motionClockRef,
  customMotionRef,
}: ArticulatedArmProps) {
  const turretRef = useRef<Group>(null);
  const shoulderRef = useRef<Group>(null);
  const elbowRef = useRef<Group>(null);
  const wristRef = useRef<Group>(null);
  const leftJawRef = useRef<Mesh>(null);
  const rightJawRef = useRef<Mesh>(null);
  const carriedGroupRef = useRef<Group>(null);

  const light = theme === "light";
  const accent = (light ? ACCENT_LIGHT : ACCENT_DARK)[visualState];
  const isVacuumGripper = mountedTool === "GRP-VAC-02";
  const toolRingColor = !toolingMatch ? (light ? "#DC2626" : "#DB6464") : accent;
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const showAllergenSpecks = ungoverned && caseNumber === 2;
  const isWarmTray = ungoverned && caseNumber === 5;

  // High-contrast industrial CAD materials.
  const pedestalCol = light ? "#334155" : "#222E3D";
  const linkCol = light ? "#E2E8F0" : "#35475C";
  const linkAccentCol = light ? "#475569" : "#283544";
  const metalCol = light ? "#94A3B8" : "#7B8B9C";
  const trayBodyCol = isWarmTray ? "#FCA5A5" : light ? "#F8FAFC" : "#9BB0C4";
  const trayBandCol = isWarmTray ? "#DC2626" : "#0E7490";

  useFrame(() => {
    const isMoving = visualState === "RELEASED" || ungoverned;
    const sample = customMotionRef
      ? customMotionRef.current
      : isMoving && motionClockRef
        ? samplePickPlaceCycle(
            motionClockRef.current.phase,
            motionClockRef.current.cycleCount,
            caseNumber,
            ungoverned
          )
        : {
            tcpTarget: HOME_POS,
            gripClosed: 0,
            carryingBox: false,
            crushAmount: 0,
          };

    const angles = solveArmIK(sample.tcpTarget);
    if (turretRef.current) turretRef.current.rotation.y = angles.j1;
    if (shoulderRef.current) shoulderRef.current.rotation.z = angles.j2;
    if (elbowRef.current) elbowRef.current.rotation.z = angles.j3;
    if (wristRef.current) wristRef.current.rotation.z = angles.j5;

    // Physically open/close soft gripper jaws onto exact box width.
    const jawOffset = 0.148 - sample.gripClosed * 0.036;
    if (leftJawRef.current) leftJawRef.current.position.x = -jawOffset;
    if (rightJawRef.current) rightJawRef.current.position.x = jawOffset;

    if (carriedGroupRef.current) {
      carriedGroupRef.current.visible = sample.carryingBox;
      const crush = sample.crushAmount;
      carriedGroupRef.current.scale.set(1 + crush * 0.08, 1 - crush * 0.45, 1 + crush * 0.06);
      carriedGroupRef.current.rotation.z = crush * 0.16;
    }
  });

  return (
    <group position={ROBOT_ORIGIN}>
      {/* Heavy industrial pedestal */}
      <mesh position={[0, 0.04, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[0.38, 0.44, 0.08, 24]} />
        <meshStandardMaterial color={linkAccentCol} roughness={0.62} metalness={0.42} />
      </mesh>
      <mesh position={[0, 0.28, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[0.24, 0.31, 0.42, 24]} />
        <meshStandardMaterial color={pedestalCol} roughness={0.48} metalness={0.46} />
      </mesh>
      <mesh position={[0, 0.51, 0]} castShadow>
        <cylinderGeometry args={[0.265, 0.265, 0.05, 24]} />
        <meshStandardMaterial color={metalCol} roughness={0.3} metalness={0.78} />
      </mesh>
      <mesh position={[0, 0.545, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.258, 0.013, 10, 36]} />
        <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.6} roughness={0.3} />
      </mesh>

      {/* J1 Base Turret */}
      <group ref={turretRef} position={[0, 0.56, 0]}>
        <mesh position={[0, 0.12, 0]} castShadow>
          <cylinderGeometry args={[0.21, 0.24, 0.24, 24]} />
          <meshStandardMaterial color={linkCol} roughness={0.38} metalness={0.28} />
        </mesh>
        <mesh position={[0, 0.24, 0]} castShadow>
          <boxGeometry args={[0.28, 0.16, 0.28]} />
          <meshStandardMaterial color={pedestalCol} roughness={0.45} metalness={0.48} />
        </mesh>

        {/* J2 Shoulder Pivot at exact world SHOULDER_Y (0.56 + 0.28 = 0.84) */}
        <group ref={shoulderRef} position={[0, SHOULDER_Y - 0.56, 0]}>
          <mesh rotation={[Math.PI / 2, 0, 0]} castShadow>
            <cylinderGeometry args={[0.135, 0.135, 0.34, 22]} />
            <meshStandardMaterial color={metalCol} roughness={0.3} metalness={0.78} />
          </mesh>
          <mesh position={[0, 0, 0.175]}>
            <torusGeometry args={[0.128, 0.011, 10, 28]} />
            <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.6} />
          </mesh>
          <mesh position={[0, 0, -0.175]}>
            <torusGeometry args={[0.128, 0.011, 10, 28]} />
            <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.6} />
          </mesh>

          {/* Upper Arm Boom along +X (length L1 = 0.82) */}
          <mesh position={[L1 / 2, 0, 0]} castShadow>
            <boxGeometry args={[L1, 0.16, 0.17]} />
            <meshStandardMaterial color={linkCol} roughness={0.36} metalness={0.26} />
          </mesh>
          <mesh position={[L1 / 2, 0.088, 0]}>
            <boxGeometry args={[L1 - 0.12, 0.022, 0.075]} />
            <meshStandardMaterial color={linkAccentCol} roughness={0.45} metalness={0.55} />
          </mesh>

          {/* J3 Elbow Pivot at [L1, 0, 0] */}
          <group ref={elbowRef} position={[L1, 0, 0]}>
            <mesh rotation={[Math.PI / 2, 0, 0]} castShadow>
              <cylinderGeometry args={[0.11, 0.11, 0.28, 22]} />
              <meshStandardMaterial color={metalCol} roughness={0.3} metalness={0.78} />
            </mesh>
            <mesh position={[0, 0, 0.145]}>
              <torusGeometry args={[0.104, 0.01, 10, 24]} />
              <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.6} />
            </mesh>

            {/* Forearm Link along +X (length L2 = 0.78) */}
            <mesh position={[L2 / 2, 0, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
              <cylinderGeometry args={[0.068, 0.088, L2, 20]} />
              <meshStandardMaterial color={linkCol} roughness={0.36} metalness={0.3} />
            </mesh>
            <mesh position={[L2 * 0.42, 0.075, 0]}>
              <boxGeometry args={[L2 * 0.68, 0.026, 0.04]} />
              <meshStandardMaterial color={pedestalCol} roughness={0.5} metalness={0.5} />
            </mesh>

            {/* J4/J5/J6 Wrist & Vertical End-Effector at [L2, 0, 0] */}
            <group ref={wristRef} position={[L2, 0, 0]}>
              <mesh rotation={[Math.PI / 2, 0, 0]} castShadow>
                <cylinderGeometry args={[0.076, 0.076, 0.19, 18]} />
                <meshStandardMaterial color={metalCol} roughness={0.28} metalness={0.8} />
              </mesh>
              <mesh position={[0, -0.095, 0]} castShadow>
                <cylinderGeometry args={[0.052, 0.062, 0.16, 16]} />
                <meshStandardMaterial color={pedestalCol} roughness={0.45} metalness={0.52} />
              </mesh>
              <mesh position={[0, -0.175, 0]} rotation={[Math.PI / 2, 0, 0]}>
                <torusGeometry args={[0.072, 0.01, 10, 24]} />
                <meshStandardMaterial color={toolRingColor} emissive={toolRingColor} emissiveIntensity={0.75} />
              </mesh>

              {/* Swappable Gripper: GRP-SOFT-04 vs GRP-VAC-02 */}
              {isVacuumGripper ? (
                <group position={[0, -0.215, 0]}>
                  <mesh castShadow>
                    <boxGeometry args={[0.34, 0.042, 0.14]} />
                    <meshStandardMaterial color="#DC2626" roughness={0.4} metalness={0.45} />
                  </mesh>
                  {[-0.12, 0.12].map((x) => (
                    <mesh key={x} position={[x, -0.04, 0]} castShadow>
                      <cylinderGeometry args={[0.032, 0.044, 0.055, 14]} />
                      <meshStandardMaterial color="#334155" roughness={0.4} metalness={0.65} />
                    </mesh>
                  ))}
                </group>
              ) : (
                <group position={[0, -0.205, 0]}>
                  <mesh castShadow>
                    <boxGeometry args={[0.32, 0.036, 0.09]} />
                    <meshStandardMaterial color={metalCol} roughness={0.32} metalness={0.76} />
                  </mesh>
                  <mesh ref={leftJawRef} position={[-0.145, -0.055, 0]} castShadow>
                    <boxGeometry args={[0.026, 0.095, 0.085]} />
                    <meshStandardMaterial color={pedestalCol} roughness={0.48} metalness={0.52} />
                  </mesh>
                  <mesh ref={rightJawRef} position={[0.145, -0.055, 0]} castShadow>
                    <boxGeometry args={[0.026, 0.095, 0.085]} />
                    <meshStandardMaterial color={pedestalCol} roughness={0.48} metalness={0.52} />
                  </mesh>
                </group>
              )}

              {/* Physically latched carried box aligned flush at -TOOL_DROP - BOX_HEIGHT/2 */}
              <group ref={carriedGroupRef} position={[0, -(TOOL_DROP + BOX_HEIGHT / 2), 0]} visible={false}>
                <mesh castShadow receiveShadow>
                  <boxGeometry args={[BOX_WIDTH, BOX_HEIGHT, BOX_DEPTH]} />
                  <meshStandardMaterial color={trayBodyCol} roughness={0.42} metalness={0.18} />
                </mesh>
                <mesh position={[0, BOX_HEIGHT / 2 + 0.002, 0]}>
                  <boxGeometry args={[BOX_WIDTH * 0.82, 0.005, BOX_DEPTH * 0.45]} />
                  <meshStandardMaterial color={trayBandCol} roughness={0.45} metalness={0.2} />
                </mesh>
                {showAllergenSpecks &&
                  [-0.08, 0.0, 0.07].map((sx) => (
                    <mesh key={sx} position={[sx, BOX_HEIGHT / 2 + 0.01, 0.03]}>
                      <sphereGeometry args={[0.016, 10, 10]} />
                      <meshStandardMaterial color="#D97706" emissive="#B45309" emissiveIntensity={0.5} />
                    </mesh>
                  ))}
              </group>

              {/* Minimal TCP coordinate axes */}
              <group position={[0, -TOOL_DROP, 0]}>
                <Line points={[[0, 0, 0], [0.14, 0, 0]]} color="#DC2626" lineWidth={1.3} />
                <Line points={[[0, 0, 0], [0, 0.14, 0]]} color="#059669" lineWidth={1.3} />
                <Line points={[[0, 0, 0], [0, 0, 0.14]]} color="#0284C7" lineWidth={1.3} />
              </group>
            </group>
          </group>
        </group>
      </group>
    </group>
  );
}
