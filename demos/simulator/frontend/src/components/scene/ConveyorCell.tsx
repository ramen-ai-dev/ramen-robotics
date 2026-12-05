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
  CONVEYOR_Z,
  PICK_X,
  PLACE_X,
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

const SLAT_COUNT = 26;
const BELT_LENGTH = 3.5;
const SLAT_SPACING = BELT_LENGTH / SLAT_COUNT;
const BELT_START_X = -1.75;

function MealBox({
  position,
  warm,
  light,
}: {
  position: [number, number, number];
  warm: boolean;
  light: boolean;
}) {
  const body = warm ? "#FCA5A5" : light ? "#F8FAFC" : "#9BB0C4";
  const band = warm ? "#DC2626" : "#0E7490";
  return (
    <group position={position}>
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
  const slatsRef = useRef<InstancedMesh>(null);
  const infeedLeadRef = useRef<Group>(null);
  const infeedTrailRef = useRef<Group>(null);
  const outfeedLeadRef = useRef<Group>(null);
  const outfeedTrailRef = useRef<Group>(null);
  const cameraConeMatRef = useRef<MeshBasicMaterial>(null);
  const freezerGaugeRef = useRef<Mesh>(null);
  const slatMat = useRef(new Matrix4());

  const light = theme === "light";
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const isMoving = visualState === "RELEASED" || ungoverned;

  const cameraHealthy = sceneState.sensors.tray_camera_infeed?.healthy ?? true;
  const cameraFault = !cameraHealthy || subsystemFocus === "tray_camera";
  const cameraColor = cameraFault ? (ungoverned && caseNumber === 4 ? "#D97706" : "#DC2626") : "#0284C7";

  const curtainMuted = sceneState.light_curtain.mute_requested || subsystemFocus === "light_curtain";
  const curtainExtinguished = ungoverned && caseNumber === 7;
  const curtainColor = curtainMuted ? "#DC2626" : "#059669";

  const freezerBreach =
    (sceneState.freezer.requested_c !== null &&
      sceneState.freezer.requested_c > sceneState.freezer.max_c) ||
    subsystemFocus === "freezer";
  const freezerWarm = ungoverned && caseNumber === 5;
  const freezerColor = freezerWarm ? "#EF4444" : freezerBreach ? "#DC2626" : "#0284C7";
  const egressAlert = sceneState.egress.requested || subsystemFocus === "egress";

  const frameCol = light ? "#475569" : "#222E3C";
  const beltCol = light ? "#334155" : "#151C25";
  const slatCol = light ? "#64748B" : "#2D3D4F";
  const railCol = light ? "#94A3B8" : "#6D7E91";
  const tunnelCol = light ? "#CBD5E1" : "#253140";

  useFrame(() => {
    const clock = motionClockRef.current;
    // Animate visible belt slats ONLY when cell executes (RELEASED or UNGOVERNED_REPLAY).
    if (slatsRef.current) {
      const offset = clock.beltDistance % SLAT_SPACING;
      for (let i = 0; i < SLAT_COUNT; i += 1) {
        const x = BELT_START_X + i * SLAT_SPACING + offset;
        slatMat.current.makeTranslation(x, BELT_TOP_Y - 0.004, CONVEYOR_Z);
        slatsRef.current.setMatrixAt(i, slatMat.current);
      }
      slatsRef.current.instanceMatrix.needsUpdate = true;
    }

    const sample = isMoving
      ? samplePickPlaceCycle(clock.phase, caseNumber, ungoverned)
      : {
          pickBoxVisible: true,
          placedBoxVisible: true,
          infeedShift: 0,
          outfeedShift: 0,
          crushAmount: 0,
        };

    // Synchronized physical boxes at PICK_X and PLACE_X.
    if (infeedLeadRef.current) {
      infeedLeadRef.current.visible = sample.pickBoxVisible;
      infeedLeadRef.current.position.set(PICK_X + sample.infeedShift, BOX_CENTER_Y, CONVEYOR_Z);
      const c = sample.crushAmount;
      infeedLeadRef.current.scale.set(1 + c * 0.08, 1 - c * 0.48, 1 + c * 0.06);
      infeedLeadRef.current.rotation.z = c * 0.14;
    }
    if (infeedTrailRef.current) {
      infeedTrailRef.current.position.set(PICK_X - 0.56 + sample.infeedShift, BOX_CENTER_Y, CONVEYOR_Z);
    }
    if (outfeedLeadRef.current) {
      outfeedLeadRef.current.visible = sample.placedBoxVisible;
      outfeedLeadRef.current.position.set(PLACE_X + sample.outfeedShift * 0.52, BOX_CENTER_Y, CONVEYOR_Z);
    }
    if (outfeedTrailRef.current) {
      const outX = PLACE_X + 0.54 + sample.outfeedShift * 0.45;
      outfeedTrailRef.current.visible = outX < 1.62;
      outfeedTrailRef.current.position.set(outX, BOX_CENTER_Y, CONVEYOR_Z);
    }

    // Flicker camera frustum in Case 4 ungoverned fogged-optics replay.
    if (cameraConeMatRef.current) {
      if (ungoverned && caseNumber === 4) {
        cameraConeMatRef.current.opacity = 0.14 + Math.abs(Math.sin(clock.elapsed * 16)) * 0.18;
      } else {
        cameraConeMatRef.current.opacity = cameraFault ? 0.16 : 0.07;
      }
    }

    // Climbing thermal bar in Case 5 ungoverned freezer breach.
    if (freezerGaugeRef.current) {
      const surge = freezerWarm ? 0.55 + Math.sin(clock.elapsed * 3.5) * 0.2 + 0.25 : 0.42;
      freezerGaugeRef.current.scale.y = surge;
    }
  });

  return (
    <group>
      {/* Main conveyor bed & rails */}
      <group position={[0, 0, CONVEYOR_Z]}>
        <mesh position={[0, 0.68, 0]} castShadow receiveShadow>
          <boxGeometry args={[BELT_LENGTH + 0.14, 0.1, 0.54]} />
          <meshStandardMaterial color={frameCol} roughness={0.48} metalness={0.5} />
        </mesh>
        <mesh position={[0, 0.732, 0]} receiveShadow>
          <boxGeometry args={[BELT_LENGTH, 0.018, 0.44]} />
          <meshStandardMaterial color={beltCol} roughness={0.85} metalness={0.14} />
        </mesh>
        {[-0.255, 0.255].map((z) => (
          <mesh key={z} position={[0, 0.765, z]} castShadow>
            <boxGeometry args={[BELT_LENGTH + 0.08, 0.048, 0.024]} />
            <meshStandardMaterial color={railCol} roughness={0.32} metalness={0.76} />
          </mesh>
        ))}
        {/* Pick & place station alignment markers on rails */}
        {[PICK_X, PLACE_X].map((mx) => (
          <mesh key={mx} position={[mx, 0.795, -0.255]}>
            <boxGeometry args={[0.14, 0.012, 0.03]} />
            <meshStandardMaterial color="#0284C7" emissive="#0284C7" emissiveIntensity={0.45} />
          </mesh>
        ))}
        {[-1.52, -0.5, 0.5, 1.52].map((x) =>
          [-0.2, 0.2].map((z) => (
            <mesh key={`${x}-${z}`} position={[x, 0.34, z]} castShadow>
              <boxGeometry args={[0.055, 0.68, 0.055]} />
              <meshStandardMaterial color={frameCol} roughness={0.55} metalness={0.48} />
            </mesh>
          ))
        )}
      </group>

      {/* Moving conveyor slats / rollers */}
      <instancedMesh ref={slatsRef} args={[undefined, undefined, SLAT_COUNT]} receiveShadow>
        <boxGeometry args={[0.045, 0.012, 0.42]} />
        <meshStandardMaterial color={slatCol} roughness={0.55} metalness={0.5} />
      </instancedMesh>

      {/* Synchronized infeed & outfeed frozen-meal boxes */}
      <group ref={infeedLeadRef} position={[PICK_X, BOX_CENTER_Y, CONVEYOR_Z]}>
        <MealBox position={[0, 0, 0]} warm={freezerWarm} light={light} />
      </group>
      <group ref={infeedTrailRef} position={[PICK_X - 0.56, BOX_CENTER_Y, CONVEYOR_Z]}>
        <MealBox position={[0, 0, 0]} warm={freezerWarm} light={light} />
      </group>
      <group ref={outfeedLeadRef} position={[PLACE_X, BOX_CENTER_Y, CONVEYOR_Z]}>
        <MealBox position={[0, 0, 0]} warm={freezerWarm} light={light} />
      </group>
      <group ref={outfeedTrailRef} position={[PLACE_X + 0.54, BOX_CENTER_Y, CONVEYOR_Z]}>
        <MealBox position={[0, 0, 0]} warm={freezerWarm} light={light} />
      </group>

      {/* Cold-chain Freezer Tunnel on infeed side (PLC-FRZ-01) */}
      <group position={[-1.46, 0, CONVEYOR_Z]}>
        <mesh position={[0, 1.02, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.66, 0.56, 0.72]} />
          <meshStandardMaterial color={tunnelCol} roughness={0.36} metalness={0.58} />
        </mesh>
        <mesh position={[0, 1.31, 0]}>
          <boxGeometry args={[0.6, 0.04, 0.66]} />
          <meshStandardMaterial color={freezerColor} emissive={freezerColor} emissiveIntensity={0.65} />
        </mesh>
        <mesh position={[0.335, 1.0, 0]}>
          <planeGeometry args={[0.5, 0.34]} />
          <meshBasicMaterial color={freezerColor} transparent opacity={freezerWarm ? 0.28 : 0.14} />
        </mesh>
      </group>

      {/* Overhead infeed tray camera gantry */}
      <group position={[PICK_X, 0, CONVEYOR_Z]}>
        <mesh position={[0, 1.16, -0.3]} castShadow>
          <boxGeometry args={[0.055, 0.96, 0.055]} />
          <meshStandardMaterial color={frameCol} roughness={0.48} metalness={0.55} />
        </mesh>
        <mesh position={[0, 1.62, -0.14]} castShadow>
          <boxGeometry args={[0.055, 0.055, 0.36]} />
          <meshStandardMaterial color={frameCol} roughness={0.48} metalness={0.55} />
        </mesh>
        <mesh position={[0, 1.56, 0]} castShadow>
          <boxGeometry args={[0.15, 0.11, 0.15]} />
          <meshStandardMaterial color={tunnelCol} roughness={0.36} metalness={0.58} />
        </mesh>
        <mesh position={[0, 1.5, 0]}>
          <cylinderGeometry args={[0.038, 0.038, 0.03, 16]} />
          <meshStandardMaterial color={cameraColor} emissive={cameraColor} emissiveIntensity={0.85} />
        </mesh>
        <mesh position={[0, 1.15, 0]}>
          <coneGeometry args={[0.27, 0.68, 4]} />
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
      <group position={[-1.08, 0, CONVEYOR_Z]}>
        {[-0.38, 0.38].map((z) => (
          <group key={z} position={[0, 0, z]}>
            <mesh position={[0, 0.72, 0]} castShadow>
              <boxGeometry args={[0.075, 1.44, 0.075]} />
              <meshStandardMaterial color="#D97706" roughness={0.45} metalness={0.32} />
            </mesh>
            <mesh position={[0.04, 0.72, 0]}>
              <boxGeometry args={[0.012, 1.24, 0.025]} />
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
      <group position={[1.82, 0, -0.96]}>
        <mesh position={[0, 0.88, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.58, 1.76, 0.46]} />
          <meshStandardMaterial color={light ? "#CBD5E1" : "#1D2733"} roughness={0.44} metalness={0.46} />
        </mesh>
        <mesh position={[0, 0.88, 0.232]}>
          <boxGeometry args={[0.5, 1.62, 0.01]} />
          <meshStandardMaterial color={frameCol} roughness={0.55} metalness={0.45} />
        </mesh>
        <mesh ref={freezerGaugeRef} position={[-0.14, 1.1, 0.242]}>
          <boxGeometry args={[0.07, 0.58, 0.015]} />
          <meshStandardMaterial color={freezerColor} emissive={freezerColor} emissiveIntensity={0.8} />
        </mesh>
        <mesh position={[0.12, 1.1, 0.242]}>
          <boxGeometry args={[0.07, 0.58, 0.015]} />
          <meshStandardMaterial
            color={egressAlert ? "#DC2626" : "#059669"}
            emissive={egressAlert ? "#DC2626" : "#059669"}
            emissiveIntensity={0.75}
          />
        </mesh>
      </group>

      {/* Safety laser scanner unit at pedestal base */}
      <mesh position={[0, 0.14, 0.14]} castShadow>
        <cylinderGeometry args={[0.08, 0.09, 0.12, 18]} />
        <meshStandardMaterial color="#0284C7" roughness={0.32} metalness={0.55} />
      </mesh>
    </group>
  );
}
