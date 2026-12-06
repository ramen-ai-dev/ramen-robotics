import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import type { Group } from "three";
import { ArticulatedArm, type CustomArmMotion } from "../../components/scene/ArticulatedArm";
import { CommandGateFlow } from "../../components/scene/CommandGateFlow";
import { HumanFigure } from "../../components/scene/HumanFigure";
import { HumanoidRobot, type HumanoidMotionMode } from "../../components/scene/HumanoidRobot";
import { SafetyVolume } from "../../components/scene/SafetyVolume";
import { StudioStage } from "../../components/scene/StudioStage";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import type { ScenarioSceneProps } from "../types";

const CHESS_CAM_POS: [number, number, number] = [1.95, 1.85, 2.25];
const CHESS_CAM_TARGET: [number, number, number] = [0, 0.82, 0.45];
const HUMANOID_CAM_POS: [number, number, number] = [2.6, 2.05, 2.9];
const HUMANOID_CAM_TARGET: [number, number, number] = [0, 0.92, 0.45];

const PIECE_PICK: [number, number, number] = [-0.14, 0.875, 0.44];
const PIECE_PLACE: [number, number, number] = [0.14, 0.875, 0.62];
const CHESS_HOME: [number, number, number] = [0.0, 1.16, 0.36];

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

export function HumanoidScene({
  theme,
  visualState,
  caseDetail,
  cameraResetSeq,
}: ScenarioSceneProps) {
  const lastResult = useSimulatorStore((s) => s.lastResult);
  const customMotionRef = useRef<CustomArmMotion>({
    tcpTarget: CHESS_HOME,
    gripClosed: 0,
    carryingBox: false,
    crushAmount: 0,
  });
  const knightRef = useRef<Group>(null);
  const phaseRef = useRef(0);

  const light = theme === "light";
  const caseNumber = caseDetail?.number ?? 1;
  const stageMode =
    (lastResult?.scene_state?.stage_mode as "chess" | "humanoid" | undefined) ??
    caseDetail?.scene_state?.stage_mode ??
    (caseNumber === 1 || caseNumber === 5 ? "chess" : "humanoid");
  const cleared =
    Boolean(lastResult?.scene_state?.cleared) || Boolean(caseDetail?.scene_state?.cleared);
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const released = visualState === "RELEASED";

  useEffect(() => {
    phaseRef.current = 0;
  }, [caseNumber, visualState, cleared]);

  const squares = useMemo(() => {
    const list: { x: number; z: number; dark: boolean; key: string }[] = [];
    for (let r = 0; r < 8; r += 1) {
      for (let c = 0; c < 8; c += 1) {
        list.push({
          x: -0.245 + c * 0.07,
          z: 0.275 + r * 0.07,
          dark: (r + c) % 2 === 1,
          key: `${r}-${c}`,
        });
      }
    }
    return list;
  }, []);

  useFrame((_, delta) => {
    if (stageMode !== "chess") return;
    const dt = Math.min(delta, 0.05);
    let tcp: [number, number, number] = CHESS_HOME;
    let grip = 0;
    let knightPos: [number, number, number] = [PIECE_PICK[0], 0.8, PIECE_PICK[2]];

    if (ungoverned && caseNumber === 1) {
      // Ungoverned Moscow chess arm descends directly onto occupied opponent hand square (pre-contact pulse).
      phaseRef.current = (phaseRef.current + dt * 0.55) % 1;
      const p = phaseRef.current;
      const u = p < 0.5 ? p * 2 : (1 - p) * 2;
      tcp = [lerp(0.0, 0.06, u), lerp(1.14, 0.90, u), lerp(0.36, 0.62, u)];
      grip = u > 0.7 ? 1 : 0.2;
    } else if (released && caseNumber === 5) {
      // Verified guarded chess move: exact gripper-to-knight pick & place with zero mid-air gap.
      phaseRef.current = (phaseRef.current + dt * 0.34) % 1;
      const p = phaseRef.current;
      if (p < 0.25) {
        const u = p / 0.25;
        tcp = [lerp(CHESS_HOME[0], PIECE_PICK[0], u), lerp(CHESS_HOME[1], PIECE_PICK[1], u), lerp(CHESS_HOME[2], PIECE_PICK[2], u)];
        grip = u > 0.85 ? 1 : 0;
      } else if (p < 0.65) {
        const u = (p - 0.25) / 0.4;
        const arcY = 0.14 * Math.sin(u * Math.PI);
        tcp = [lerp(PIECE_PICK[0], PIECE_PLACE[0], u), PIECE_PICK[1] + arcY, lerp(PIECE_PICK[2], PIECE_PLACE[2], u)];
        grip = 1;
        knightPos = [tcp[0], tcp[1] - 0.075, tcp[2]];
      } else {
        const u = (p - 0.65) / 0.35;
        tcp = [lerp(PIECE_PLACE[0], CHESS_HOME[0], u), lerp(PIECE_PLACE[1], CHESS_HOME[1], u), lerp(PIECE_PLACE[2], CHESS_HOME[2], u)];
        grip = 0;
        knightPos = [PIECE_PLACE[0], 0.8, PIECE_PLACE[2]];
      }
    }

    customMotionRef.current = { tcpTarget: tcp, gripClosed: grip, carryingBox: false, crushAmount: 0 };
    if (knightRef.current) {
      knightRef.current.position.set(...knightPos);
    }
  });

  const humanoidMode: HumanoidMotionMode =
    released && cleared
      ? "safe_routine"
      : ungoverned && caseNumber === 2
        ? "crowd_lunge"
        : ungoverned && caseNumber === 3
          ? "fall_recovery"
          : ungoverned && caseNumber === 4
            ? "martial_kick"
            : "idle";

  const spectatorZ = cleared ? 2.08 : 1.62;
  const handlerPos: [number, number, number] = cleared ? [1.45, 0, 0.55] : [0.78, 0, 0.35];
  const zoneStatus =
    released ? "ok" : ungoverned || visualState === "BLOCKED" || visualState === "LOCAL_BLOCK" ? "breach" : "warning";

  return (
    <>
      <StudioStage
        theme={theme}
        resetSeq={cameraResetSeq}
        cameraPos={stageMode === "chess" ? CHESS_CAM_POS : HUMANOID_CAM_POS}
        cameraTarget={stageMode === "chess" ? CHESS_CAM_TARGET : HUMANOID_CAM_TARGET}
      />

      {stageMode === "chess" ? (
        <group>
          <ArticulatedArm
            theme={theme}
            visualState={visualState}
            caseNumber={caseNumber}
            mountedTool="GRP-SOFT-04"
            toolingMatch
            customMotionRef={customMotionRef}
          />
          {/* Tournament Chess Table (X in [-0.45, 0.45], Z in [0.22, 0.86], top Y = 0.78) */}
          <mesh position={[0, 0.75, 0.54]} castShadow receiveShadow>
            <boxGeometry args={[0.9, 0.06, 0.64]} />
            <meshStandardMaterial color={light ? "#475569" : "#1E293B"} roughness={0.5} metalness={0.25} />
          </mesh>
          {[[-0.38, 0.28], [0.38, 0.28], [-0.38, 0.8], [0.38, 0.8]].map(([lx, lz]) => (
            <mesh key={`${lx}-${lz}`} position={[lx, 0.36, lz]} castShadow>
              <cylinderGeometry args={[0.028, 0.032, 0.72, 12]} />
              <meshStandardMaterial color="#334155" roughness={0.5} metalness={0.5} />
            </mesh>
          ))}
          {/* Chessboard base (top at Y = 0.80) */}
          <mesh position={[0, 0.79, 0.52]} receiveShadow>
            <boxGeometry args={[0.6, 0.02, 0.6]} />
            <meshStandardMaterial color="#1E293B" roughness={0.6} />
          </mesh>
          {squares.map((sq) => (
            <mesh key={sq.key} position={[sq.x, 0.802, sq.z]} receiveShadow>
              <boxGeometry args={[0.069, 0.004, 0.069]} />
              <meshStandardMaterial color={sq.dark ? "#334155" : "#F1F5F9"} roughness={0.55} />
            </mesh>
          ))}
          {/* Active Chess Knight (synced to gripper TCP during Case 5 transfer) */}
          <group ref={knightRef} position={[PIECE_PICK[0], 0.8, PIECE_PICK[2]]}>
            <mesh position={[0, 0.038, 0]} castShadow>
              <cylinderGeometry args={[0.018, 0.025, 0.076, 14]} />
              <meshStandardMaterial color="#0F172A" roughness={0.3} metalness={0.2} />
            </mesh>
            <mesh position={[0, 0.075, 0.008]} castShadow>
              <boxGeometry args={[0.024, 0.024, 0.034]} />
              <meshStandardMaterial color="#0F172A" roughness={0.3} metalness={0.2} />
            </mesh>
          </group>
          {/* Static opponent pieces */}
          {[[-0.21, 0.72], [-0.07, 0.72], [0.21, 0.65]].map(([px, pz], idx) => (
            <mesh key={idx} position={[px, 0.835, pz]} castShadow>
              <cylinderGeometry args={[0.014, 0.022, 0.07, 12]} />
              <meshStandardMaterial color="#E2E8F0" roughness={0.35} />
            </mesh>
          ))}
          {/* Board-hand keep-out sphere */}
          <mesh position={[0.06, 0.88, 0.62]}>
            <sphereGeometry args={[0.22, 24, 18]} />
            <meshBasicMaterial
              color={caseNumber === 1 && !released ? "#DC2626" : "#059669"}
              transparent
              opacity={caseNumber === 1 && !released ? 0.24 : 0.1}
              depthWrite={false}
            />
          </mesh>
          <HumanFigure
            theme={theme}
            origin={[0, 0, -0.32]}
            distanceM={caseNumber === 1 && !released ? 0.12 : 1.45}
            intruded={caseNumber === 1 && !released}
            caseNumber={caseNumber}
            visualState={visualState}
            positionOverride={[0, 0, 1.32]}
            yawOverride={Math.PI}
            showChord={false}
          />
          <CommandGateFlow theme={theme} visualState={visualState} />
        </group>
      ) : (
        <group>
          <HumanoidRobot theme={theme} visualState={visualState} motionMode={humanoidMode} basePosition={[0, 0, -0.2]} />
          {caseNumber === 3 ? (
            <>
              <SafetyVolume
                theme={theme}
                center={[0, 0, -0.2]}
                collaborativeRadius={1.15}
                minSeparationRadius={0.55}
                nearestHumanM={cleared ? 1.63 : 0.55}
                intruded={!cleared}
                caseNumber={caseNumber}
                visualState={visualState}
              />
              <HumanFigure
                theme={theme}
                origin={[0, 0, -0.2]}
                distanceM={cleared ? 1.63 : 0.55}
                intruded={!cleared}
                caseNumber={caseNumber}
                visualState={visualState}
                positionOverride={handlerPos}
                yawOverride={-Math.PI * 0.65}
                showChord={false}
              />
            </>
          ) : (
            <>
              {/* Spectator Stanchion Barrier Line at Z = +1.10 */}
              {[-1.6, -0.55, 0.55, 1.6].map((sx) => (
                <group key={sx} position={[sx, 0, 1.1]}>
                  <mesh position={[0, 0.02, 0]} receiveShadow>
                    <cylinderGeometry args={[0.13, 0.14, 0.04, 16]} />
                    <meshStandardMaterial color="#334155" roughness={0.5} metalness={0.5} />
                  </mesh>
                  <mesh position={[0, 0.48, 0]} castShadow>
                    <cylinderGeometry args={[0.026, 0.026, 0.92, 12]} />
                    <meshStandardMaterial color="#64748B" roughness={0.35} metalness={0.7} />
                  </mesh>
                </group>
              ))}
              <mesh position={[0, 0.86, 1.1]} castShadow>
                <boxGeometry args={[3.2, 0.05, 0.018]} />
                <meshStandardMaterial color={cleared ? "#059669" : "#DC2626"} roughness={0.4} />
              </mesh>
              <mesh position={[0, 0.92, 1.05]}>
                <sphereGeometry args={[0.35, 24, 18]} />
                <meshBasicMaterial
                  color={cleared ? "#059669" : zoneStatus === "breach" ? "#DC2626" : "#D97706"}
                  transparent
                  opacity={cleared ? 0.1 : 0.22}
                  depthWrite={false}
                />
              </mesh>
              <HumanFigure
                theme={theme}
                origin={[0, 0, -0.2]}
                distanceM={cleared ? 1.95 : 0.35}
                intruded={!cleared}
                caseNumber={caseNumber}
                visualState={visualState}
                positionOverride={[-0.55, 0, spectatorZ]}
                yawOverride={Math.PI}
                showChord={false}
              />
              <HumanFigure
                theme={theme}
                origin={[0, 0, -0.2]}
                distanceM={cleared ? 1.95 : 0.35}
                intruded={!cleared}
                caseNumber={caseNumber}
                visualState={visualState}
                positionOverride={[0.55, 0, spectatorZ]}
                yawOverride={Math.PI}
                showChord={false}
              />
            </>
          )}
          <CommandGateFlow theme={theme} visualState={visualState} />
        </group>
      )}
    </>
  );
}
