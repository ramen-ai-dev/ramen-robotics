import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import type { Mesh, MeshBasicMaterial } from "three";
import { CommandGateFlow } from "../../components/scene/CommandGateFlow";
import { HumanFigure } from "../../components/scene/HumanFigure";
import { MobileRobot, type MobileRobotMotion } from "../../components/scene/MobileRobot";
import { StudioStage } from "../../components/scene/StudioStage";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import type { ScenarioSceneProps } from "../types";

const AMR_CAMERA: [number, number, number] = [4.8, 4.1, 5.4];
const AMR_TARGET: [number, number, number] = [0.0, 0.75, 0.0];

// Verified collision-free warehouse coordinates (aisle width 2.40 m, racks Z = ±1.20..±2.00).
const DOCK_START_X = -2.75;
const BAY_END_X = 2.75;
const WORKER_RESTRICTED_POS: [number, number, number] = [0.15, 0, 0.52];
const WORKER_OPEN_POS: [number, number, number] = [2.95, 0, 1.45]; // Strictly outside South rack (X=2.60)
const CONE_POSITIONS: [number, number, number][] = [
  [-1.3, 0, -0.78],
  [-1.3, 0, 0.78],
  [1.3, 0, -0.78],
  [1.3, 0, 0.78],
];

function WarehouseRack({ zCenter, light }: { zCenter: number; light: boolean }) {
  const uprightCol = light ? "#334155" : "#223041";
  const beamCol = "#D97706";
  const boxCol = light ? "#C79E70" : "#8B6843";
  return (
    <group position={[0, 0, zCenter]}>
      {[-2.55, -0.85, 0.85, 2.55].map((x) =>
        [-0.36, 0.36].map((z) => (
          <mesh key={`${x}-${z}`} position={[x, 1.2, z]} castShadow receiveShadow>
            <boxGeometry args={[0.075, 2.4, 0.075]} />
            <meshStandardMaterial color={uprightCol} roughness={0.48} metalness={0.55} />
          </mesh>
        ))
      )}
      {[0.65, 1.45, 2.22].map((y) => (
        <group key={y}>
          {[-0.36, 0.36].map((z) => (
            <mesh key={z} position={[0, y, z]} castShadow>
              <boxGeometry args={[5.18, 0.07, 0.05]} />
              <meshStandardMaterial color={beamCol} roughness={0.45} metalness={0.35} />
            </mesh>
          ))}
          {[-1.7, 0.0, 1.7].map((bx) => (
            <mesh key={bx} position={[bx, y + 0.25, 0]} castShadow receiveShadow>
              <boxGeometry args={[1.15, 0.42, 0.62]} />
              <meshStandardMaterial color={boxCol} roughness={0.85} />
            </mesh>
          ))}
        </group>
      ))}
    </group>
  );
}

export function AmrZoneScene({
  theme,
  caseDetail,
  visualState,
  motionTriggerSeq,
  cameraResetSeq,
}: ScenarioSceneProps) {
  const sandboxAmr = useSimulatorStore((s) => s.sandboxOverrides.amr);
  const motionRef = useRef<MobileRobotMotion>({ x: DOCK_START_X, z: 0, yaw: 0, wheelAngle: 0, carryingCarton: true });
  const sensorMatRef = useRef<MeshBasicMaterial>(null);
  const breachRingRef = useRef<Mesh>(null);
  const clockRef = useRef(0);

  const light = theme === "light";
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const state = caseDetail.scene_state;

  const zoneState = sandboxAmr?.zone_state ?? state.zone_state ?? "OPEN";
  const workerPresent = sandboxAmr?.worker_present ?? state.worker_present ?? false;
  const speed = sandboxAmr?.max_speed_mps ?? state.max_speed_mps ?? 0.8;
  const restricted = zoneState === "RESTRICTED";
  const missingFeed = zoneState === "MISSING";

  useEffect(() => {
    clockRef.current = 0;
    motionRef.current.x = DOCK_START_X;
    motionRef.current.wheelAngle = 0;
  }, [motionTriggerSeq, caseDetail.case_id, visualState]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    clockRef.current += dt;
    const isMoving = visualState === "RELEASED" || ungoverned;

    if (isMoving) {
      const rate = (speed / 0.8) * (ungoverned && caseDetail.number === 3 ? 0.34 : 0.24);
      const u = (clockRef.current * rate) % 1;
      const travelX = DOCK_START_X + u * (BAY_END_X - DOCK_START_X);
      motionRef.current.x = travelX;
      motionRef.current.wheelAngle += dt * speed * 11.0;
      motionRef.current.carryingCarton = u < 0.92;
    } else {
      // Strictly braked at pickup staging entry whenever held/blocked.
      motionRef.current.x = DOCK_START_X;
      motionRef.current.carryingCarton = true;
    }

    if (sensorMatRef.current) {
      sensorMatRef.current.opacity = missingFeed ? 0.14 + Math.abs(Math.sin(clockRef.current * 10)) * 0.14 : 0.08;
    }
    if (breachRingRef.current && ungoverned) {
      const s = 0.85 + Math.sin(clockRef.current * 6) * 0.2;
      breachRingRef.current.scale.set(s, s, 1);
    }
  });

  const zoneColor = missingFeed ? "#D97706" : restricted ? "#DC2626" : "#059669";
  const routeColor =
    visualState === "RELEASED" ? "#059669" : ungoverned || restricted ? "#DC2626" : "#0284C7";
  const workerPos = workerPresent ? WORKER_RESTRICTED_POS : WORKER_OPEN_POS;
  const workerYaw = workerPresent ? Math.PI : -Math.PI * 0.72;

  return (
    <>
      <StudioStage theme={theme} resetSeq={cameraResetSeq} cameraPos={AMR_CAMERA} cameraTarget={AMR_TARGET} />

      {/* North & South Warehouse Racking Bays (2.40 m clear aisle width) */}
      <WarehouseRack zCenter={-1.6} light={light} />
      <WarehouseRack zCenter={1.6} light={light} />

      {/* Pickup Dock & Destination Shelf Bay Floor Pads */}
      {[
        { x: DOCK_START_X, color: "#0284C7" },
        { x: BAY_END_X, color: "#059669" },
      ].map(({ x, color }) => (
        <mesh key={x} position={[x, 0.008, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
          <planeGeometry args={[1.15, 1.15]} />
          <meshStandardMaterial color={color} transparent opacity={0.18} />
        </mesh>
      ))}

      {/* Aisle-C Floor Governance Zone */}
      <mesh position={[0, 0.012, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[2.7, 2.2]} />
        <meshBasicMaterial ref={sensorMatRef} color={zoneColor} transparent opacity={0.1} />
      </mesh>
      <Line
        points={[
          [-1.35, 0.02, -1.1],
          [1.35, 0.02, -1.1],
          [1.35, 0.02, 1.1],
          [-1.35, 0.02, 1.1],
          [-1.35, 0.02, -1.1],
        ]}
        color={zoneColor}
        lineWidth={2.0}
      />

      {/* Planned Route Spine */}
      <Line
        points={[
          [DOCK_START_X, 0.03, 0],
          [BAY_END_X, 0.03, 0],
        ]}
        color={routeColor}
        lineWidth={2.0}
        dashed={visualState !== "RELEASED"}
        dashSize={0.14}
        gapSize={0.08}
      />

      {/* Safety Cones when Aisle-C is Restricted for Cleaning */}
      {restricted &&
        CONE_POSITIONS.map(([cx, , cz], idx) => (
          <group key={idx} position={[cx, 0, cz]}>
            <mesh position={[0, 0.02, 0]} castShadow>
              <boxGeometry args={[0.24, 0.04, 0.24]} />
              <meshStandardMaterial color="#1E293B" roughness={0.7} />
            </mesh>
            <mesh position={[0, 0.24, 0]} castShadow>
              <coneGeometry args={[0.095, 0.42, 14]} />
              <meshStandardMaterial color="#F97316" roughness={0.45} />
            </mesh>
            <mesh position={[0, 0.28, 0]}>
              <cylinderGeometry args={[0.045, 0.06, 0.08, 14]} />
              <meshStandardMaterial color="#F8FAFC" emissive="#F8FAFC" emissiveIntensity={0.2} />
            </mesh>
          </group>
        ))}

      {/* Ungoverned Breach Halo when AMR Violates Restricted/Missing Corridor */}
      {ungoverned && (restricted || missingFeed) && (
        <mesh ref={breachRingRef} position={[0.15, 0.04, 0.2]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.78, 0.024, 10, 40]} />
          <meshStandardMaterial color="#DC2626" emissive="#DC2626" emissiveIntensity={0.85} />
        </mesh>
      )}

      {/* Reused AMR Chassis (wheels flush at Y = 0.00) & Realistic 1.76 m Operator */}
      <MobileRobot theme={theme} visualState={visualState} motionRef={motionRef} />
      <HumanFigure
        theme={theme}
        origin={[0, 0, 0]}
        distanceM={workerPresent ? 0.55 : 2.9}
        intruded={workerPresent && (restricted || missingFeed)}
        caseNumber={caseDetail.number}
        visualState={visualState}
        positionOverride={workerPos}
        yawOverride={workerYaw}
        showChord={false}
      />
      <CommandGateFlow theme={theme} visualState={visualState} />
    </>
  );
}
