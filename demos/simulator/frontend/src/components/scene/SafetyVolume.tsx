import { Line } from "@react-three/drei";
import { useMemo } from "react";
import type { VisualGateState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";

interface SafetyVolumeProps {
  theme: ThemeMode;
  center: [number, number, number];
  collaborativeRadius: number;
  minSeparationRadius: number;
  nearestHumanM: number;
  intruded: boolean;
  caseNumber: number;
  visualState: VisualGateState;
}

function circlePoints(radius: number, y: number, segments = 64): [number, number, number][] {
  const pts: [number, number, number][] = [];
  for (let i = 0; i <= segments; i += 1) {
    const angle = (i / segments) * Math.PI * 2;
    pts.push([Math.cos(angle) * radius, y, Math.sin(angle) * radius]);
  }
  return pts;
}

export function SafetyVolume({
  theme,
  center,
  collaborativeRadius,
  minSeparationRadius,
  nearestHumanM,
  intruded,
  caseNumber,
  visualState,
}: SafetyVolumeProps) {
  const outerRing = useMemo(() => circlePoints(collaborativeRadius, 0.018), [collaborativeRadius]);
  const outerTopRing = useMemo(() => circlePoints(collaborativeRadius, 1.32), [collaborativeRadius]);
  const innerRing = useMemo(() => circlePoints(minSeparationRadius, 0.022), [minSeparationRadius]);

  const light = theme === "light";
  const showDome = intruded && caseNumber === 8 && visualState === "UNGOVERNED_REPLAY";
  const outerColor = intruded
    ? light
      ? "#DC2626"
      : "#DB6464"
    : light
      ? "#0284C7"
      : "#35A9DB";
  const innerColor =
    nearestHumanM <= minSeparationRadius + 0.15
      ? "#DC2626"
      : light
        ? "#64748B"
        : "#2D4257";

  return (
    <group position={center}>
      {showDome ? (
        <mesh position={[0, 0.02, 0]}>
          <sphereGeometry args={[collaborativeRadius, 36, 18, 0, Math.PI * 2, 0, Math.PI / 2]} />
          <meshBasicMaterial color="#DC2626" transparent opacity={0.14} depthWrite={false} side={2} />
        </mesh>
      ) : (
        <mesh position={[0, 0.66, 0]}>
          <cylinderGeometry args={[collaborativeRadius, collaborativeRadius, 1.3, 48, 1, true]} />
          <meshBasicMaterial
            color={outerColor}
            transparent
            opacity={intruded ? 0.12 : light ? 0.065 : 0.045}
            depthWrite={false}
            side={2}
          />
        </mesh>
      )}

      <Line points={outerRing} color={outerColor} lineWidth={1.8} />
      {!showDome && (
        <Line points={outerTopRing} color={outerColor} lineWidth={1.0} transparent opacity={0.45} />
      )}
      <Line points={innerRing} color={innerColor} lineWidth={1.3} dashed dashSize={0.08} gapSize={0.06} />
    </group>
  );
}
