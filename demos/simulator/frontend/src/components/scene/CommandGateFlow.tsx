import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import type { Mesh } from "three";
import type { VisualGateState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";
import { BOX_TOP_Y, INFEED_Z, PACK_POS, PACK_X, PACK_Z, PICK_X } from "./kinematics";

interface CommandGateFlowProps {
  theme: ThemeMode;
  visualState: VisualGateState;
}

const CONDUIT_Y = 0.06;
const PLANNER_X = -1.65;
const LAYER1_X = -0.82;
const LAYER2_X = 0.0;
const CONTROLLER_X = 0.78;
const CONDUIT_Z = -1.48;

export function CommandGateFlow({ theme, visualState }: CommandGateFlowProps) {
  const pulseRef = useRef<Mesh>(null);
  const tRef = useRef(0);
  const light = theme === "light";

  // 90-degree lateral transfer trajectory from Pick Station (infeed) to Shipping Carton (outfeed).
  const trajectoryPoints = useMemo<[number, number, number][]>(() => {
    const pts: [number, number, number][] = [];
    for (let i = 0; i <= 28; i += 1) {
      const u = i / 28;
      const x = PICK_X + u * (PACK_X - PICK_X);
      const y = BOX_TOP_Y + u * (PACK_POS[1] - BOX_TOP_Y) + Math.sin(u * Math.PI) * 0.4;
      const z = INFEED_Z + u * (PACK_Z - INFEED_Z);
      pts.push([x, y, z]);
    }
    return pts;
  }, []);

  const trajectoryColor =
    visualState === "RELEASED"
      ? "#059669"
      : visualState === "LOCAL_BLOCK" || visualState === "BLOCKED" || visualState === "UNGOVERNED_REPLAY"
        ? "#DC2626"
        : visualState === "HOLD"
          ? "#D97706"
          : light
            ? "#0284C7"
            : "#35A9DB";

  const gateColor =
    visualState === "RELEASED"
      ? "#059669"
      : visualState === "BLOCKED"
        ? "#DC2626"
        : visualState === "HOLD"
          ? "#D97706"
          : light
            ? "#0284C7"
            : "#35A9DB";

  const layer1Color = visualState === "LOCAL_BLOCK" ? "#DC2626" : light ? "#0284C7" : "#35A9DB";
  const nodeColor = light ? "#475569" : "#283544";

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
      {/* Lateral 90-degree pick-to-pack trajectory arc */}
      <Line
        points={trajectoryPoints}
        color={trajectoryColor}
        lineWidth={visualState === "RELEASED" ? 2.2 : 1.5}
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
        color={light ? "#64748B" : "#2B3D50"}
        lineWidth={1.8}
      />

      <mesh position={[PLANNER_X, CONDUIT_Y + 0.06, CONDUIT_Z]} castShadow>
        <boxGeometry args={[0.14, 0.12, 0.14]} />
        <meshStandardMaterial color={nodeColor} roughness={0.45} metalness={0.5} />
      </mesh>

      <mesh position={[LAYER1_X, CONDUIT_Y + 0.16, CONDUIT_Z]} castShadow>
        <boxGeometry args={[0.045, 0.34, 0.28]} />
        <meshStandardMaterial
          color={layer1Color}
          emissive={layer1Color}
          emissiveIntensity={visualState === "LOCAL_BLOCK" ? 0.85 : 0.3}
          transparent
          opacity={0.82}
        />
      </mesh>

      <mesh position={[LAYER2_X, CONDUIT_Y + 0.22, CONDUIT_Z]} castShadow>
        <boxGeometry args={[0.065, 0.46, 0.42]} />
        <meshStandardMaterial
          color={gateColor}
          emissive={gateColor}
          emissiveIntensity={visualState === "IDLE" ? 0.25 : 0.78}
          transparent
          opacity={0.78}
        />
      </mesh>

      <mesh position={[CONTROLLER_X, CONDUIT_Y + 0.06, CONDUIT_Z]} castShadow>
        <boxGeometry args={[0.14, 0.12, 0.14]} />
        <meshStandardMaterial
          color={visualState === "RELEASED" ? "#059669" : nodeColor}
          emissive={visualState === "RELEASED" ? "#059669" : "#000000"}
          emissiveIntensity={visualState === "RELEASED" ? 0.65 : 0}
        />
      </mesh>

      <mesh ref={pulseRef} position={[PLANNER_X, CONDUIT_Y + 0.06, CONDUIT_Z]}>
        <boxGeometry args={[0.095, 0.065, 0.095]} />
        <meshStandardMaterial color={trajectoryColor} emissive={trajectoryColor} emissiveIntensity={0.85} />
      </mesh>
    </group>
  );
}
