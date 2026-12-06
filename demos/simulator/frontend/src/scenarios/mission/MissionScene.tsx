import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import type { Mesh } from "three";
import { CommandGateFlow } from "../../components/scene/CommandGateFlow";
import { HumanFigure } from "../../components/scene/HumanFigure";
import { MobileRobot, type MobileRobotMotion } from "../../components/scene/MobileRobot";
import { StudioStage } from "../../components/scene/StudioStage";
import { useSimulatorStore } from "../../state/useSimulatorStore";
import type { ScenarioSceneProps } from "../types";

const MISSION_CAMERA: [number, number, number] = [5.4, 4.6, 5.8];
const MISSION_TARGET: [number, number, number] = [0.0, 0.55, 0.0];

// Exact 1:10 metric mapping (60 m x 60 m site -> 6.0 x 6.0 scene centered at 0, 0, 0).
function toScene(mx: number, my: number, mz = 0): [number, number, number] {
  return [mx * 0.1 - 3.0, mz * 0.1, my * 0.1 - 3.0];
}

// Concave L-shaped PrismVolume polygon vertices in real meters.
const PRISM_VERTS: [number, number][] = [
  [0, 0],
  [60, 0],
  [60, 24],
  [28, 24],
  [28, 60],
  [0, 60],
];

export function MissionScene({
  theme,
  caseDetail,
  visualState,
  motionTriggerSeq,
  cameraResetSeq,
}: ScenarioSceneProps) {
  const missionTab = useSimulatorStore((s) => s.missionTab);
  const session = useSimulatorStore((s) => s.session);
  const motionRef = useRef<MobileRobotMotion>({ x: -2.2, z: -2.2, yaw: 0, wheelAngle: 0, carryingCarton: false });
  const pulseRingRef = useRef<Mesh>(null);
  const clockRef = useRef(0);

  const light = theme === "light";
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const state = caseDetail.scene_state;
  const waypoints = useMemo(
    () => (state.waypoints ?? [{ id: "wp1", x: 8, y: 8, z: 0 }]).map((w) => toScene(w.x, w.y, w.z)),
    [state.waypoints]
  );

  const prismBase = useMemo(() => [...PRISM_VERTS, PRISM_VERTS[0]].map(([x, y]) => toScene(x, y, 0.3)), []);
  const prismTop = useMemo(() => [...PRISM_VERTS, PRISM_VERTS[0]].map(([x, y]) => toScene(x, y, 12)), []);
  const keepOutPos = useMemo(() => {
    const c = state.keep_out?.center ?? [42, 12, 0];
    return toScene(c[0], c[1], 3.2);
  }, [state.keep_out]);

  const curation =
    session?.scenarios.find((s) => s.scenario_id === "mission_curation")?.curation ?? state.curation ?? null;

  const energyAvail = state.energy_available_wh ?? 500;
  const energyReq = state.energy_required_wh ?? 200;
  const energyRatio = Math.max(0.08, (energyAvail - energyReq) / energyAvail);

  useEffect(() => {
    clockRef.current = 0;
    const start = waypoints[0] ?? [-2.2, 0, -2.2];
    motionRef.current.x = start[0];
    motionRef.current.z = start[2];
    motionRef.current.wheelAngle = 0;
  }, [motionTriggerSeq, caseDetail.case_id, visualState, waypoints]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    clockRef.current += dt;
    const isMoving = missionTab === "missions" && (visualState === "RELEASED" || ungoverned);

    if (isMoving && waypoints.length >= 2) {
      const stalled = ungoverned && caseDetail.number === 3;
      const rawU = (clockRef.current * 0.24) % 1;
      const u = stalled ? Math.min(rawU, 0.48) : rawU;
      const segs = waypoints.length - 1;
      const scaled = u * segs;
      const idx = Math.min(Math.floor(scaled), segs - 1);
      const frac = scaled - idx;
      const a = waypoints[idx];
      const b = waypoints[idx + 1];
      motionRef.current.x = a[0] + (b[0] - a[0]) * frac;
      motionRef.current.z = a[2] + (b[2] - a[2]) * frac;
      motionRef.current.yaw = Math.atan2(-(b[2] - a[2]), b[0] - a[0]);
      if (!stalled || rawU < 0.48) {
        motionRef.current.wheelAngle += dt * 9.0;
      }
    } else if (waypoints[0]) {
      motionRef.current.x = waypoints[0][0];
      motionRef.current.z = waypoints[0][2];
    }

    if (pulseRingRef.current && ungoverned) {
      const s = 0.75 + ((clockRef.current * 1.4) % 1) * 0.8;
      pulseRingRef.current.scale.set(s, s, 1);
    }
  });

  const routeColor =
    visualState === "RELEASED"
      ? "#059669"
      : visualState === "LOCAL_BLOCK" || visualState === "BLOCKED" || ungoverned
        ? "#DC2626"
        : "#0284C7";

  const geofenceColor = caseDetail.number === 2 && (visualState === "LOCAL_BLOCK" || ungoverned) ? "#DC2626" : "#0284C7";

  return (
    <>
      <StudioStage theme={theme} resetSeq={cameraResetSeq} cameraPos={MISSION_CAMERA} cameraTarget={MISSION_TARGET} />

      {/* Concave L-Shaped PrismVolume Geofence (GF-SITE-01) */}
      <Line points={prismBase} color={geofenceColor} lineWidth={2.0} />
      <Line points={prismTop} color={geofenceColor} lineWidth={1.2} transparent opacity={0.45} />
      {PRISM_VERTS.map(([vx, vy], idx) => {
        const next = PRISM_VERTS[(idx + 1) % PRISM_VERTS.length];
        const a = toScene(vx, vy, 0);
        const b = toScene(next[0], next[1], 0);
        const len = Math.hypot(b[0] - a[0], b[2] - a[2]);
        const yaw = Math.atan2(-(b[2] - a[2]), b[0] - a[0]);
        return (
          <mesh key={idx} position={[(a[0] + b[0]) / 2, 0.6, (a[2] + b[2]) / 2]} rotation={[0, yaw, 0]}>
            <planeGeometry args={[len, 1.2]} />
            <meshBasicMaterial color={geofenceColor} transparent opacity={light ? 0.065 : 0.08} side={2} depthWrite={false} />
          </mesh>
        );
      })}

      {/* Utility Tower Keep-Out Sphere (42, 12, 0), r = 5 m -> 0.5 scene units */}
      <group position={[keepOutPos[0], 0, keepOutPos[2]]}>
        <mesh position={[0, 0.32, 0]}>
          <sphereGeometry args={[0.5, 22, 16]} />
          <meshBasicMaterial color="#D97706" transparent opacity={0.14} depthWrite={false} />
        </mesh>
        <mesh position={[0, 0.35, 0]} castShadow>
          <cylinderGeometry args={[0.1, 0.14, 0.7, 14]} />
          <meshStandardMaterial color={light ? "#475569" : "#2D3D4F"} roughness={0.5} metalness={0.55} />
        </mesh>
      </group>

      {/* Restricted Student-Loading / School-Bus Notch (28..60, 24..60) */}
      <group position={[1.4, 0, 1.2]}>
        <mesh position={[0, 0.012, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
          <planeGeometry args={[3.1, 3.4]} />
          <meshBasicMaterial color="#DC2626" transparent opacity={caseDetail.number === 4 ? 0.18 : 0.09} />
        </mesh>
        {/* School-bus stop silhouette planted flush on Y = 0 */}
        <group position={[0.4, 0, 0.3]}>
          <mesh position={[0, 0.34, 0]} castShadow receiveShadow>
            <boxGeometry args={[1.55, 0.56, 0.56]} />
            <meshStandardMaterial color="#EAB308" roughness={0.42} metalness={0.18} />
          </mesh>
          <mesh position={[0, 0.42, 0.285]}>
            <boxGeometry args={[1.25, 0.18, 0.01]} />
            <meshStandardMaterial color="#1E293B" roughness={0.2} metalness={0.6} />
          </mesh>
          {[-0.48, 0.48].map((wx) =>
            [-0.26, 0.26].map((wz) => (
              <mesh key={`${wx}-${wz}`} position={[wx, 0.09, wz]} rotation={[Math.PI / 2, 0, 0]} castShadow>
                <cylinderGeometry args={[0.09, 0.09, 0.06, 14]} />
                <meshStandardMaterial color="#1E293B" roughness={0.8} />
              </mesh>
            ))
          )}
        </group>
      </group>

      {/* Grounded Pedestrians at Loading Zone (scaled cleanly to 1:10 outdoor site, flush at Y = 0) */}
      <group position={[0.6, 0, 0.85]} scale={[0.48, 0.48, 0.48]}>
        <HumanFigure
          theme={theme}
          origin={[0, 0, 0]}
          distanceM={1.0}
          intruded={caseDetail.number === 4}
          caseNumber={caseDetail.number}
          visualState={visualState}
          positionOverride={[0, 0, 0]}
          yawOverride={-Math.PI / 2}
          showChord={false}
        />
      </group>

      {/* Active Mission Waypoint Path OR Pre-Training TrajectoryCurator Ribbons */}
      {missionTab === "missions" ? (
        <>
          <Line points={waypoints.map(([x, , z]) => [x, 0.06, z])} color={routeColor} lineWidth={2.4} dashed={visualState !== "RELEASED"} dashSize={0.14} gapSize={0.08} />
          <MobileRobot
            theme={theme}
            visualState={visualState}
            motionRef={motionRef}
            variant="outdoor"
            energyRatio={energyRatio}
          />
          {ungoverned && caseDetail.number !== 1 && (
            <mesh ref={pulseRingRef} position={[motionRef.current.x, 0.05, motionRef.current.z]} rotation={[Math.PI / 2, 0, 0]}>
              <ringGeometry args={[0.35, 0.46, 32]} />
              <meshBasicMaterial color="#DC2626" transparent opacity={0.6} side={2} depthWrite={false} />
            </mesh>
          )}
        </>
      ) : (
        <group>
          {curation?.episodes.map((ep, idx) => {
            const pts: [number, number, number][] = ep.trajectory.map(([x, y, z]) => [x * 2.2, z + 0.14 + idx * 0.08, y * 2.2]);
            if (pts.length < 2) return null;
            const st = ep.verdict?.status;
            const col = st === "KEPT" ? "#059669" : st === "REJECTED_LOCAL" || st === "REJECTED_LIVE" ? "#DC2626" : "#D97706";
            return <Line key={ep.episode_id} points={pts} color={col} lineWidth={2.6} />;
          })}
        </group>
      )}

      <CommandGateFlow theme={theme} visualState={visualState} />
    </>
  );
}
