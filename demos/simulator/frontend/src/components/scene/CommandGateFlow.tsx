import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import type { Mesh } from "three";
import type { VisualGateState } from "../../api/types";

interface CommandGateFlowProps {
  visualState: VisualGateState;
}

const CONDUIT_Y = 0.06;
const PLANNER_X = -1.7;
const LAYER1_X = -0.82;
const LAYER2_X = 0.0;
const CONTROLLER_X = 0.82;
const CONDUIT_Z = -1.48;

export function CommandGateFlow({ visualState }: CommandGateFlowProps) {
  const pulseRef = useRef<Mesh>(null);
  const tRef = useRef(0);

  const trajectoryPoints = useMemo<[number, number, number][]>(() => {
    const pts: [number, number, number][] = [];
    for (let i = 0; i <= 28; i += 1) {
      const u = i / 28;
      const x = -0.92 + u * 1.64;
      const y = 0.86 + Math.sin(u * Math.PI) * 0.42;
      const z = 0.56 - Math.sin(u * Math.PI) * 0.14;
      pts.push([x, y, z]);
    }
    return pts;
  }, []);

  const trajectoryColor =
    visualState === "RELEASED"
      ? "#37C58B"
      : visualState === "LOCAL_BLOCK" || visualState === "BLOCKED" || visualState === "UNGOVERNED_REPLAY"
        ? "#DB6464"
        : visualState === "HOLD"
          ? "#E5A93B"
          : "#35A9DB";

  const gateColor =
    visualState === "RELEASED"
      ? "#37C58B"
      : visualState === "BLOCKED"
        ? "#DB6464"
        : visualState === "HOLD"
          ? "#E5A93B"
          : "#35A9DB";

  const layer1Color = visualState === "LOCAL_BLOCK" ? "#DB6464" : "#35A9DB";

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    tRef.current = (tRef.current + dt * (visualState === "EVALUATING" ? 1.4 : 0.6)) % 1.0;
    if (!pulseRef.current) return;

    let endX = LAYER2_X;
    if (visualState === "LOCAL_BLOCK") endX = LAYER1_X;
    else if (visualState === "RELEASED" || visualState === "UNGOVERNED_REPLAY") endX = CONTROLLER_X;
    else if (visualState === "BLOCKED" || visualState === "HOLD" || visualState === "EVALUATING") {
      endX = LAYER2_X;
    } else {
      endX = LAYER1_X;
    }

    const x = PLANNER_X + (endX - PLANNER_X) * tRef.current;
    pulseRef.current.position.set(x, CONDUIT_Y + 0.06, CONDUIT_Z);
  });

  return (
    <group>
      {/* Proposed pick-and-place trajectory arc */}
      <Line
        points={trajectoryPoints}
        color={trajectoryColor}
        lineWidth={visualState === "RELEASED" ? 2.1 : 1.4}
        dashed={visualState !== "RELEASED"}
        dashSize={0.07}
        gapSize={0.05}
      />

      {/* 3D Command Pipeline & Security Gate Boundary */}
      <Line
        points={[
          [PLANNER_X, CONDUIT_Y, CONDUIT_Z],
          [CONTROLLER_X, CONDUIT_Y, CONDUIT_Z],
          [0, CONDUIT_Y, -0.58],
        ]}
        color="#2B3D50"
        lineWidth={1.6}
      />

      {/* Planner Source Node */}
      <mesh position={[PLANNER_X, CONDUIT_Y + 0.06, CONDUIT_Z]}>
        <boxGeometry args={[0.14, 0.12, 0.14]} />
        <meshStandardMaterial color="#283544" roughness={0.45} metalness={0.5} />
      </mesh>

      {/* Layer 1 Local Pre-Check Gate Bar */}
      <mesh position={[LAYER1_X, CONDUIT_Y + 0.16, CONDUIT_Z]}>
        <boxGeometry args={[0.04, 0.34, 0.28]} />
        <meshStandardMaterial
          color={layer1Color}
          emissive={layer1Color}
          emissiveIntensity={visualState === "LOCAL_BLOCK" ? 0.9 : 0.35}
          transparent
          opacity={0.78}
        />
      </mesh>

      {/* Layer 2 ramen ai Security Gate Boundary */}
      <group position={[LAYER2_X, CONDUIT_Y + 0.22, CONDUIT_Z]}>
        <mesh>
          <boxGeometry args={[0.06, 0.46, 0.42]} />
          <meshStandardMaterial
            color={gateColor}
            emissive={gateColor}
            emissiveIntensity={visualState === "IDLE" ? 0.28 : 0.85}
            transparent
            opacity={0.72}
          />
        </mesh>
      </group>

      {/* Controller Release Node */}
      <mesh position={[CONTROLLER_X, CONDUIT_Y + 0.06, CONDUIT_Z]}>
        <boxGeometry args={[0.14, 0.12, 0.14]} />
        <meshStandardMaterial
          color={visualState === "RELEASED" ? "#37C58B" : "#283544"}
          emissive={visualState === "RELEASED" ? "#37C58B" : "#10151C"}
          emissiveIntensity={visualState === "RELEASED" ? 0.7 : 0}
        />
      </mesh>

      {/* Travelling Command Packet */}
      <mesh ref={pulseRef} position={[PLANNER_X, CONDUIT_Y + 0.06, CONDUIT_Z]}>
        <boxGeometry args={[0.09, 0.06, 0.09]} />
        <meshStandardMaterial
          color={trajectoryColor}
          emissive={trajectoryColor}
          emissiveIntensity={0.95}
        />
      </mesh>
    </group>
  );
}
