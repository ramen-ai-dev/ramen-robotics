import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import type { Group, Mesh } from "three";
import type { VisualGateState } from "../../api/types";

interface ArticulatedArmProps {
  visualState: VisualGateState;
  mountedTool: string;
  toolingMatch: boolean;
  ungovernedMotion: string;
  motionTriggerSeq: number;
}

const ACCENT_BY_STATE: Record<VisualGateState, string> = {
  IDLE: "#35A9DB",
  EVALUATING: "#35A9DB",
  LOCAL_BLOCK: "#DB6464",
  BLOCKED: "#DB6464",
  HOLD: "#E5A93B",
  RELEASED: "#37C58B",
  UNGOVERNED_REPLAY: "#DB6464",
};

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

export function ArticulatedArm({
  visualState,
  mountedTool,
  toolingMatch,
  ungovernedMotion,
  motionTriggerSeq,
}: ArticulatedArmProps) {
  const turretRef = useRef<Group>(null);
  const shoulderRef = useRef<Group>(null);
  const elbowRef = useRef<Group>(null);
  const wristRef = useRef<Group>(null);
  const carriedTrayRef = useRef<Mesh>(null);
  const progressRef = useRef(0);

  useEffect(() => {
    progressRef.current = 0;
  }, [motionTriggerSeq, visualState]);

  const accent = ACCENT_BY_STATE[visualState];
  const isVacuumGripper = mountedTool === "GRP-VAC-02";
  const toolRingColor = !toolingMatch ? "#DB6464" : accent;

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    let j1 = 0.0;
    let j2 = -0.34;
    let j3 = 0.88;
    let j5 = -0.54;
    let carrying = false;

    // Robot ONLY moves on verified backend Outcome.RELEASED or explicit UNGOVERNED_REPLAY.
    if (visualState === "RELEASED") {
      progressRef.current = (progressRef.current + dt * 0.28) % 1.0;
      const p = progressRef.current;
      if (p < 0.25) {
        const t = p / 0.25;
        j1 = lerp(0.0, -0.78, t);
        j2 = lerp(-0.34, -0.66, t);
        j3 = lerp(0.88, 1.18, t);
        j5 = -(j2 + j3);
      } else if (p < 0.65) {
        const t = (p - 0.25) / 0.4;
        const arc = Math.sin(t * Math.PI) * 0.34;
        j1 = lerp(-0.78, 0.78, t);
        j2 = lerp(-0.62, -0.62, t) + arc;
        j3 = lerp(1.12, 1.12, t) - arc * 0.7;
        j5 = -(j2 + j3);
        carrying = true;
      } else if (p < 0.8) {
        const t = (p - 0.65) / 0.15;
        j1 = 0.78;
        j2 = lerp(-0.62, -0.42, t);
        j3 = lerp(1.12, 0.92, t);
        j5 = -(j2 + j3);
      } else {
        const t = (p - 0.8) / 0.2;
        j1 = lerp(0.78, 0.0, t);
        j2 = lerp(-0.42, -0.34, t);
        j3 = lerp(0.92, 0.88, t);
        j5 = -(j2 + j3);
      }
    } else if (visualState === "UNGOVERNED_REPLAY") {
      const speed = ungovernedMotion === "hazard_swing" ? 1.15 : 0.55;
      progressRef.current = (progressRef.current + dt * speed) % 1.0;
      const wave = Math.sin(progressRef.current * Math.PI * 2);
      if (ungovernedMotion === "hazard_swing") {
        // High-speed swing straight into the collaborative separation zone toward operator.
        j1 = 0.52 + wave * 0.48;
        j2 = -0.58 + Math.cos(progressRef.current * Math.PI * 2) * 0.24;
        j3 = 0.76 + wave * 0.22;
        j5 = -0.25;
      } else {
        j1 = wave * 0.76;
        j2 = -0.52 + Math.abs(wave) * 0.18;
        j3 = 1.02 - Math.abs(wave) * 0.16;
        j5 = -(j2 + j3);
        carrying = wave > 0;
      }
    }

    if (turretRef.current) turretRef.current.rotation.y = j1;
    if (shoulderRef.current) shoulderRef.current.rotation.z = j2;
    if (elbowRef.current) elbowRef.current.rotation.z = j3;
    if (wristRef.current) wristRef.current.rotation.z = j5;
    if (carriedTrayRef.current) carriedTrayRef.current.visible = carrying;
  });

  return (
    <group position={[0, 0, -0.32]}>
      {/* Heavy industrial pedestal */}
      <mesh position={[0, 0.04, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[0.38, 0.44, 0.08, 24]} />
        <meshStandardMaterial color="#1A222D" roughness={0.7} metalness={0.45} />
      </mesh>
      <mesh position={[0, 0.28, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[0.24, 0.3, 0.42, 24]} />
        <meshStandardMaterial color="#253140" roughness={0.58} metalness={0.42} />
      </mesh>
      <mesh position={[0, 0.51, 0]} castShadow>
        <cylinderGeometry args={[0.26, 0.26, 0.05, 24]} />
        <meshStandardMaterial color="#6D7E91" roughness={0.34} metalness={0.75} />
      </mesh>

      {/* Base status ring */}
      <mesh position={[0, 0.54, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.255, 0.011, 10, 36]} />
        <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.75} roughness={0.3} />
      </mesh>

      {/* J1 Base Turret */}
      <group ref={turretRef} position={[0, 0.56, 0]}>
        <mesh position={[0, 0.11, 0]} castShadow>
          <cylinderGeometry args={[0.2, 0.23, 0.22, 24]} />
          <meshStandardMaterial color="#2C3A4B" roughness={0.55} metalness={0.45} />
        </mesh>
        <mesh position={[0, 0.24, 0]} castShadow>
          <boxGeometry args={[0.28, 0.16, 0.26]} />
          <meshStandardMaterial color="#283544" roughness={0.52} metalness={0.48} />
        </mesh>

        {/* J2 Shoulder Pivot */}
        <group ref={shoulderRef} position={[0, 0.28, 0]}>
          <mesh rotation={[Math.PI / 2, 0, 0]} castShadow>
            <cylinderGeometry args={[0.135, 0.135, 0.32, 20]} />
            <meshStandardMaterial color="#7B8B9C" roughness={0.34} metalness={0.74} />
          </mesh>
          <mesh position={[0, 0, 0.165]}>
            <torusGeometry args={[0.13, 0.009, 10, 28]} />
            <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.65} />
          </mesh>
          {/* Lower Arm Boom */}
          <mesh position={[0, 0.42, 0]} castShadow>
            <boxGeometry args={[0.16, 0.84, 0.18]} />
            <meshStandardMaterial color="#314154" roughness={0.52} metalness={0.46} />
          </mesh>
          <mesh position={[0.085, 0.42, 0]}>
            <boxGeometry args={[0.018, 0.72, 0.06]} />
            <meshStandardMaterial color="#76879A" roughness={0.35} metalness={0.72} />
          </mesh>

          {/* J3 Elbow Pivot */}
          <group ref={elbowRef} position={[0, 0.84, 0]}>
            <mesh rotation={[Math.PI / 2, 0, 0]} castShadow>
              <cylinderGeometry args={[0.11, 0.11, 0.26, 20]} />
              <meshStandardMaterial color="#7B8B9C" roughness={0.34} metalness={0.74} />
            </mesh>
            <mesh position={[0, 0, 0.135]}>
              <torusGeometry args={[0.105, 0.008, 10, 24]} />
              <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.65} />
            </mesh>
            {/* Forearm Link */}
            <mesh position={[0.38, 0.04, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
              <cylinderGeometry args={[0.072, 0.088, 0.76, 18]} />
              <meshStandardMaterial color="#2D3D4F" roughness={0.5} metalness={0.48} />
            </mesh>

            {/* J4/J5/J6 Wrist & End-Effector */}
            <group ref={wristRef} position={[0.76, 0.04, 0]}>
              <mesh rotation={[Math.PI / 2, 0, 0]} castShadow>
                <cylinderGeometry args={[0.075, 0.075, 0.18, 18]} />
                <meshStandardMaterial color="#7B8B9C" roughness={0.32} metalness={0.76} />
              </mesh>
              <mesh position={[0, -0.1, 0]} castShadow>
                <cylinderGeometry args={[0.055, 0.065, 0.16, 16]} />
                <meshStandardMaterial color="#253140" roughness={0.52} metalness={0.5} />
              </mesh>
              <mesh position={[0, -0.18, 0]} rotation={[Math.PI / 2, 0, 0]}>
                <torusGeometry args={[0.072, 0.008, 10, 24]} />
                <meshStandardMaterial color={toolRingColor} emissive={toolRingColor} emissiveIntensity={0.8} />
              </mesh>

              {/* Swappable Gripper: GRP-SOFT-04 vs GRP-VAC-02 */}
              {isVacuumGripper ? (
                <group position={[0, -0.22, 0]}>
                  <mesh castShadow>
                    <boxGeometry args={[0.34, 0.04, 0.14]} />
                    <meshStandardMaterial color="#DB6464" roughness={0.45} metalness={0.5} />
                  </mesh>
                  {[-0.12, 0.12].map((x) => (
                    <mesh key={x} position={[x, -0.04, 0]} castShadow>
                      <cylinderGeometry args={[0.032, 0.042, 0.05, 14]} />
                      <meshStandardMaterial color="#8A99AA" roughness={0.4} metalness={0.65} />
                    </mesh>
                  ))}
                </group>
              ) : (
                <group position={[0, -0.22, 0]}>
                  <mesh castShadow>
                    <boxGeometry args={[0.24, 0.035, 0.09]} />
                    <meshStandardMaterial color="#7B8B9C" roughness={0.34} metalness={0.72} />
                  </mesh>
                  {[-0.1, 0.1].map((x) => (
                    <mesh key={x} position={[x, -0.055, 0]} castShadow>
                      <boxGeometry args={[0.025, 0.09, 0.07]} />
                      <meshStandardMaterial color="#3A4C60" roughness={0.55} metalness={0.45} />
                    </mesh>
                  ))}
                </group>
              )}

              {/* Carried tray visible only during verified RELEASED transfer */}
              <mesh ref={carriedTrayRef} position={[0, -0.3, 0]} visible={false} castShadow>
                <boxGeometry args={[0.28, 0.06, 0.2]} />
                <meshStandardMaterial color="#8FA3B8" roughness={0.42} metalness={0.55} />
              </mesh>

              {/* Minimal TCP coordinate axes */}
              <group position={[0, -0.26, 0]}>
                <Line points={[[0, 0, 0], [0.16, 0, 0]]} color="#DB6464" lineWidth={1.2} />
                <Line points={[[0, 0, 0], [0, 0.16, 0]]} color="#37C58B" lineWidth={1.2} />
                <Line points={[[0, 0, 0], [0, 0, 0.16]]} color="#35A9DB" lineWidth={1.2} />
              </group>
            </group>
          </group>
        </group>
      </group>
    </group>
  );
}
