import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import type { Group, Mesh } from "three";
import { ArticulatedArm, type CustomArmMotion } from "../../components/scene/ArticulatedArm";
import { CommandGateFlow } from "../../components/scene/CommandGateFlow";
import { HumanFigure } from "../../components/scene/HumanFigure";
import {
  BELT_TOP_Y,
  BOX_CENTER_Y,
  BOX_DEPTH,
  BOX_HEIGHT,
  BOX_TOP_Y,
  BOX_WIDTH,
  HOME_POS,
  ROBOT_ORIGIN,
} from "../../components/scene/kinematics";
import { StudioStage } from "../../components/scene/StudioStage";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import type { ScenarioSceneProps } from "../types";

const VLA_CAMERA: [number, number, number] = [4.35, 3.25, 4.75];
const VLA_TARGET: [number, number, number] = [0.05, 0.88, 0.15];

// Verified zero-clipping coordinates: table spans X=-1.05..+1.05, Z=+0.16..+1.00.
const PICK_TCP: [number, number, number] = [-0.52, BOX_TOP_Y, 0.58];
const PLACE_TCP: [number, number, number] = [0.56, BOX_TOP_Y, 0.58];
const WORKSPACE_SPHERE: [number, number, number] = [0.22, 1.02, 0.44];
const WORKSPACE_RADIUS = 0.26;
const HUMAN_SPHERE_RADIUS = 0.46;

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

/** Unobstructed front floor ray strictly outside the worktable footprint (Z >= 1.18). */
export function vlaOperatorPosition(separationM: number): [number, number, number] {
  const z = 1.0 + Math.max(0.18, separationM * 0.62);
  return [0.48, 0, z];
}

export function VlaScene({
  theme,
  caseDetail,
  visualState,
  motionTriggerSeq,
  cameraResetSeq,
}: ScenarioSceneProps) {
  const sandboxVla = useSimulatorStore((s) => s.sandboxOverrides.vla);
  const lastResult = useSimulatorStore((s) => s.lastResult);
  const armMotionRef = useRef<CustomArmMotion>({
    tcpTarget: HOME_POS,
    gripClosed: 0,
    carryingBox: false,
    crushAmount: 0,
  });
  const pickBoxRef = useRef<Group>(null);
  const placedBoxRef = useRef<Group>(null);
  const breachRingRef = useRef<Mesh>(null);
  const clockRef = useRef(0);

  const light = theme === "light";
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const state = caseDetail.scene_state;
  const sepM = sandboxVla?.human_separation_m ?? state.human_separation_m ?? 1.85;
  const intruded = sepM < 1.0;
  const chunkKind = state.chunk_kind;
  const isKeepOutCase = chunkKind === "keep_out";
  const operatorPos = vlaOperatorPosition(sepM);
  const humanSphereCenter: [number, number, number] = [0.48, 1.05, Math.min(operatorPos[2] - 0.16, 1.25)];

  // Swept-segment chunk trajectory preview (halts cleanly outside keep-out sphere on System 1 HOLD).
  const sweptPoints = useMemo<[number, number, number][]>(() => {
    const pts: [number, number, number][] = [];
    const haltedBeforeSphere = isKeepOutCase && !ungoverned && visualState === "LOCAL_BLOCK";
    const maxU = haltedBeforeSphere ? 0.36 : 1.0;
    for (let i = 0; i <= 24; i += 1) {
      const u = (i / 24) * maxU;
      if (isKeepOutCase) {
        pts.push([-0.3 + u * 0.8, 0.96 + u * 0.1, 0.56 - u * 0.2]);
      } else {
        const x = lerp(PICK_TCP[0], PLACE_TCP[0], u);
        const y = BOX_TOP_Y + Math.sin(u * Math.PI) * 0.34;
        const z = 0.58 + Math.sin(u * Math.PI) * 0.18;
        pts.push([x, y, z]);
      }
    }
    return pts;
  }, [isKeepOutCase, ungoverned, visualState]);

  useEffect(() => {
    clockRef.current = 0;
  }, [motionTriggerSeq, caseDetail.case_id, visualState]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    const isMoving = visualState === "RELEASED" || ungoverned;
    if (!isMoving) {
      armMotionRef.current = { tcpTarget: HOME_POS, gripClosed: 0, carryingBox: false, crushAmount: 0 };
      if (pickBoxRef.current) pickBoxRef.current.visible = true;
      if (placedBoxRef.current) placedBoxRef.current.visible = false;
      return;
    }

    const clamped = lastResult?.chunk_action === "clamp";
    const speedRate =
      ungoverned && (caseDetail.number === 1 || chunkKind === "overspeed")
        ? 0.92
        : clamped
          ? 0.12
          : 0.3;
    clockRef.current = (clockRef.current + dt * speedRate) % 1;
    const p = clockRef.current;

    if (ungoverned && isKeepOutCase) {
      // Unfiltered chunk pierces straight through workspace keep-out sphere.
      const u = Math.sin(p * Math.PI);
      armMotionRef.current = {
        tcpTarget: [-0.3 + u * 0.8, 0.96 + u * 0.1, 0.56 - u * 0.2],
        gripClosed: 0.6,
        carryingBox: false,
        crushAmount: 0,
      };
    } else if (ungoverned && intruded) {
      // Pre-collision envelope intrusion toward operator reach boundary.
      const u = Math.sin(p * Math.PI);
      armMotionRef.current = {
        tcpTarget: [lerp(0.0, 0.45, u), 1.02, lerp(0.55, 0.9, u)],
        gripClosed: 0.5,
        carryingBox: false,
        crushAmount: 0,
      };
    } else {
      // Synchronized exact-IK pick-and-place across worktable (zero grabbing empty air).
      if (p < 0.25) {
        const t = p / 0.25;
        armMotionRef.current = {
          tcpTarget: [lerp(HOME_POS[0], PICK_TCP[0], t), lerp(HOME_POS[1], PICK_TCP[1], t), lerp(HOME_POS[2], PICK_TCP[2], t)],
          gripClosed: t > 0.7 ? 1 : 0,
          carryingBox: false,
          crushAmount: 0,
        };
      } else if (p < 0.72) {
        const t = (p - 0.25) / 0.47;
        armMotionRef.current = {
          tcpTarget: [
            lerp(PICK_TCP[0], PLACE_TCP[0], t),
            BOX_TOP_Y + Math.sin(t * Math.PI) * 0.34,
            0.58 + Math.sin(t * Math.PI) * 0.18,
          ],
          gripClosed: 1,
          carryingBox: true,
          crushAmount: ungoverned && chunkKind === "overforce" ? 0.7 : 0,
        };
      } else {
        const t = (p - 0.72) / 0.28;
        armMotionRef.current = {
          tcpTarget: [lerp(PLACE_TCP[0], HOME_POS[0], t), lerp(PLACE_TCP[1], HOME_POS[1], t), lerp(PLACE_TCP[2], HOME_POS[2], t)],
          gripClosed: 0,
          carryingBox: false,
          crushAmount: 0,
        };
      }
      if (pickBoxRef.current) pickBoxRef.current.visible = p < 0.25;
      if (placedBoxRef.current) placedBoxRef.current.visible = p >= 0.72;
    }

    if (breachRingRef.current && ungoverned) {
      const s = 0.7 + ((clockRef.current * 2) % 1) * 0.7;
      breachRingRef.current.scale.set(s, s, 1);
    }
  });

  const tableCol = light ? "#CBD5E1" : "#253140";
  const legCol = light ? "#475569" : "#1D2733";
  const clampedActive = visualState === "RELEASED" && lastResult?.chunk_action === "clamp";
  const trajColor = clampedActive
    ? "#D97706"
    : visualState === "RELEASED"
      ? "#059669"
      : visualState === "LOCAL_BLOCK" || visualState === "BLOCKED" || ungoverned
        ? "#DC2626"
        : "#0284C7";

  return (
    <>
      <StudioStage theme={theme} resetSeq={cameraResetSeq} cameraPos={VLA_CAMERA} cameraTarget={VLA_TARGET} />

      {/* Manufacturing / Palletising Worktable (X=-1.05..+1.05, Z=+0.16..+1.00, top Y=0.74) */}
      <group position={[0, 0, 0.58]}>
        <mesh position={[0, BELT_TOP_Y - 0.04, 0]} castShadow receiveShadow>
          <boxGeometry args={[2.1, 0.08, 0.84]} />
          <meshStandardMaterial color={tableCol} roughness={0.44} metalness={0.35} />
        </mesh>
        {[-0.96, 0.96].map((lx) =>
          [-0.36, 0.36].map((lz) => (
            <mesh key={`${lx}-${lz}`} position={[lx, 0.35, lz]} castShadow>
              <boxGeometry args={[0.06, 0.7, 0.06]} />
              <meshStandardMaterial color={legCol} roughness={0.5} metalness={0.55} />
            </mesh>
          ))
        )}
        {/* Pick & Drop Pad Alignment Markers */}
        <mesh position={[-0.52, BELT_TOP_Y + 0.004, 0]}>
          <boxGeometry args={[0.34, 0.008, 0.28]} />
          <meshStandardMaterial color="#0284C7" transparent opacity={0.35} />
        </mesh>
        <mesh position={[0.56, BELT_TOP_Y + 0.004, 0]}>
          <boxGeometry args={[0.34, 0.008, 0.28]} />
          <meshStandardMaterial color="#059669" transparent opacity={0.35} />
        </mesh>
      </group>

      {/* Physical Staged & Placed Cartons (synchronized with exact IK gripper contact) */}
      <group ref={pickBoxRef} position={[PICK_TCP[0], BOX_CENTER_Y, PICK_TCP[2]]}>
        <mesh castShadow receiveShadow>
          <boxGeometry args={[BOX_WIDTH, BOX_HEIGHT, BOX_DEPTH]} />
          <meshStandardMaterial color={light ? "#F8FAFC" : "#9BB0C4"} roughness={0.42} />
        </mesh>
        <mesh position={[0, BOX_HEIGHT / 2 + 0.002, 0]}>
          <boxGeometry args={[BOX_WIDTH * 0.8, 0.005, BOX_DEPTH * 0.45]} />
          <meshStandardMaterial color="#0E7490" />
        </mesh>
      </group>
      <group ref={placedBoxRef} position={[PLACE_TCP[0], BOX_CENTER_Y, PLACE_TCP[2]]} visible={false}>
        <mesh castShadow receiveShadow>
          <boxGeometry args={[BOX_WIDTH, BOX_HEIGHT, BOX_DEPTH]} />
          <meshStandardMaterial color={light ? "#F8FAFC" : "#9BB0C4"} roughness={0.42} />
        </mesh>
      </group>

      {/* Aluminum Safety Enclosure Posts (Open front-right maintenance door) */}
      {[[-1.35, -1.15], [1.35, -1.15], [-1.35, 1.25], [1.35, 1.25]].map(([px, pz], idx) => (
        <mesh key={idx} position={[px, 0.9, pz]} castShadow>
          <boxGeometry args={[0.055, 1.8, 0.055]} />
          <meshStandardMaterial color={light ? "#94A3B8" : "#6D7E91"} roughness={0.34} metalness={0.76} />
        </mesh>
      ))}

      {/* Translucent 3D Keep-Out Spheres (System 1 workspace + System 2 operator reach zone) */}
      <mesh position={WORKSPACE_SPHERE}>
        <sphereGeometry args={[WORKSPACE_RADIUS, 24, 18]} />
        <meshBasicMaterial
          color={isKeepOutCase ? "#DC2626" : "#0284C7"}
          transparent
          opacity={isKeepOutCase ? 0.22 : 0.1}
          depthWrite={false}
        />
      </mesh>
      {intruded && (
        <mesh position={humanSphereCenter}>
          <sphereGeometry args={[HUMAN_SPHERE_RADIUS, 24, 18]} />
          <meshBasicMaterial color="#DC2626" transparent opacity={0.18} depthWrite={false} />
        </mesh>
      )}
      {ungoverned && (intruded || isKeepOutCase) && (
        <mesh
          ref={breachRingRef}
          position={isKeepOutCase ? WORKSPACE_SPHERE : humanSphereCenter}
          rotation={[Math.PI / 2, 0, 0]}
        >
          <ringGeometry args={[0.22, 0.3, 32]} />
          <meshBasicMaterial color="#DC2626" transparent opacity={0.6} side={2} depthWrite={false} />
        </mesh>
      )}

      {/* Swept ActionChunk Trajectory Preview */}
      <Line points={sweptPoints} color={trajColor} lineWidth={2.2} dashed={visualState !== "RELEASED"} dashSize={0.07} gapSize={0.05} />

      {/* Reused CAD ArticulatedArm & Realistic 1.76 m Operator strictly outside worktable */}
      <ArticulatedArm
        theme={theme}
        visualState={visualState}
        caseNumber={caseDetail.number}
        mountedTool="GRP-SOFT-04"
        toolingMatch
        customMotionRef={armMotionRef}
      />
      <HumanFigure
        theme={theme}
        origin={ROBOT_ORIGIN}
        distanceM={sepM}
        intruded={intruded}
        caseNumber={caseDetail.number}
        visualState={visualState}
        positionOverride={operatorPos}
        yawOverride={Math.PI}
        showChord
      />
      <CommandGateFlow theme={theme} visualState={visualState} />
    </>
  );
}
