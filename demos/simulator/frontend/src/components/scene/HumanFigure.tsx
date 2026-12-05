import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef, type MutableRefObject } from "react";
import type { Group } from "three";
import type { VisualGateState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";
import { CONVEYOR_Z, type MotionClock } from "./kinematics";

interface HumanFigureProps {
  theme: ThemeMode;
  origin: [number, number, number];
  distanceM: number;
  intruded: boolean;
  caseNumber: number;
  visualState: VisualGateState;
  motionClockRef: MutableRefObject<MotionClock>;
}

function footprintRing(radius: number): [number, number, number][] {
  const pts: [number, number, number][] = [];
  for (let i = 0; i <= 32; i += 1) {
    const theta = (i / 32) * Math.PI * 2;
    pts.push([Math.cos(theta) * radius, 0.018, Math.sin(theta) * radius]);
  }
  return pts;
}

export function HumanFigure({
  theme,
  origin,
  distanceM,
  intruded,
  caseNumber,
  visualState,
  motionClockRef,
}: HumanFigureProps) {
  const figureRef = useRef<Group>(null);
  const angle = Math.PI * 0.34;
  const clamped = Math.max(0.55, Math.min(distanceM, 2.7));
  const baseX = origin[0] + Math.cos(angle) * clamped;
  const baseZ = origin[2] + Math.sin(angle) * clamped;
  const ring = useMemo(() => footprintRing(0.28), []);

  const light = theme === "light";
  const curtainWalkIn = visualState === "UNGOVERNED_REPLAY" && caseNumber === 7;
  const accent = intruded || curtainWalkIn ? "#DC2626" : light ? "#0284C7" : "#35A9DB";

  useFrame(() => {
    if (!figureRef.current) return;
    if (curtainWalkIn) {
      // Case 7 ungoverned: operator steps across the muted infeed light curtain threshold.
      const step = 0.5 - Math.cos(motionClockRef.current.elapsed * 1.4) * 0.5;
      figureRef.current.position.set(-1.14 + step * 0.16, 0, CONVEYOR_Z + 0.92 - step * 0.58);
    } else {
      figureRef.current.position.set(baseX, 0, baseZ);
    }
  });

  return (
    <group>
      {!curtainWalkIn && (
        <Line
          points={[
            [origin[0], 0.03, origin[2]],
            [baseX, 0.03, baseZ],
          ]}
          color={accent}
          lineWidth={1.4}
          dashed
          dashSize={0.07}
          gapSize={0.05}
        />
      )}

      <group ref={figureRef} position={[baseX, 0, baseZ]}>
        <Line points={ring} color={accent} lineWidth={1.6} />
        <mesh position={[0, 0.44, 0]} castShadow>
          <cylinderGeometry args={[0.11, 0.135, 0.86, 16]} />
          <meshStandardMaterial color={light ? "#334155" : "#273444"} roughness={0.62} metalness={0.18} />
        </mesh>
        <mesh position={[0, 1.12, 0]} castShadow>
          <capsuleGeometry args={[0.15, 0.34, 8, 16]} />
          <meshStandardMaterial color={light ? "#1E293B" : "#3A4D63"} roughness={0.55} metalness={0.22} />
        </mesh>
        <mesh position={[0, 1.56, 0]} castShadow>
          <sphereGeometry args={[0.115, 18, 16]} />
          <meshStandardMaterial color={light ? "#CBD5E1" : "#8798AA"} roughness={0.44} metalness={0.18} />
        </mesh>
        <mesh position={[0, 1.38, 0]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.15, 0.013, 8, 24]} />
          <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.65} />
        </mesh>
      </group>
    </group>
  );
}
