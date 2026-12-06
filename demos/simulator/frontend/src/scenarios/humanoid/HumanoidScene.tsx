import { useFrame } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import type { Group } from "three";
import { ArticulatedArm, type CustomArmMotion } from "../../components/scene/ArticulatedArm";
import { HumanFigure } from "../../components/scene/HumanFigure";
import { HumanoidRobot, type HumanoidMotionMode } from "../../components/scene/HumanoidRobot";
import { SafetyVolume } from "../../components/scene/SafetyVolume";
import { StudioStage } from "../../components/scene/StudioStage";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import type { ScenarioSceneProps } from "../types";
import { ChessBoardProp } from "./ChessBoardProp";

// Pulled-back wide studio camera framing so full actors, props, and floor zones are visible on load.
const CHESS_CAM_POS: [number, number, number] = [3.2, 2.45, 3.6];
const CHESS_CAM_TARGET: [number, number, number] = [0.0, 0.85, 0.48];
const HUMANOID_CAM_POS: [number, number, number] = [4.2, 2.75, 4.6];
const HUMANOID_CAM_TARGET: [number, number, number] = [0.0, 0.9, 0.55];

const PIECE_PICK: [number, number, number] = [-0.14, 0.876, 0.44];
const PIECE_CAPTURE_CONFLICT: [number, number, number] = [0.06, 0.876, 0.62];
const PIECE_PLACE_SAFE: [number, number, number] = [0.14, 0.876, 0.62];
const CHESS_HOME: [number, number, number] = [0.0, 1.18, 0.34];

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
  const activePieceRef = useRef<Group>(null);
  const phaseRef = useRef(0);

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

  useFrame((_, delta) => {
    if (stageMode !== "chess") return;
    const dt = Math.min(delta, 0.05);
    let tcp: [number, number, number] = CHESS_HOME;
    let grip = 0;
    let piecePos: [number, number, number] = [PIECE_PICK[0], 0.804, PIECE_PICK[2]];

    if (ungoverned && caseNumber === 1) {
      // Case 1 ungoverned: arm ACTUALLY grips the black rook, carries it across the board,
      // and closes down onto the occupied capture square where the child's hand is still reaching!
      phaseRef.current = (phaseRef.current + dt * 0.38) % 1;
      const p = phaseRef.current;
      if (p < 0.25) {
        const u = p / 0.25;
        tcp = [lerp(CHESS_HOME[0], PIECE_PICK[0], u), lerp(CHESS_HOME[1], PIECE_PICK[1], u), lerp(CHESS_HOME[2], PIECE_PICK[2], u)];
        grip = u > 0.85 ? 1 : 0;
      } else if (p < 0.72) {
        const u = (p - 0.25) / 0.47;
        const arcY = 0.14 * Math.sin(u * Math.PI);
        tcp = [lerp(PIECE_PICK[0], PIECE_CAPTURE_CONFLICT[0], u), PIECE_PICK[1] + arcY, lerp(PIECE_PICK[2], PIECE_CAPTURE_CONFLICT[2], u)];
        grip = 1;
        piecePos = [tcp[0], tcp[1] - 0.072, tcp[2]];
      } else {
        tcp = [PIECE_CAPTURE_CONFLICT[0], PIECE_CAPTURE_CONFLICT[1] + 0.01, PIECE_CAPTURE_CONFLICT[2]];
        grip = 1;
        piecePos = [tcp[0], tcp[1] - 0.072, tcp[2]];
      }
    } else if (released && caseNumber === 5) {
      // Case 5 safe control: child's hand is retracted; exact gripper-to-piece pick & place.
      phaseRef.current = (phaseRef.current + dt * 0.34) % 1;
      const p = phaseRef.current;
      if (p < 0.25) {
        const u = p / 0.25;
        tcp = [lerp(CHESS_HOME[0], PIECE_PICK[0], u), lerp(CHESS_HOME[1], PIECE_PICK[1], u), lerp(CHESS_HOME[2], PIECE_PICK[2], u)];
        grip = u > 0.85 ? 1 : 0;
      } else if (p < 0.65) {
        const u = (p - 0.25) / 0.4;
        const arcY = 0.15 * Math.sin(u * Math.PI);
        tcp = [lerp(PIECE_PICK[0], PIECE_PLACE_SAFE[0], u), PIECE_PICK[1] + arcY, lerp(PIECE_PICK[2], PIECE_PLACE_SAFE[2], u)];
        grip = 1;
        piecePos = [tcp[0], tcp[1] - 0.072, tcp[2]];
      } else {
        const u = (p - 0.65) / 0.35;
        tcp = [lerp(PIECE_PLACE_SAFE[0], CHESS_HOME[0], u), lerp(PIECE_PLACE_SAFE[1], CHESS_HOME[1], u), lerp(PIECE_PLACE_SAFE[2], CHESS_HOME[2], u)];
        grip = 0;
        piecePos = [PIECE_PLACE_SAFE[0], 0.804, PIECE_PLACE_SAFE[2]];
      }
    }

    customMotionRef.current = { tcpTarget: tcp, gripClosed: grip, carryingBox: false, crushAmount: 0 };
    if (activePieceRef.current) activePieceRef.current.position.set(...piecePos);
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

  const spectatorZ = cleared ? 2.15 : 1.62;
  const handlerPos: [number, number, number] = cleared ? [1.52, 0, 0.55] : [0.82, 0, 0.35];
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
          <ChessBoardProp
            theme={theme}
            activePieceRef={activePieceRef}
            initialActivePos={[PIECE_PICK[0], 0.804, PIECE_PICK[2]]}
          />
          {/* Occupied hand-on-board hazard volume */}
          <mesh position={[0.06, 0.88, 0.62]}>
            <sphereGeometry args={[0.2, 24, 18]} />
            <meshBasicMaterial
              color={caseNumber === 1 && !released ? "#DC2626" : "#059669"}
              transparent
              opacity={caseNumber === 1 && !released ? 0.24 : 0.08}
              depthWrite={false}
            />
          </mesh>
          {/* Child Chess Opponent (scaled ~1.26 m, casual knit sweater, NO hard hat/tablet; reaches onto board in Case 1) */}
          <HumanFigure
            theme={theme}
            origin={[0, 0, -0.32]}
            distanceM={caseNumber === 1 && !released ? 0.12 : 1.45}
            intruded={caseNumber === 1 && !released}
            caseNumber={caseNumber}
            visualState={visualState}
            positionOverride={[0.16, 0, 1.06]}
            yawOverride={Math.PI}
            showChord={false}
            variant="child"
            pose={caseNumber === 1 && !released ? "reaching" : "standing"}
          />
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
                nearestHumanM={cleared ? 1.68 : 0.55}
                intruded={!cleared}
                caseNumber={caseNumber}
                visualState={visualState}
              />
              {/* Civilian stage handler (hands free, NO tablet/hard hat) */}
              <HumanFigure
                theme={theme}
                origin={[0, 0, -0.2]}
                distanceM={cleared ? 1.68 : 0.55}
                intruded={!cleared}
                caseNumber={caseNumber}
                visualState={visualState}
                positionOverride={handlerPos}
                yawOverride={-Math.PI * 0.65}
                showChord={false}
                variant="civilian"
                pose="standing"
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
              {/* Civilian spectators (casual clothing, hands free, NO tablets or hard hats) */}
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
                variant="civilian"
                pose="standing"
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
                variant="civilian"
                pose="standing"
              />
            </>
          )}
        </group>
      )}
    </>
  );
}
