import { Line } from "@react-three/drei";
import { useMemo } from "react";

interface SafetyVolumeProps {
  center: [number, number, number];
  collaborativeRadius: number;
  minSeparationRadius: number;
  nearestHumanM: number;
  intruded: boolean;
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
  center,
  collaborativeRadius,
  minSeparationRadius,
  nearestHumanM,
  intruded,
}: SafetyVolumeProps) {
  const outerRing = useMemo(() => circlePoints(collaborativeRadius, 0.018), [collaborativeRadius]);
  const outerTopRing = useMemo(() => circlePoints(collaborativeRadius, 1.28), [collaborativeRadius]);
  const innerRing = useMemo(() => circlePoints(minSeparationRadius, 0.022), [minSeparationRadius]);

  const outerColor = intruded ? "#DB6464" : "#35A9DB";
  const innerColor = nearestHumanM <= minSeparationRadius + 0.15 ? "#DB6464" : "#2D4257";

  return (
    <group position={center}>
      {/* Subtle flat-topped translucent operational boundary cylinder (no glowing dome) */}
      <mesh position={[0, 0.64, 0]}>
        <cylinderGeometry args={[collaborativeRadius, collaborativeRadius, 1.26, 48, 1, true]} />
        <meshBasicMaterial
          color={outerColor}
          transparent
          opacity={intruded ? 0.11 : 0.045}
          depthWrite={false}
          side={2}
        />
      </mesh>

      <Line points={outerRing} color={outerColor} lineWidth={1.6} />
      <Line points={outerTopRing} color={outerColor} lineWidth={0.9} transparent opacity={0.45} />
      <Line points={innerRing} color={innerColor} lineWidth={1.2} dashed dashSize={0.08} gapSize={0.06} />
    </group>
  );
}
