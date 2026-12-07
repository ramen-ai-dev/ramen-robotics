import { Line } from "@react-three/drei";
import { useMemo } from "react";
import type { ThemeMode } from "../../state/useSimulatorStore";

interface AerialPropsBundle {
  theme: ThemeMode;
  operatorPos: [number, number, number];
  operatorBreached: boolean;
  craneBreached: boolean;
  ceilingBreached: boolean;
  droppedParcelVisible: boolean;
}

function circlePoints(cx: number, cz: number, r: number, y: number, seg = 48): [number, number, number][] {
  const pts: [number, number, number][] = [];
  for (let i = 0; i <= seg; i += 1) {
    const a = (i / seg) * Math.PI * 2;
    pts.push([cx + Math.cos(a) * r, y, cz + Math.sin(a) * r]);
  }
  return pts;
}

/**
 * 1:10 metric outdoor UAV delivery site (60x60 m -> 6.0x6.0 scene):
 * translucent 3D PrismVolume corridor (Y in [0.30, 3.20]), launch pad (-1.20, 0, 0),
 * 0.85 m operator exclusion ring (1.01 m clear of launch), crane boom obstacle keep-out
 * at (0.25, 0..2.10, -0.35), and suburban drop pad at (1.60, 0.01, 0.0).
 */
export function AerialProps({
  theme,
  operatorPos,
  operatorBreached,
  craneBreached,
  ceilingBreached,
  droppedParcelVisible,
}: AerialPropsBundle) {
  const light = theme === "light";
  const opRing = useMemo(
    () => circlePoints(operatorPos[0], operatorPos[2], 0.85, 0.018),
    [operatorPos]
  );
  const ceilingRect = useMemo<[number, number, number][]>(
    () => [
      [-2.8, 3.2, -2.2],
      [2.8, 3.2, -2.2],
      [2.8, 3.2, 2.2],
      [-2.8, 3.2, 2.2],
      [-2.8, 3.2, -2.2],
    ],
    []
  );
  const nominalPath = useMemo<[number, number, number][]>(
    () => [
      [-1.2, 0.05, 0.0],
      [-1.2, 1.8, 0.0],
      [0.25, 1.8, 0.45],
      [1.6, 1.8, 0.0],
      [1.6, 0.05, 0.0],
    ],
    []
  );

  const ceilingCol = ceilingBreached ? "#DC2626" : light ? "#0284C7" : "#38BDF8";
  const opCol = operatorBreached ? "#DC2626" : "#059669";

  return (
    <group>
      {/* 60x60 m Site Pad & Grassy/Concrete Delivery Apron (Y = 0) */}
      <mesh position={[0, -0.015, 0]} receiveShadow>
        <boxGeometry args={[6.4, 0.03, 5.4]} />
        <meshStandardMaterial color={light ? "#DCE4EC" : "#18222F"} roughness={0.9} />
      </mesh>

      {/* Translucent 3D Airspace PrismVolume Corridor (Y in [0.30, 3.20]) */}
      <mesh position={[0, 1.75, 0]}>
        <boxGeometry args={[5.6, 2.9, 4.4]} />
        <meshBasicMaterial
          color={ceilingCol}
          transparent
          opacity={ceilingBreached ? 0.07 : 0.035}
          depthWrite={false}
          side={2}
        />
      </mesh>
      <Line points={ceilingRect} color={ceilingCol} lineWidth={1.6} dashed dashSize={0.18} gapSize={0.1} />
      <Line points={nominalPath} color="#059669" lineWidth={1.4} dashed dashSize={0.14} gapSize={0.09} />

      {/* Drone Launch Pad at (-1.20, 0.005, 0.0) — 1.01 m clear of operator exclusion ring */}
      <group position={[-1.2, 0.005, 0]}>
        <mesh receiveShadow>
          <cylinderGeometry args={[0.42, 0.44, 0.012, 28]} />
          <meshStandardMaterial color={light ? "#475569" : "#334155"} roughness={0.7} />
        </mesh>
        <mesh position={[0, 0.008, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[0.31, 0.36, 28]} />
          <meshBasicMaterial color="#FACC15" />
        </mesh>
      </group>

      {/* Operator 0.85 m Exclusion Ring around (-2.15, 0, 0.35) */}
      <Line points={opRing} color={opCol} lineWidth={2.0} />
      <mesh position={[operatorPos[0], 0.01, operatorPos[2]]} rotation={[-Math.PI / 2, 0, 0]}>
        <circleGeometry args={[0.85, 36]} />
        <meshBasicMaterial color={opCol} transparent opacity={operatorBreached ? 0.22 : 0.08} depthWrite={false} />
      </mesh>

      {/* Crane Boom Obstacle at (0.25, 0..2.10, -0.35) + r=0.55 Keep-Out Volume */}
      <group position={[0.25, 0, -0.35]}>
        <mesh position={[0, 0.06, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.42, 0.12, 0.42]} />
          <meshStandardMaterial color="#334155" roughness={0.6} />
        </mesh>
        <mesh position={[0, 1.05, 0]} castShadow>
          <boxGeometry args={[0.14, 1.98, 0.14]} />
          <meshStandardMaterial color="#EAB308" roughness={0.42} metalness={0.35} />
        </mesh>
        <mesh position={[0.16, 1.96, 0.08]} rotation={[0, -0.35, 0.12]} castShadow>
          <boxGeometry args={[0.85, 0.1, 0.1]} />
          <meshStandardMaterial color="#CA8A04" roughness={0.42} metalness={0.35} />
        </mesh>
        {/* Translucent r=0.55 obstacle keep-out volume */}
        <mesh position={[0, 1.05, 0]}>
          <cylinderGeometry args={[0.55, 0.55, 2.1, 28, 1, true]} />
          <meshBasicMaterial
            color={craneBreached ? "#DC2626" : "#D97706"}
            transparent
            opacity={craneBreached ? 0.24 : 0.1}
            depthWrite={false}
            side={2}
          />
        </mesh>
      </group>

      {/* Suburban Delivery Drop Pad at (1.60, 0.01, 0.0) */}
      <group position={[1.6, 0.01, 0]}>
        <mesh receiveShadow>
          <cylinderGeometry args={[0.55, 0.58, 0.02, 32]} />
          <meshStandardMaterial color={light ? "#F8FAFC" : "#334155"} roughness={0.55} />
        </mesh>
        <mesh position={[0, 0.012, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[0.38, 0.47, 32]} />
          <meshBasicMaterial color="#059669" />
        </mesh>
        <mesh position={[0, 0.012, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[0.14, 0.2, 24]} />
          <meshBasicMaterial color="#059669" />
        </mesh>
        {/* Released Parcel resting flush on Drop Pad after Case 05 / recovery drop */}
        {droppedParcelVisible && (
          <group position={[0, 0.06, 0]}>
            <mesh castShadow>
              <boxGeometry args={[0.14, 0.1, 0.14]} />
              <meshStandardMaterial color="#C89B6E" roughness={0.72} />
            </mesh>
            <mesh position={[0, 0.052, 0]}>
              <boxGeometry args={[0.142, 0.005, 0.03]} />
              <meshStandardMaterial color="#0284C7" roughness={0.4} />
            </mesh>
          </group>
        )}
      </group>
    </group>
  );
}
