import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useRef, type MutableRefObject } from "react";
import { Matrix4, type Group, type InstancedMesh, type Mesh, type MeshBasicMaterial } from "three";
import type { VisualGateState, WorkcellSceneState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";
import {
  BELT_TOP_Y,
  BOX_CENTER_Y,
  BOX_DEPTH,
  BOX_HEIGHT,
  BOX_WIDTH,
  INFEED_Z,
  PICK_X,
  samplePickPlaceCycle,
  type MotionClock,
} from "./kinematics";

interface ConveyorCellProps {
  theme: ThemeMode;
  sceneState: WorkcellSceneState;
  caseNumber: number;
  subsystemFocus: string;
  visualState: VisualGateState;
  motionClockRef: MutableRefObject<MotionClock>;
}

const ROLLER_COUNT = 16;
const BELT_START_X = -1.62;
const BELT_END_X = -0.18;
const BELT_LEN = BELT_END_X - BELT_START_X;
const BELT_MID_X = (BELT_START_X + BELT_END_X) / 2;

function MealTray({ warm, light }: { warm: boolean; light: boolean }) {
  const body = warm ? "#FCA5A5" : light ? "#F8FAFC" : "#9BB0C4";
  const band = warm ? "#DC2626" : "#0E7490";
  return (
    <group>
      <mesh castShadow receiveShadow>
        <boxGeometry args={[BOX_WIDTH, BOX_HEIGHT, BOX_DEPTH]} />
        <meshStandardMaterial color={body} roughness={0.42} metalness={0.18} />
      </mesh>
      <mesh position={[0, BOX_HEIGHT / 2 + 0.002, 0]}>
        <boxGeometry args={[BOX_WIDTH * 0.82, 0.005, BOX_DEPTH * 0.45]} />
        <meshStandardMaterial color={band} roughness={0.45} metalness={0.2} />
      </mesh>
    </group>
  );
}

export function ConveyorCell({
  theme,
  sceneState,
  caseNumber,
  subsystemFocus,
  visualState,
  motionClockRef,
}: ConveyorCellProps) {
  const rollersRef = useRef<InstancedMesh>(null);
  const infeedLeadRef = useRef<Group>(null);
  const infeedMidRef = useRef<Group>(null);
  const infeedBackRef = useRef<Group>(null);
  const cameraConeMatRef = useRef<MeshBasicMaterial>(null);
  const freezerGaugeRef = useRef<Mesh>(null);
  const rollerMat = useRef(new Matrix4());

  const light = theme === "light";
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const isMoving = visualState === "RELEASED" || ungoverned;

  const cameraHealthy = sceneState.sensors?.tray_camera_infeed?.healthy ?? true;
  const cameraFault = !cameraHealthy || subsystemFocus === "tray_camera";
  const cameraColor = cameraFault ? (ungoverned && caseNumber === 4 ? "#D97706" : "#DC2626") : "#0284C7";

  const curtainMuted = (sceneState.light_curtain?.mute_requested ?? false) || subsystemFocus === "light_curtain";
  const curtainExtinguished = ungoverned && caseNumber === 7;
  const curtainColor = curtainMuted ? "#DC2626" : "#059669";

  const freezerBreach =
    (sceneState.freezer?.requested_c != null &&
      sceneState.freezer.requested_c > (sceneState.freezer.max_c ?? -18)) ||
    subsystemFocus === "freezer";
  const freezerWarm = ungoverned && caseNumber === 5;
  const freezerColor = freezerWarm ? "#EF4444" : freezerBreach ? "#DC2626" : "#0284C7";
  const egressAlert = (sceneState.egress?.requested ?? false) || subsystemFocus === "egress";

  const frameCol = light ? "#475569" : "#222E3C";
  const rollerCol = light ? "#94A3B8" : "#64748B";
  const railCol = light ? "#94A3B8" : "#6D7E91";
  const tunnelCol = light ? "#CBD5E1" : "#253140";

  useFrame(() => {
    const clock = motionClockRef.current;

    // Spin cylindrical rollers around Z only when cell is executing.
    if (rollersRef.current) {
      for (let i = 0; i < ROLLER_COUNT; i += 1) {
        const x = BELT_START_X + 0.06 + (i / (ROLLER_COUNT - 1)) * (BELT_LEN - 0.12);
        rollerMat.current.makeRotationX(Math.PI / 2);
        rollerMat.current.multiply(new Matrix4().makeRotationY(clock.rollerAngle));
        rollerMat.current.setPosition(x, BELT_TOP_Y - 0.02, INFEED_Z);
        rollersRef.current.setMatrixAt(i, rollerMat.current);
      }
      rollersRef.current.instanceMatrix.needsUpdate = true;
    }

    const sample = isMoving
      ? samplePickPlaceCycle(clock.phase, clock.cycleCount, caseNumber, ungoverned)
      : { pickBoxVisible: true, infeedShift: 0, crushAmount: 0 };

    if (infeedLeadRef.current) {
      infeedLeadRef.current.visible = sample.pickBoxVisible;
      infeedLeadRef.current.position.set(PICK_X + sample.infeedShift, BOX_CENTER_Y, INFEED_Z);
      const c = sample.crushAmount;
      infeedLeadRef.current.scale.set(1 + c * 0.08, 1 - c * 0.48, 1 + c * 0.06);
      infeedLeadRef.current.rotation.z = c * 0.14;
    }
    if (infeedMidRef.current) {
      infeedMidRef.current.position.set(PICK_X - 0.48 + sample.infeedShift, BOX_CENTER_Y, INFEED_Z);
    }
    if (infeedBackRef.current) {
      infeedBackRef.current.position.set(PICK_X - 0.96 + sample.infeedShift, BOX_CENTER_Y, INFEED_Z);
    }

    if (cameraConeMatRef.current) {
      if (ungoverned && caseNumber === 4) {
        cameraConeMatRef.current.opacity = 0.14 + Math.abs(Math.sin(clock.elapsed * 16)) * 0.18;
      } else {
        cameraConeMatRef.current.opacity = cameraFault ? 0.16 : 0.07;
      }
    }

    if (freezerGaugeRef.current) {
      freezerGaugeRef.current.scale.y = freezerWarm ? 0.62 + Math.sin(clock.elapsed * 3.5) * 0.22 + 0.18 : 0.42;
    }
  });

  return (
    <group>
      {/* Linear Infeed Roller Conveyor terminating cleanly at the Pick Station end-stop */}
      <group position={[BELT_MID_X, 0, INFEED_Z]}>
        <mesh position={[0, 0.68, 0]} castShadow receiveShadow>
          <boxGeometry args={[BELT_LEN + 0.08, 0.09, 0.5]} />
          <meshStandardMaterial color={frameCol} roughness={0.48} metalness={0.5} />
        </mesh>
        {[-0.24, 0.24].map((z) => (
          <mesh key={z} position={[0, 0.76, z]} castShadow>
            <boxGeometry args={[BELT_LEN + 0.08, 0.048, 0.024]} />
            <meshStandardMaterial color={railCol} roughness={0.32} metalness={0.78} />
          </mesh>
        ))}
        {/* Pneumatic Pick Station end-stop bumper */}
        <mesh position={[BELT_LEN / 2 + 0.02, 0.77, 0]} castShadow>
          <boxGeometry args={[0.04, 0.1, 0.5]} />
          <meshStandardMaterial color="#0284C7" roughness={0.36} metalness={0.5} />
        </mesh>
        {[-0.64, 0.0, 0.64].map((lx) =>
          [-0.19, 0.19].map((lz) => (
            <mesh key={`${lx}-${lz}`} position={[lx, 0.34, lz]} castShadow>
              <boxGeometry args={[0.052, 0.68, 0.052]} />
              <meshStandardMaterial color={frameCol} roughness={0.52} metalness={0.48} />
            </mesh>
          ))
        )}
      </group>

      {/* Spinning cylindrical conveyor rollers */}
      <instancedMesh ref={rollersRef} args={[undefined, undefined, ROLLER_COUNT]} castShadow receiveShadow>
        <cylinderGeometry args={[0.024, 0.024, 0.44, 10]} />
        <meshStandardMaterial color={rollerCol} roughness={0.35} metalness={0.78} />
      </instancedMesh>

      {/* Marked Pick Station optical staging guides */}
      <group position={[PICK_X, BELT_TOP_Y + 0.05, INFEED_Z]}>
        {[-0.255, 0.255].map((z) => (
          <mesh key={z} position={[0, 0, z]}>
            <boxGeometry args={[0.24, 0.016, 0.032]} />
            <meshStandardMaterial color="#0284C7" emissive="#0284C7" emissiveIntensity={0.5} />
          </mesh>
        ))}
      </group>

      {/* Synchronized incoming meal trays emerging from Freezer Tunnel */}
      <group ref={infeedLeadRef} position={[PICK_X, BOX_CENTER_Y, INFEED_Z]}>
        <MealTray warm={freezerWarm} light={light} />
      </group>
      <group ref={infeedMidRef} position={[PICK_X - 0.48, BOX_CENTER_Y, INFEED_Z]}>
        <MealTray warm={freezerWarm} light={light} />
      </group>
      <group ref={infeedBackRef} position={[PICK_X - 0.96, BOX_CENTER_Y, INFEED_Z]}>
        <MealTray warm={freezerWarm} light={light} />
      </group>

      {/* Cold-chain Stainless Freezer Tunnel with strip-curtain slats & top cooling manifold */}
      <group position={[-1.66, 0, INFEED_Z]}>
        <mesh position={[0, 1.04, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.68, 0.62, 0.74]} />
          <meshStandardMaterial color={tunnelCol} roughness={0.34} metalness={0.62} />
        </mesh>
        {/* Top condenser & insulated refrigerant manifold */}
        <mesh position={[0, 1.43, 0]} castShadow>
          <boxGeometry args={[0.46, 0.16, 0.48]} />
          <meshStandardMaterial color={frameCol} roughness={0.44} metalness={0.55} />
        </mesh>
        {[-0.12, 0.12].map((pz) => (
          <mesh key={pz} position={[0.12, 1.54, pz]} rotation={[0, 0, Math.PI / 2]}>
            <cylinderGeometry args={[0.022, 0.022, 0.36, 12]} />
            <meshStandardMaterial color={freezerColor} roughness={0.35} metalness={0.6} />
          </mesh>
        ))}
        {/* Translucent freezer strip-curtain slats at tunnel exit */}
        {[-0.18, -0.09, 0, 0.09, 0.18].map((sz) => (
          <mesh key={sz} position={[0.345, 0.95, sz]}>
            <boxGeometry args={[0.01, 0.36, 0.072]} />
            <meshBasicMaterial color={freezerColor} transparent opacity={freezerWarm ? 0.34 : 0.22} />
          </mesh>
        ))}
      </group>

      {/* Overhead Inspection Camera gantry */}
      <group position={[-0.78, 0, INFEED_Z]}>
        <mesh position={[0, 1.16, -0.3]} castShadow>
          <boxGeometry args={[0.052, 0.96, 0.052]} />
          <meshStandardMaterial color={frameCol} roughness={0.48} metalness={0.55} />
        </mesh>
        <mesh position={[0, 1.62, -0.14]} castShadow>
          <boxGeometry args={[0.052, 0.052, 0.36]} />
          <meshStandardMaterial color={frameCol} roughness={0.48} metalness={0.55} />
        </mesh>
        <mesh position={[0, 1.56, 0]} castShadow>
          <boxGeometry args={[0.15, 0.11, 0.15]} />
          <meshStandardMaterial color={tunnelCol} roughness={0.36} metalness={0.6} />
        </mesh>
        <mesh position={[0, 1.5, 0]}>
          <cylinderGeometry args={[0.038, 0.038, 0.03, 16]} />
          <meshStandardMaterial color={cameraColor} emissive={cameraColor} emissiveIntensity={0.85} />
        </mesh>
        <mesh position={[0, 1.15, 0]}>
          <coneGeometry args={[0.25, 0.66, 4]} />
          <meshBasicMaterial
            ref={cameraConeMatRef}
            color={cameraColor}
            transparent
            opacity={cameraFault ? 0.16 : 0.07}
            wireframe={!cameraFault}
          />
        </mesh>
      </group>

      {/* High-visibility Infeed Light Curtain stanchions (LC_INFEED_A) */}
      <group position={[-1.16, 0, INFEED_Z]}>
        {[-0.38, 0.38].map((z) => (
          <group key={z} position={[0, 0, z]}>
            <mesh position={[0, 0.72, 0]} castShadow>
              <boxGeometry args={[0.072, 1.44, 0.072]} />
              <meshStandardMaterial color="#D97706" roughness={0.42} metalness={0.35} />
            </mesh>
            <mesh position={[0.04, 0.72, 0]}>
              <boxGeometry args={[0.012, 1.24, 0.024]} />
              <meshStandardMaterial
                color={curtainExtinguished ? "#475569" : curtainColor}
                emissive={curtainExtinguished ? "#000000" : curtainColor}
                emissiveIntensity={curtainExtinguished ? 0 : 0.8}
              />
            </mesh>
          </group>
        ))}
        {!curtainExtinguished &&
          [0.34, 0.62, 0.9, 1.18].map((y) => (
            <Line
              key={y}
              points={[
                [0, y, -0.34],
                [0, y, 0.34],
              ]}
              color={curtainColor}
              lineWidth={1.8}
              transparent
              opacity={0.85}
            />
          ))}
      </group>

      {/* Cell Controller, Freezer PLC & Egress Cabinet */}
      <group position={[1.95, 0, -1.2]}>
        <mesh position={[0, 0.88, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.56, 1.76, 0.44]} />
          <meshStandardMaterial color={light ? "#CBD5E1" : "#1D2733"} roughness={0.42} metalness={0.48} />
        </mesh>
        <mesh position={[0, 0.88, 0.224]}>
          <boxGeometry args={[0.48, 1.62, 0.01]} />
          <meshStandardMaterial color={frameCol} roughness={0.55} metalness={0.45} />
        </mesh>
        <mesh ref={freezerGaugeRef} position={[-0.13, 1.1, 0.234]}>
          <boxGeometry args={[0.068, 0.56, 0.015]} />
          <meshStandardMaterial color={freezerColor} emissive={freezerColor} emissiveIntensity={0.8} />
        </mesh>
        <mesh position={[0.12, 1.1, 0.234]}>
          <boxGeometry args={[0.068, 0.56, 0.015]} />
          <meshStandardMaterial
            color={egressAlert ? "#DC2626" : "#059669"}
            emissive={egressAlert ? "#DC2626" : "#059669"}
            emissiveIntensity={0.75}
          />
        </mesh>
      </group>

      {/* Safety laser scanner unit at robot pedestal */}
      <mesh position={[0, 0.14, 0.14]} castShadow>
        <cylinderGeometry args={[0.08, 0.09, 0.12, 18]} />
        <meshStandardMaterial color="#0284C7" roughness={0.32} metalness={0.55} />
      </mesh>
    </group>
  );
}
