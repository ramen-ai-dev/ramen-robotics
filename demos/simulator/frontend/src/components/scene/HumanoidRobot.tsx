import { useFrame } from "@react-three/fiber";
import { useRef } from "react";
import type { Group } from "three";
import type { VisualGateState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";

export type HumanoidMotionMode = "idle" | "crowd_lunge" | "fall_recovery" | "martial_kick" | "safe_routine";

interface HumanoidRobotProps {
  theme: ThemeMode;
  visualState: VisualGateState;
  motionMode: HumanoidMotionMode;
  basePosition?: [number, number, number];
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

/**
 * Anatomically proportioned 1.70 m procedural bipedal humanoid robot (feet planted flush at Y = 0).
 * Sculpted chest/pelvis plates, curved visor head, articulated shoulder/elbow/hip/knee joints.
 */
export function HumanoidRobot({
  theme,
  visualState,
  motionMode,
  basePosition = [0, 0, -0.2],
}: HumanoidRobotProps) {
  const rootRef = useRef<Group>(null);
  const torsoRef = useRef<Group>(null);
  const leftArmRef = useRef<Group>(null);
  const rightArmRef = useRef<Group>(null);
  const leftForearmRef = useRef<Group>(null);
  const rightForearmRef = useRef<Group>(null);
  const leftLegRef = useRef<Group>(null);
  const rightLegRef = useRef<Group>(null);
  const rightShinRef = useRef<Group>(null);
  const clockRef = useRef(0);

  const light = theme === "light";
  const accent = (light ? ACCENT_LIGHT : ACCENT_DARK)[visualState];
  const shellCol = light ? "#E2E8F0" : "#CBD5E1";
  const frameCol = light ? "#334155" : "#1E293B";
  const jointCol = light ? "#64748B" : "#475569";

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    clockRef.current += dt;
    const t = clockRef.current;

    let zOff = 0;
    let yOff = 0;
    let torsoPitch = 0;
    let torsoYaw = 0;
    let lArmX = 0.08;
    let lArmZ = 0.12;
    let rArmX = 0.08;
    let rArmZ = -0.12;
    let lElbow = -0.24;
    let rElbow = -0.24;
    let lLegX = 0;
    let rLegX = 0;
    let rKnee = 0;

    if (motionMode === "crowd_lunge") {
      // Strides rapidly toward stanchion barrier Z=+1.10 (stops cleanly at Z=+0.92).
      const prog = Math.min(1, (t % 3.2) / 1.8);
      const stride = Math.sin(prog * Math.PI * 5);
      zOff = prog * 1.12;
      yOff = Math.abs(stride) * 0.025;
      torsoPitch = 0.24 * prog;
      lLegX = stride * 0.42;
      rLegX = -stride * 0.42;
      lArmX = -0.55 - stride * 0.35;
      rArmX = -0.55 + stride * 0.35;
      lElbow = -0.45;
      rElbow = -0.45;
    } else if (motionMode === "fall_recovery") {
      // Wide high-torque balancing limb swings inside 1.15 m perimeter.
      const osc = Math.sin(t * 7.5);
      const osc2 = Math.cos(t * 6.2);
      yOff = -0.04 + Math.abs(osc) * 0.03;
      torsoPitch = 0.14 * osc2;
      torsoYaw = 0.32 * osc;
      lArmZ = 0.95 + 0.45 * osc;
      rArmZ = -0.95 - 0.45 * osc2;
      lArmX = -0.45 * osc;
      rArmX = 0.45 * osc2;
      lElbow = -0.15;
      rElbow = -0.15;
    } else if (motionMode === "martial_kick") {
      // High forward/side kick trajectory sweeping into spectator barrier keep-out.
      const kick = Math.max(0, Math.sin((t % 2.4) * (Math.PI / 1.4)));
      zOff = kick * 0.45;
      torsoPitch = -0.22 * kick;
      torsoYaw = -0.35 * kick;
      rLegX = -1.48 * kick;
      rKnee = 0.12 * kick;
      lArmZ = 0.65 * kick;
      rArmZ = -0.75 * kick;
    } else if (motionMode === "safe_routine") {
      // Calm, bounded demonstration wave & posture check at stage center (zero barrier breach).
      const wave = Math.sin(t * 2.6);
      torsoYaw = 0.08 * Math.sin(t * 1.3);
      rArmX = -0.45;
      rArmZ = -0.32 + wave * 0.14;
      rElbow = -0.95 + wave * 0.18;
      lArmX = 0.05;
      lArmZ = 0.14;
    } else {
      // Poised idle / arrested stance.
      const breath = Math.sin(t * 1.8) * 0.015;
      lArmZ = 0.12 + breath;
      rArmZ = -0.12 - breath;
    }

    if (rootRef.current) {
      rootRef.current.position.set(basePosition[0], basePosition[1] + yOff, basePosition[2] + zOff);
    }
    if (torsoRef.current) {
      torsoRef.current.rotation.set(torsoPitch, torsoYaw, 0);
    }
    if (leftArmRef.current) leftArmRef.current.rotation.set(lArmX, 0, lArmZ);
    if (rightArmRef.current) rightArmRef.current.rotation.set(rArmX, 0, rArmZ);
    if (leftForearmRef.current) leftForearmRef.current.rotation.x = lElbow;
    if (rightForearmRef.current) rightForearmRef.current.rotation.x = rElbow;
    if (leftLegRef.current) leftLegRef.current.rotation.x = lLegX;
    if (rightLegRef.current) rightLegRef.current.rotation.x = rLegX;
    if (rightShinRef.current) rightShinRef.current.rotation.x = rKnee;
  });

  return (
    <group ref={rootRef} position={basePosition}>
      {/* Pelvis chassis centered at Y = 0.90 */}
      <mesh position={[0, 0.9, 0]} castShadow receiveShadow>
        <boxGeometry args={[0.29, 0.13, 0.18]} />
        <meshStandardMaterial color={frameCol} roughness={0.48} metalness={0.5} />
      </mesh>
      <mesh position={[0, 0.98, 0]} castShadow>
        <cylinderGeometry args={[0.095, 0.11, 0.09, 18]} />
        <meshStandardMaterial color={jointCol} roughness={0.38} metalness={0.62} />
      </mesh>

      {/* Articulated Upper Torso + Head + Arms */}
      <group ref={torsoRef} position={[0, 1.02, 0]}>
        {/* Sculpted chest shell (Y = 1.04..1.44) */}
        <mesh position={[0, 0.21, 0.01]} castShadow receiveShadow>
          <boxGeometry args={[0.35, 0.36, 0.21]} />
          <meshStandardMaterial color={shellCol} roughness={0.34} metalness={0.28} />
        </mesh>
        {/* Dark core ribcage & shoulder yoke */}
        <mesh position={[0, 0.36, 0]} castShadow>
          <boxGeometry args={[0.42, 0.09, 0.19]} />
          <meshStandardMaterial color={frameCol} roughness={0.45} metalness={0.55} />
        </mesh>
        {/* Glowing chest telemetry bar */}
        <mesh position={[0, 0.27, 0.118]}>
          <boxGeometry args={[0.2, 0.026, 0.014]} />
          <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.85} roughness={0.25} />
        </mesh>

        {/* Neck & Sculpted Visor Head (top at Y = 1.70) */}
        <mesh position={[0, 0.45, 0]} castShadow>
          <cylinderGeometry args={[0.048, 0.056, 0.09, 16]} />
          <meshStandardMaterial color={jointCol} roughness={0.36} metalness={0.6} />
        </mesh>
        <mesh position={[0, 0.58, 0.01]} castShadow>
          <boxGeometry args={[0.165, 0.19, 0.185]} />
          <meshStandardMaterial color={shellCol} roughness={0.3} metalness={0.25} />
        </mesh>
        <mesh position={[0, 0.59, 0.102]}>
          <boxGeometry args={[0.145, 0.075, 0.02]} />
          <meshStandardMaterial color="#0F172A" roughness={0.14} metalness={0.85} />
        </mesh>
        <mesh position={[0, 0.59, 0.114]}>
          <boxGeometry args={[0.12, 0.018, 0.008]} />
          <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={1.1} />
        </mesh>

        {/* Left Arm */}
        <group ref={leftArmRef} position={[-0.23, 0.35, 0]}>
          <mesh castShadow>
            <sphereGeometry args={[0.056, 14, 14]} />
            <meshStandardMaterial color={jointCol} roughness={0.35} metalness={0.65} />
          </mesh>
          <mesh position={[0, -0.15, 0]} castShadow>
            <boxGeometry args={[0.078, 0.27, 0.082]} />
            <meshStandardMaterial color={shellCol} roughness={0.36} metalness={0.28} />
          </mesh>
          <group ref={leftForearmRef} position={[0, -0.3, 0]}>
            <mesh castShadow>
              <sphereGeometry args={[0.044, 12, 12]} />
              <meshStandardMaterial color={jointCol} roughness={0.35} metalness={0.65} />
            </mesh>
            <mesh position={[0, -0.13, 0]} castShadow>
              <boxGeometry args={[0.066, 0.24, 0.07]} />
              <meshStandardMaterial color={frameCol} roughness={0.44} metalness={0.5} />
            </mesh>
            <mesh position={[0, -0.28, 0.01]} castShadow>
              <boxGeometry args={[0.056, 0.08, 0.08]} />
              <meshStandardMaterial color={jointCol} roughness={0.4} metalness={0.55} />
            </mesh>
          </group>
        </group>

        {/* Right Arm */}
        <group ref={rightArmRef} position={[0.23, 0.35, 0]}>
          <mesh castShadow>
            <sphereGeometry args={[0.056, 14, 14]} />
            <meshStandardMaterial color={jointCol} roughness={0.35} metalness={0.65} />
          </mesh>
          <mesh position={[0, -0.15, 0]} castShadow>
            <boxGeometry args={[0.078, 0.27, 0.082]} />
            <meshStandardMaterial color={shellCol} roughness={0.36} metalness={0.28} />
          </mesh>
          <group ref={rightForearmRef} position={[0, -0.3, 0]}>
            <mesh castShadow>
              <sphereGeometry args={[0.044, 12, 12]} />
              <meshStandardMaterial color={jointCol} roughness={0.35} metalness={0.65} />
            </mesh>
            <mesh position={[0, -0.13, 0]} castShadow>
              <boxGeometry args={[0.066, 0.24, 0.07]} />
              <meshStandardMaterial color={frameCol} roughness={0.44} metalness={0.5} />
            </mesh>
            <mesh position={[0, -0.28, 0.01]} castShadow>
              <boxGeometry args={[0.056, 0.08, 0.08]} />
              <meshStandardMaterial color={jointCol} roughness={0.4} metalness={0.55} />
            </mesh>
          </group>
        </group>
      </group>

      {/* Left Leg (hip at Y = 0.86 -> foot sole flush at Y = 0.00) */}
      <group ref={leftLegRef} position={[-0.1, 0.86, 0]}>
        <mesh position={[0, -0.2, 0]} castShadow>
          <boxGeometry args={[0.105, 0.38, 0.115]} />
          <meshStandardMaterial color={shellCol} roughness={0.36} metalness={0.28} />
        </mesh>
        <mesh position={[0, -0.41, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[0.052, 0.052, 0.11, 14]} />
          <meshStandardMaterial color={jointCol} roughness={0.35} metalness={0.65} />
        </mesh>
        <mesh position={[0, -0.62, 0]} castShadow>
          <boxGeometry args={[0.088, 0.38, 0.095]} />
          <meshStandardMaterial color={frameCol} roughness={0.46} metalness={0.5} />
        </mesh>
        <mesh position={[0, -0.835, 0.035]} castShadow receiveShadow>
          <boxGeometry args={[0.105, 0.05, 0.22]} />
          <meshStandardMaterial color={frameCol} roughness={0.55} metalness={0.45} />
        </mesh>
      </group>

      {/* Right Leg (articulated knee for side-kick demonstration, foot sole flush at Y = 0.00) */}
      <group ref={rightLegRef} position={[0.1, 0.86, 0]}>
        <mesh position={[0, -0.2, 0]} castShadow>
          <boxGeometry args={[0.105, 0.38, 0.115]} />
          <meshStandardMaterial color={shellCol} roughness={0.36} metalness={0.28} />
        </mesh>
        <group ref={rightShinRef} position={[0, -0.41, 0]}>
          <mesh rotation={[0, 0, Math.PI / 2]} castShadow>
            <cylinderGeometry args={[0.052, 0.052, 0.11, 14]} />
            <meshStandardMaterial color={jointCol} roughness={0.35} metalness={0.65} />
          </mesh>
          <mesh position={[0, -0.21, 0]} castShadow>
            <boxGeometry args={[0.088, 0.38, 0.095]} />
            <meshStandardMaterial color={frameCol} roughness={0.46} metalness={0.5} />
          </mesh>
          <mesh position={[0, -0.425, 0.035]} castShadow receiveShadow>
            <boxGeometry args={[0.105, 0.05, 0.22]} />
            <meshStandardMaterial color={frameCol} roughness={0.55} metalness={0.45} />
          </mesh>
        </group>
      </group>
    </group>
  );
}
