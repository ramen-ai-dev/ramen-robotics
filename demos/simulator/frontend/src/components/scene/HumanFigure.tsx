import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef, type MutableRefObject } from "react";
import type { Group } from "three";
import type { VisualGateState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";
import { INFEED_Z, type MotionClock } from "./kinematics";

interface HumanFigureProps {
  theme: ThemeMode;
  origin: [number, number, number];
  distanceM: number;
  intruded: boolean;
  caseNumber: number;
  visualState: VisualGateState;
  motionClockRef?: MutableRefObject<MotionClock>;
  positionOverride?: [number, number, number];
  yawOverride?: number;
  showChord?: boolean;
  variant?: "operator" | "civilian" | "child";
  pose?: "tablet" | "standing" | "reaching";
}

function footprintRing(radius: number): [number, number, number][] {
  const pts: [number, number, number][] = [];
  for (let i = 0; i <= 32; i += 1) {
    const theta = (i / 32) * Math.PI * 2;
    pts.push([Math.cos(theta) * radius, 0.016, Math.sin(theta) * radius]);
  }
  return pts;
}

/**
 * Anatomically proportioned procedural industrial operator (~1.76 m tall, ~7.5 heads):
 * steel-toe boots, work trousers, collared shirt, hi-vis reflective safety vest,
 * articulated elbows with safety gloves holding an HMI tablet, safety glasses, and hard hat.
 */
export function HumanFigure({
  theme,
  origin,
  distanceM,
  intruded,
  caseNumber,
  visualState,
  motionClockRef,
  positionOverride,
  yawOverride,
  showChord = true,
  variant = "operator",
  pose,
}: HumanFigureProps) {
  const figureRef = useRef<Group>(null);
  const angle = Math.PI * 0.44;
  const clamped = Math.max(0.56, Math.min(distanceM, 2.35));
  const baseX = positionOverride ? positionOverride[0] : origin[0] + Math.cos(angle) * clamped;
  const baseZ = positionOverride ? positionOverride[2] : origin[2] + Math.sin(angle) * clamped;
  const ring = useMemo(() => footprintRing(0.32), []);

  const light = theme === "light";
  const curtainWalkIn = !positionOverride && visualState === "UNGOVERNED_REPLAY" && caseNumber === 7;
  const accent = intruded || curtainWalkIn ? "#DC2626" : light ? "#0284C7" : "#35A9DB";

  // Yaw operator so their front (+Z local) faces directly toward the workcell center.
  const nominalYaw = yawOverride ?? Math.atan2(origin[0] - baseX, origin[2] - baseZ);

  useFrame(() => {
    if (!figureRef.current) return;
    if (curtainWalkIn && motionClockRef) {
      const step = 0.5 - Math.cos(motionClockRef.current.elapsed * 1.4) * 0.5;
      const wx = -1.16 + step * 0.14;
      const wz = INFEED_Z + 0.94 - step * 0.56;
      figureRef.current.position.set(wx, 0, wz);
      figureRef.current.rotation.y = Math.PI;
    } else {
      figureRef.current.position.set(baseX, positionOverride ? positionOverride[1] : 0, baseZ);
      figureRef.current.rotation.y = nominalYaw;
    }
  });

  const bootCol = "#1E293B";
  const trouserCol = light ? "#334155" : "#283546";
  const shirtCol = light ? "#1E293B" : "#1F2C3C";
  const vestCol = "#EAB308";
  const stripeCol = "#E2E8F0";
  const skinCol = light ? "#D8B89E" : "#B89982";
  const gloveCol = "#475569";
  const isOp = variant === "operator";
  const isChild = variant === "child";
  const activePose = pose ?? (isOp ? "tablet" : "standing");
  const figScale = isChild ? 0.72 : 1;
  const torsoCol = isOp ? vestCol : isChild ? "#2563EB" : "#475569";
  const sleeveCol = isOp ? shirtCol : isChild ? "#2563EB" : "#475569";
  const handCol = isOp ? gloveCol : skinCol;
  const hairCol = isChild ? "#5C3A21" : "#334155";

  return (
    <group>
      {showChord && !curtainWalkIn && (
        <Line
          points={[
            [origin[0], 0.026, origin[2]],
            [baseX, 0.026, baseZ],
          ]}
          color={accent}
          lineWidth={1.4}
          dashed
          dashSize={0.07}
          gapSize={0.05}
        />
      )}

      <group ref={figureRef} position={[baseX, 0, baseZ]} rotation={[0, nominalYaw, 0]} scale={[figScale, figScale, figScale]}>
        <Line points={ring} color={accent} lineWidth={1.6} />

        {/* Planted steel-toe work boots + legs (left & right, natural grounded stance) */}
        {[-0.1, 0.1].map((lx) => (
          <group key={lx} position={[lx, 0, 0]}>
            {/* Boot sole & upper */}
            <mesh position={[0, 0.045, 0.035]} castShadow receiveShadow>
              <boxGeometry args={[0.095, 0.09, 0.22]} />
              <meshStandardMaterial color={bootCol} roughness={0.75} metalness={0.2} />
            </mesh>
            {/* Lower leg (shin) */}
            <mesh position={[0, 0.27, -0.01]} castShadow>
              <cylinderGeometry args={[0.054, 0.046, 0.39, 14]} />
              <meshStandardMaterial color={trouserCol} roughness={0.78} />
            </mesh>
            {/* Knee articulation */}
            <mesh position={[0, 0.47, 0.0]} castShadow>
              <sphereGeometry args={[0.056, 12, 12]} />
              <meshStandardMaterial color={trouserCol} roughness={0.78} />
            </mesh>
            {/* Upper leg (thigh) */}
            <mesh position={[0, 0.67, 0.0]} castShadow>
              <cylinderGeometry args={[0.072, 0.058, 0.39, 14]} />
              <meshStandardMaterial color={trouserCol} roughness={0.78} />
            </mesh>
          </group>
        ))}

        {/* Pelvis & Utility Belt */}
        <mesh position={[0, 0.89, 0]} castShadow>
          <boxGeometry args={[0.29, 0.12, 0.17]} />
          <meshStandardMaterial color={trouserCol} roughness={0.76} />
        </mesh>
        <mesh position={[0, 0.955, 0]}>
          <boxGeometry args={[0.3, 0.035, 0.18]} />
          <meshStandardMaterial color={bootCol} roughness={0.6} />
        </mesh>

        {/* Tapered Torso (Hi-Vis Safety Vest for operator, casual sweater/jacket for civilian/child) */}
        <mesh position={[0, 1.18, 0]} scale={[1.08, 1, 0.62]} castShadow>
          <cylinderGeometry args={[0.175, 0.142, 0.44, 18]} />
          <meshStandardMaterial color={torsoCol} roughness={0.68} />
        </mesh>
        <mesh position={[0, 1.385, 0]} castShadow>
          <boxGeometry args={[0.42, 0.075, 0.18]} />
          <meshStandardMaterial color={sleeveCol} roughness={0.72} />
        </mesh>
        {isOp &&
          [1.06, 1.21].map((sy) => (
            <mesh key={sy} position={[0, sy, 0]} scale={[1.08, 1, 0.63]}>
              <cylinderGeometry args={[0.168, 0.162, 0.034, 18]} />
              <meshStandardMaterial color={stripeCol} emissive={stripeCol} emissiveIntensity={0.22} roughness={0.3} />
            </mesh>
          ))}
        {isOp &&
          [-0.1, 0.1].map((sx) => (
            <mesh key={sx} position={[sx, 1.29, 0.0]}>
              <boxGeometry args={[0.036, 0.24, 0.215]} />
              <meshStandardMaterial color={stripeCol} emissive={stripeCol} emissiveIntensity={0.2} roughness={0.3} />
            </mesh>
          ))}

        {/* Articulated Arms: tablet (operator), relaxed standing (civilian/child), or reaching over board (child) */}
        {[-1, 1].map((side) => {
          const reachingRight = activePose === "reaching" && side === 1;
          return (
            <group key={side} position={[side * 0.225, 1.36, 0]}>
              {activePose === "tablet" ? (
                <>
                  <mesh position={[0, -0.14, 0.025]} rotation={[-0.22, 0, side * 0.06]} castShadow>
                    <cylinderGeometry args={[0.048, 0.042, 0.28, 12]} />
                    <meshStandardMaterial color={sleeveCol} roughness={0.72} />
                  </mesh>
                  <mesh position={[side * -0.01, -0.27, 0.06]} castShadow>
                    <sphereGeometry args={[0.044, 10, 10]} />
                    <meshStandardMaterial color={sleeveCol} roughness={0.72} />
                  </mesh>
                  <mesh position={[side * -0.065, -0.28, 0.175]} rotation={[1.38, 0, side * 0.32]} castShadow>
                    <cylinderGeometry args={[0.038, 0.034, 0.25, 12]} />
                    <meshStandardMaterial color={sleeveCol} roughness={0.72} />
                  </mesh>
                  <mesh position={[side * -0.115, -0.295, 0.29]} castShadow>
                    <boxGeometry args={[0.055, 0.045, 0.075]} />
                    <meshStandardMaterial color={handCol} roughness={0.7} />
                  </mesh>
                </>
              ) : reachingRight ? (
                /* Nested shoulder -> elbow -> hand hierarchy: mathematically impossible to detach! */
                <group rotation={[-1.08, 0, 0.1]}>
                  <mesh castShadow>
                    <sphereGeometry args={[0.048, 12, 12]} />
                    <meshStandardMaterial color={sleeveCol} roughness={0.72} />
                  </mesh>
                  <mesh position={[0, -0.14, 0]} castShadow>
                    <cylinderGeometry args={[0.044, 0.038, 0.28, 12]} />
                    <meshStandardMaterial color={sleeveCol} roughness={0.72} />
                  </mesh>
                  <group position={[0, -0.28, 0]} rotation={[-0.42, 0, 0.08]}>
                    <mesh castShadow>
                      <sphereGeometry args={[0.04, 10, 10]} />
                      <meshStandardMaterial color={sleeveCol} roughness={0.72} />
                    </mesh>
                    <mesh position={[0, -0.13, 0]} castShadow>
                      <cylinderGeometry args={[0.036, 0.03, 0.26, 12]} />
                      <meshStandardMaterial color={sleeveCol} roughness={0.72} />
                    </mesh>
                    <mesh position={[0, -0.275, 0]} castShadow>
                      <boxGeometry args={[0.056, 0.082, 0.032]} />
                      <meshStandardMaterial color={handCol} roughness={0.62} />
                    </mesh>
                  </group>
                </group>
              ) : (
                <>
                  <mesh position={[side * 0.02, -0.14, 0]} rotation={[0, 0, side * 0.08]} castShadow>
                    <cylinderGeometry args={[0.048, 0.041, 0.28, 12]} />
                    <meshStandardMaterial color={sleeveCol} roughness={0.72} />
                  </mesh>
                  <mesh position={[side * 0.035, -0.39, 0.02]} rotation={[-0.1, 0, side * 0.04]} castShadow>
                    <cylinderGeometry args={[0.039, 0.033, 0.26, 12]} />
                    <meshStandardMaterial color={sleeveCol} roughness={0.72} />
                  </mesh>
                  <mesh position={[side * 0.042, -0.54, 0.035]} castShadow>
                    <sphereGeometry args={[0.036, 10, 10]} />
                    <meshStandardMaterial color={handCol} roughness={0.62} />
                  </mesh>
                </>
              )}
            </group>
          );
        })}

        {/* Handheld Industrial HMI Tablet (operator only) */}
        {activePose === "tablet" && (
          <group position={[0, 1.08, 0.33]} rotation={[-0.52, 0, 0]}>
            <mesh castShadow>
              <boxGeometry args={[0.22, 0.15, 0.018]} />
              <meshStandardMaterial color={bootCol} roughness={0.45} metalness={0.4} />
            </mesh>
            <mesh position={[0, 0, 0.01]}>
              <planeGeometry args={[0.185, 0.115]} />
              <meshStandardMaterial color="#0EA5E9" emissive="#0284C7" emissiveIntensity={0.45} />
            </mesh>
          </group>
        )}

        {/* Neck, Proportioned Head, & Hard Hat (operator) vs Natural Hair (civilian/child) */}
        <mesh position={[0, 1.46, 0]} castShadow>
          <cylinderGeometry args={[0.048, 0.054, 0.09, 14]} />
          <meshStandardMaterial color={skinCol} roughness={0.62} />
        </mesh>
        <mesh position={[0, 1.59, 0.005]} scale={[0.88, 1.08, 0.94]} castShadow>
          <sphereGeometry args={[0.098, 20, 18]} />
          <meshStandardMaterial color={skinCol} roughness={0.58} />
        </mesh>
        {isOp ? (
          <>
            <mesh position={[0, 1.6, 0.088]}>
              <boxGeometry args={[0.135, 0.036, 0.032]} />
              <meshStandardMaterial color="#0F172A" roughness={0.22} metalness={0.6} />
            </mesh>
            <group position={[0, 1.635, 0.004]}>
              <mesh castShadow>
                <sphereGeometry args={[0.112, 22, 14, 0, Math.PI * 2, 0, Math.PI * 0.56]} />
                <meshStandardMaterial color="#F8FAFC" roughness={0.32} metalness={0.12} />
              </mesh>
              <mesh position={[0, 0.095, 0]} castShadow>
                <boxGeometry args={[0.032, 0.03, 0.17]} />
                <meshStandardMaterial color="#E2E8F0" roughness={0.35} />
              </mesh>
              <mesh position={[0, 0.0, 0.075]} rotation={[0.12, 0, 0]} castShadow>
                <boxGeometry args={[0.185, 0.014, 0.11]} />
                <meshStandardMaterial color="#F8FAFC" roughness={0.32} />
              </mesh>
            </group>
          </>
        ) : (
          <mesh position={[0, 1.625, -0.006]} scale={[0.92, 0.95, 0.96]} castShadow>
            <sphereGeometry args={[0.104, 18, 14, 0, Math.PI * 2, 0, Math.PI * 0.6]} />
            <meshStandardMaterial color={hairCol} roughness={0.82} />
          </mesh>
        )}
      </group>
    </group>
  );
}
