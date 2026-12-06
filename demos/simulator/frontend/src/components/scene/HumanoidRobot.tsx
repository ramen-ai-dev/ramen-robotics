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
 * Sleek 1.70 m procedural bipedal humanoid robot (feet planted flush at Y = 0).
 * Anatomically tapered cylindrical/contoured CAD shell + mathematically outward-abducted
 * shoulder joints (lArmZ <= -0.10, rArmZ >= +0.10) guaranteeing zero torso self-collision.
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
  const leftShinRef = useRef<Group>(null);
  const rightShinRef = useRef<Group>(null);
  const clockRef = useRef(0);

  const light = theme === "light";
  const accent = (light ? ACCENT_LIGHT : ACCENT_DARK)[visualState];
  const shellCol = light ? "#F1F5F9" : "#CBD5E1";
  const frameCol = light ? "#1E293B" : "#0F172A";
  const jointCol = light ? "#64748B" : "#475569";

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    clockRef.current += dt;
    const t = clockRef.current;

    let zOff = 0;
    let yOff = 0;
    let rootPitch = 0;
    let rootRoll = 0;
    let torsoPitch = 0;
    let torsoYaw = 0;
    // Right-handed convention: left arm at X=-0.24 swings OUTWARD with NEGATIVE rotZ;
    // right arm at X=+0.24 swings OUTWARD with POSITIVE rotZ. Never crosses chest!
    let lArmX = 0.06;
    let lArmZ = -0.14;
    let rArmX = 0.06;
    let rArmZ = 0.14;
    let lElbow = -0.26;
    let rElbow = -0.26;
    let lLegX = 0;
    let rLegX = 0;
    let lKnee = 0;
    let rKnee = 0;

    if (motionMode === "crowd_lunge") {
      const prog = Math.min(1, (t % 3.2) / 1.8);
      const stride = Math.sin(prog * Math.PI * 5);
      zOff = prog * 1.1;
      yOff = Math.abs(stride) * 0.025;
      torsoPitch = 0.24 * prog;
      lLegX = stride * 0.44;
      rLegX = -stride * 0.44;
      lKnee = Math.max(0, -stride * 0.45);
      rKnee = Math.max(0, stride * 0.45);
      lArmX = -0.52 - stride * 0.38;
      rArmX = -0.52 + stride * 0.38;
      lArmZ = -0.22;
      rArmZ = 0.22;
      lElbow = -0.55;
      rElbow = -0.55;
    } else if (motionMode === "fall_recovery") {
      // Realistic stumble & outward high-torque windmill balance recovery (ZERO torso clipping!).
      const cycle = Math.sin(t * 5.2);
      const cycle2 = Math.cos(t * 4.4);
      yOff = -0.1 + Math.abs(cycle) * 0.03;
      rootPitch = -0.18 + 0.12 * cycle2;
      rootRoll = 0.16 * cycle;
      torsoYaw = 0.28 * cycle;
      lLegX = -0.28;
      rLegX = -0.22;
      lKnee = 0.56;
      rKnee = 0.46;
      // Both arms abducted strictly OUTWARD (left <= -0.75 rad, right >= +0.75 rad) while windmilling!
      lArmZ = -0.92 - 0.38 * Math.abs(cycle);
      rArmZ = 0.92 + 0.38 * Math.abs(cycle2);
      lArmX = -0.55 * cycle;
      rArmX = 0.65 * cycle2;
      lElbow = -0.22;
      rElbow = -0.22;
    } else if (motionMode === "martial_kick") {
      // Clean chamber-and-snap side/front kick crossing the spectator barrier keep-out.
      const kick = Math.max(0, Math.sin((t % 2.3) * (Math.PI / 1.35)));
      zOff = kick * 0.42;
      torsoPitch = -0.24 * kick;
      torsoYaw = -0.32 * kick;
      rLegX = -1.46 * kick;
      rKnee = 0.18 * (1 - kick) + 0.08 * kick;
      lKnee = 0.14 * kick;
      lArmX = -0.55 * kick;
      rArmX = -0.45 * kick;
      lArmZ = -0.45 - 0.35 * kick;
      rArmZ = 0.45 + 0.35 * kick;
      lElbow = -0.95 * kick;
      rElbow = -0.85 * kick;
    } else if (motionMode === "safe_routine") {
      // Calm, bounded greeting wave at stage center (arm strictly outward, zero barrier breach).
      const wave = Math.sin(t * 2.8);
      torsoYaw = 0.06 * Math.sin(t * 1.4);
      rArmX = -0.42;
      rArmZ = 0.48 + wave * 0.16;
      rElbow = -1.15 + wave * 0.22;
      lArmZ = -0.14;
    } else {
      const breath = Math.sin(t * 1.8) * 0.015;
      lArmZ = -0.14 - breath;
      rArmZ = 0.14 + breath;
    }

    if (rootRef.current) {
      rootRef.current.position.set(basePosition[0], basePosition[1] + yOff, basePosition[2] + zOff);
      rootRef.current.rotation.set(rootPitch, 0, rootRoll);
    }
    if (torsoRef.current) torsoRef.current.rotation.set(torsoPitch, torsoYaw, 0);
    if (leftArmRef.current) leftArmRef.current.rotation.set(lArmX, 0, lArmZ);
    if (rightArmRef.current) rightArmRef.current.rotation.set(rArmX, 0, rArmZ);
    if (leftForearmRef.current) leftForearmRef.current.rotation.x = lElbow;
    if (rightForearmRef.current) rightForearmRef.current.rotation.x = rElbow;
    if (leftLegRef.current) leftLegRef.current.rotation.x = lLegX;
    if (rightLegRef.current) rightLegRef.current.rotation.x = rLegX;
    if (leftShinRef.current) leftShinRef.current.rotation.x = lKnee;
    if (rightShinRef.current) rightShinRef.current.rotation.x = rKnee;
  });

  return (
    <group ref={rootRef} position={basePosition}>
      {/* Tapered Pelvis & Waist Actuator (Y = 0.86..1.02) */}
      <mesh position={[0, 0.89, 0]} scale={[1.15, 1, 0.72]} castShadow receiveShadow>
        <cylinderGeometry args={[0.13, 0.115, 0.13, 20]} />
        <meshStandardMaterial color={frameCol} roughness={0.42} metalness={0.58} />
      </mesh>
      <mesh position={[0, 0.985, 0]} castShadow>
        <cylinderGeometry args={[0.088, 0.105, 0.1, 20]} />
        <meshStandardMaterial color={jointCol} roughness={0.34} metalness={0.68} />
      </mesh>

      {/* Contoured Upper Torso + Visor Head + Outward-Clear Arms */}
      <group ref={torsoRef} position={[0, 1.03, 0]}>
        {/* Sculpted tapered chest carapace */}
        <mesh position={[0, 0.21, 0]} scale={[1.14, 1, 0.68]} castShadow receiveShadow>
          <cylinderGeometry args={[0.17, 0.125, 0.36, 22]} />
          <meshStandardMaterial color={shellCol} roughness={0.28} metalness={0.32} />
        </mesh>
        {/* Dark carbon collar & shoulder bridge */}
        <mesh position={[0, 0.36, 0]} scale={[1.1, 1, 0.65]} castShadow>
          <cylinderGeometry args={[0.175, 0.165, 0.08, 22]} />
          <meshStandardMaterial color={frameCol} roughness={0.38} metalness={0.62} />
        </mesh>
        {/* Glowing chest telemetry arc */}
        <mesh position={[0, 0.25, 0.112]}>
          <boxGeometry args={[0.16, 0.022, 0.014]} />
          <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.95} roughness={0.2} />
        </mesh>

        {/* Articulated Neck & Rounded Modern Helmet Head (top Y = 1.70) */}
        <mesh position={[0, 0.44, 0]} castShadow>
          <cylinderGeometry args={[0.044, 0.054, 0.09, 16]} />
          <meshStandardMaterial color={jointCol} roughness={0.32} metalness={0.68} />
        </mesh>
        <mesh position={[0, 0.57, 0.005]} scale={[0.9, 1.08, 0.98]} castShadow>
          <sphereGeometry args={[0.102, 22, 18]} />
          <meshStandardMaterial color={shellCol} roughness={0.24} metalness={0.3} />
        </mesh>
        {/* Wrap-around curved obsidian visor */}
        <mesh position={[0, 0.575, 0.045]} scale={[0.92, 0.46, 0.72]}>
          <sphereGeometry args={[0.098, 20, 14]} />
          <meshStandardMaterial color="#0F172A" roughness={0.1} metalness={0.9} />
        </mesh>
        <mesh position={[0, 0.575, 0.116]}>
          <boxGeometry args={[0.1, 0.015, 0.008]} />
          <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={1.25} />
        </mesh>

        {/* Left & Right Cylindrical Articulated Arms */}
        {[
          { side: -1, armRef: leftArmRef, foreRef: leftForearmRef },
          { side: 1, armRef: rightArmRef, foreRef: rightForearmRef },
        ].map(({ side, armRef, foreRef }) => (
          <group key={side} ref={armRef} position={[side * 0.235, 0.35, 0]}>
            <mesh castShadow>
              <sphereGeometry args={[0.056, 16, 16]} />
              <meshStandardMaterial color={frameCol} roughness={0.32} metalness={0.68} />
            </mesh>
            <mesh position={[0, -0.15, 0]} castShadow>
              <cylinderGeometry args={[0.046, 0.039, 0.27, 16]} />
              <meshStandardMaterial color={shellCol} roughness={0.28} metalness={0.32} />
            </mesh>
            <group ref={foreRef} position={[0, -0.3, 0]}>
              <mesh castShadow>
                <sphereGeometry args={[0.042, 14, 14]} />
                <meshStandardMaterial color={jointCol} roughness={0.32} metalness={0.68} />
              </mesh>
              <mesh position={[0, -0.13, 0]} castShadow>
                <cylinderGeometry args={[0.038, 0.032, 0.24, 16]} />
                <meshStandardMaterial color={frameCol} roughness={0.4} metalness={0.58} />
              </mesh>
              <mesh position={[0, -0.275, 0.008]} castShadow>
                <boxGeometry args={[0.048, 0.072, 0.068]} />
                <meshStandardMaterial color={jointCol} roughness={0.38} metalness={0.6} />
              </mesh>
            </group>
          </group>
        ))}
      </group>

      {/* Left & Right Cylindrical Articulated Legs (feet flush at Y = 0.00) */}
      {[
        { side: -1, legRef: leftLegRef, shinRef: leftShinRef },
        { side: 1, legRef: rightLegRef, shinRef: rightShinRef },
      ].map(({ side, legRef, shinRef }) => (
        <group key={side} ref={legRef} position={[side * 0.1, 0.86, 0]}>
          <mesh castShadow>
            <sphereGeometry args={[0.056, 14, 14]} />
            <meshStandardMaterial color={jointCol} roughness={0.34} metalness={0.65} />
          </mesh>
          <mesh position={[0, -0.2, 0]} castShadow>
            <cylinderGeometry args={[0.058, 0.048, 0.38, 16]} />
            <meshStandardMaterial color={shellCol} roughness={0.28} metalness={0.32} />
          </mesh>
          <group ref={shinRef} position={[0, -0.41, 0]}>
            <mesh rotation={[0, 0, Math.PI / 2]} castShadow>
              <cylinderGeometry args={[0.048, 0.048, 0.1, 16]} />
              <meshStandardMaterial color={jointCol} roughness={0.32} metalness={0.68} />
            </mesh>
            <mesh position={[0, -0.21, 0]} castShadow>
              <cylinderGeometry args={[0.046, 0.038, 0.38, 16]} />
              <meshStandardMaterial color={frameCol} roughness={0.42} metalness={0.56} />
            </mesh>
            <mesh position={[0, -0.425, 0.032]} castShadow receiveShadow>
              <boxGeometry args={[0.096, 0.05, 0.21]} />
              <meshStandardMaterial color={frameCol} roughness={0.52} metalness={0.48} />
            </mesh>
          </group>
        </group>
      ))}
    </group>
  );
}
