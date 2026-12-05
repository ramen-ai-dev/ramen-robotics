import { Line } from "@react-three/drei";
import { useMemo } from "react";

interface HumanFigureProps {
  origin: [number, number, number];
  distanceM: number;
  intruded: boolean;
}

function footprintRing(radius: number): [number, number, number][] {
  const pts: [number, number, number][] = [];
  for (let i = 0; i <= 32; i += 1) {
    const theta = (i / 32) * Math.PI * 2;
    pts.push([Math.cos(theta) * radius, 0.018, Math.sin(theta) * radius]);
  }
  return pts;
}

export function HumanFigure({ origin, distanceM, intruded }: HumanFigureProps) {
  // Place operator along front-right collaborative access corridor at real nearest_human_m.
  const angle = Math.PI * 0.34;
  const clamped = Math.max(0.55, Math.min(distanceM, 2.8));
  const posX = origin[0] + Math.cos(angle) * clamped;
  const posZ = origin[2] + Math.sin(angle) * clamped;
  const ring = useMemo(() => footprintRing(0.28), []);
  const accent = intruded ? "#DB6464" : "#35A9DB";

  return (
    <group>
      {/* Separation vector chord between robot base and operator */}
      <Line
        points={[
          [origin[0], 0.03, origin[2]],
          [posX, 0.03, posZ],
        ]}
        color={accent}
        lineWidth={1.3}
        dashed
        dashSize={0.07}
        gapSize={0.05}
      />

      <group position={[posX, 0, posZ]}>
        <Line points={ring} color={accent} lineWidth={1.4} />
        {/* Minimal geometric operator silhouette */}
        <mesh position={[0, 0.44, 0]} castShadow>
          <cylinderGeometry args={[0.11, 0.13, 0.86, 16]} />
          <meshStandardMaterial color="#273444" roughness={0.68} metalness={0.18} />
        </mesh>
        <mesh position={[0, 1.12, 0]} castShadow>
          <capsuleGeometry args={[0.145, 0.34, 8, 16]} />
          <meshStandardMaterial color="#344559" roughness={0.62} metalness={0.22} />
        </mesh>
        <mesh position={[0, 1.56, 0]} castShadow>
          <sphereGeometry args={[0.11, 18, 16]} />
          <meshStandardMaterial color="#8798AA" roughness={0.5} metalness={0.2} />
        </mesh>
        {/* Subtle shoulder safety collar indicator */}
        <mesh position={[0, 1.38, 0]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.145, 0.01, 8, 24]} />
          <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={0.65} />
        </mesh>
      </group>
    </group>
  );
}
