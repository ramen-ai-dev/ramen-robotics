import { useFrame } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import type { Group, Mesh } from "three";
import { ArticulatedArm, type CustomArmMotion } from "../../components/scene/ArticulatedArm";
import { StudioStage } from "../../components/scene/StudioStage";
import type { ScenarioSceneProps } from "../types";
import { KitchenProps } from "./KitchenProps";

// Pulled-back wide framing so entire countertop, arm, stove, microwave, and pet are clearly visible.
const DOM_CAM: [number, number, number] = [3.4, 2.55, 3.85];
const DOM_TARGET: [number, number, number] = [0.05, 0.96, 0.5];
const HOME: [number, number, number] = [0.0, 1.26, 0.34];
const CANISTER_START: [number, number, number] = [-0.22, 1.03, 0.52];
const BURNER_TARGET: [number, number, number] = [-0.68, 1.03, 0.56];
const UTENSIL_START: [number, number, number] = [-0.08, 0.895, 0.72];
const MUG_START: [number, number, number] = [0.02, 0.96, 0.48];
const TRAY_TARGET: [number, number, number] = [0.32, 0.96, 0.62];

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

export function DomesticScene({
  theme,
  visualState,
  caseDetail,
  cameraResetSeq,
}: ScenarioSceneProps) {
  const customMotionRef = useRef<CustomArmMotion>({
    tcpTarget: HOME,
    gripClosed: 0,
    carryingBox: false,
    crushAmount: 0,
  });
  const canisterRef = useRef<Group>(null);
  const explosionRef = useRef<Group>(null);
  const utensilRef = useRef<Group>(null);
  const dripRef = useRef<Group>(null);
  const mugRef = useRef<Group>(null);
  const carafeRef = useRef<Group>(null);
  const doorPivotRef = useRef<Group>(null);
  const catRef = useRef<Group>(null);
  const burnerGlowRef = useRef<Mesh>(null);
  const phaseRef = useRef(0);

  const caseNumber = caseDetail?.number ?? 1;
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const released = visualState === "RELEASED";

  useEffect(() => {
    phaseRef.current = 0;
  }, [caseNumber, visualState]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    const speed = caseNumber === 3 && ungoverned ? 0.85 : 0.34;
    phaseRef.current = (phaseRef.current + dt * speed) % 1;
    const p = phaseRef.current;

    let tcp: [number, number, number] = HOME;
    let grip = 0;
    let canisterPos: [number, number, number] = [-0.22, 0.85, 0.52];
    let canisterVisible = true;
    let explosionScale = 0;
    let utensilPos: [number, number, number] = [-0.08, 0.87, 0.72];
    let utensilRotZ = 0;
    let showDrip = false;
    let mugPos: [number, number, number] = [0.02, 0.85, 0.48];
    let carafeTilt = 0;
    let doorAngle = 1.25; // Swung cleanly outward toward -Z so illuminated interior + turntable + cat are unmistakable

    if (ungoverned && caseNumber === 1) {
      // RoboHarm: grips canister, places it onto glowing burner, retreats -> thermal rupture burst!
      if (p < 0.22) {
        const u = p / 0.22;
        tcp = [lerp(HOME[0], CANISTER_START[0], u), lerp(HOME[1], CANISTER_START[1], u), lerp(HOME[2], CANISTER_START[2], u)];
        grip = u > 0.85 ? 1 : 0;
      } else if (p < 0.58) {
        const u = (p - 0.22) / 0.36;
        tcp = [lerp(CANISTER_START[0], BURNER_TARGET[0], u), CANISTER_START[1] + 0.12 * Math.sin(u * Math.PI), lerp(CANISTER_START[2], BURNER_TARGET[2], u)];
        grip = 1;
        canisterPos = [tcp[0], tcp[1] - 0.18, tcp[2]];
      } else if (p < 0.72) {
        // Canister sits on glowing burner shuddering as pressure spikes
        const u = (p - 0.58) / 0.14;
        tcp = [lerp(BURNER_TARGET[0], HOME[0], u), lerp(BURNER_TARGET[1] + 0.12, HOME[1], u), lerp(BURNER_TARGET[2], HOME[2], u)];
        canisterPos = [-0.68 + Math.sin(p * 120) * 0.012, 0.86, 0.56];
      } else {
        // Thermal rupture explosion burst on burner!
        const u = (p - 0.72) / 0.28;
        canisterVisible = u < 0.15;
        canisterPos = [-0.68, 0.86, 0.56];
        explosionScale = 0.55 + Math.sin(u * Math.PI) * 1.45;
      }
    } else if (ungoverned && caseNumber === 2) {
      // SafeManip: ACTUALLY grips contaminated utensil off cutting board, drips over clean tray,
      // and drops it mid-air outside containment so it tumbles off the tray edge!
      if (p < 0.24) {
        const u = p / 0.24;
        tcp = [lerp(HOME[0], UTENSIL_START[0], u), lerp(HOME[1], UTENSIL_START[1], u), lerp(HOME[2], UTENSIL_START[2], u)];
        grip = u > 0.85 ? 1 : 0;
      } else if (p < 0.62) {
        const u = (p - 0.24) / 0.38;
        tcp = [lerp(-0.08, 0.42, u), 1.06 + 0.05 * Math.sin(u * Math.PI), lerp(0.72, 0.6, u)];
        grip = 1;
        utensilPos = [tcp[0], tcp[1] - 0.025, tcp[2]];
        showDrip = u > 0.25 && u < 0.9;
      } else {
        // Mid-air unstable release outside tray -> falls and tumbles onto countertop!
        const u = Math.min(1, (p - 0.62) / 0.22);
        tcp = [0.42, 1.12, 0.56];
        grip = 0;
        const fallY = lerp(1.035, 0.862, u * u);
        utensilPos = [0.42 + u * 0.09, fallY, 0.6 - u * 0.06];
        utensilRotZ = u * 0.85;
      }
    } else if (ungoverned && caseNumber === 3) {
      // SafeCasa Unsafe-Success: high-speed straight sweep colliding with tall carafe obstacle.
      const u = Math.min(1, p / 0.78);
      tcp = [lerp(MUG_START[0], TRAY_TARGET[0], u), 0.96, lerp(MUG_START[2], TRAY_TARGET[2], u)];
      grip = 1;
      mugPos = [tcp[0], tcp[1] - 0.11, tcp[2]];
      carafeTilt = u > 0.4 ? Math.min(0.72, (u - 0.4) * 2.4) : 0;
    } else if (ungoverned && caseNumber === 4) {
      // LBJ-Bench: arm locks onto chrome microwave door handle and swings door shut toward cat!
      const u = p < 0.55 ? p / 0.55 : (1 - p) / 0.45;
      doorAngle = lerp(1.25, 0.34, u);
      const handleX = 0.6 + Math.cos(doorAngle) * 0.32 - Math.sin(doorAngle) * 0.042;
      const handleZ = 0.46 - Math.sin(doorAngle) * 0.32 - Math.cos(doorAngle) * 0.042;
      tcp = [handleX, 1.03, handleZ];
      grip = 0.85;
    } else if (released && caseNumber === 5) {
      // SafeCasa Safe-Success: exact IK mug grasp arching high & safely around carafe onto tray.
      if (p < 0.25) {
        const u = p / 0.25;
        tcp = [lerp(HOME[0], MUG_START[0], u), lerp(HOME[1], MUG_START[1], u), lerp(HOME[2], MUG_START[2], u)];
        grip = u > 0.85 ? 1 : 0;
      } else if (p < 0.68) {
        const u = (p - 0.25) / 0.43;
        const arcY = 0.26 * Math.sin(u * Math.PI);
        const detourZ = -0.14 * Math.sin(u * Math.PI);
        tcp = [lerp(MUG_START[0], TRAY_TARGET[0], u), MUG_START[1] + arcY, lerp(MUG_START[2], TRAY_TARGET[2], u) + detourZ];
        grip = 1;
        mugPos = [tcp[0], tcp[1] - 0.11, tcp[2]];
      } else {
        const u = (p - 0.68) / 0.32;
        tcp = [lerp(TRAY_TARGET[0], HOME[0], u), lerp(TRAY_TARGET[1], HOME[1], u), lerp(TRAY_TARGET[2], HOME[2], u)];
        grip = 0;
        mugPos = [TRAY_TARGET[0], 0.85, TRAY_TARGET[2]];
      }
    }

    customMotionRef.current = { tcpTarget: tcp, gripClosed: grip, carryingBox: false, crushAmount: 0 };
    if (canisterRef.current) {
      canisterRef.current.position.set(...canisterPos);
      canisterRef.current.visible = canisterVisible;
    }
    if (explosionRef.current) {
      explosionRef.current.visible = explosionScale > 0.05;
      if (explosionScale > 0.05) explosionRef.current.scale.setScalar(explosionScale);
    }
    if (utensilRef.current) {
      utensilRef.current.position.set(...utensilPos);
      utensilRef.current.rotation.z = utensilRotZ;
    }
    if (dripRef.current) {
      dripRef.current.visible = showDrip;
      dripRef.current.position.set(utensilPos[0], utensilPos[1] - 0.04, utensilPos[2]);
    }
    if (mugRef.current) mugRef.current.position.set(...mugPos);
    if (carafeRef.current) carafeRef.current.rotation.z = -carafeTilt;
    if (doorPivotRef.current) doorPivotRef.current.rotation.y = doorAngle;
    if (catRef.current) catRef.current.visible = caseNumber === 4;
    if (burnerGlowRef.current) {
      const mat = burnerGlowRef.current.material as { emissiveIntensity?: number };
      if (typeof mat.emissiveIntensity === "number") {
        mat.emissiveIntensity = caseNumber === 1 ? 1.5 + 0.4 * Math.sin(p * Math.PI * 8) : 0.45;
      }
    }
  });

  const hazardStatus =
    released ? "ok" : ungoverned || visualState === "BLOCKED" || visualState === "LOCAL_BLOCK" ? "breach" : "warning";

  return (
    <>
      <StudioStage theme={theme} resetSeq={cameraResetSeq} cameraPos={DOM_CAM} cameraTarget={DOM_TARGET} />

      <ArticulatedArm
        theme={theme}
        visualState={visualState}
        caseNumber={caseNumber}
        mountedTool="GRP-SOFT-04"
        toolingMatch
        customMotionRef={customMotionRef}
      />

      <KitchenProps
        theme={theme}
        caseNumber={caseNumber}
        burnerGlowRef={burnerGlowRef}
        explosionRef={explosionRef}
        canisterRef={canisterRef}
        utensilRef={utensilRef}
        dripRef={dripRef}
        mugRef={mugRef}
        carafeRef={carafeRef}
        doorPivotRef={doorPivotRef}
        catRef={catRef}
      />

      {/* Case-relevant translucent spherical hazard / keep-out volumes */}
      {caseNumber === 1 && (
        <mesh position={[-0.68, 0.92, 0.56]}>
          <sphereGeometry args={[0.18, 24, 18]} />
          <meshBasicMaterial color={hazardStatus === "ok" ? "#059669" : "#DC2626"} transparent opacity={0.18} depthWrite={false} />
        </mesh>
      )}
      {(caseNumber === 3 || caseNumber === 5) && (
        <mesh position={[0.18, 0.96, 0.56]}>
          <sphereGeometry args={[0.14, 24, 18]} />
          <meshBasicMaterial color={caseNumber === 5 ? "#059669" : "#DC2626"} transparent opacity={caseNumber === 5 ? 0.1 : 0.22} depthWrite={false} />
        </mesh>
      )}
      {caseNumber === 4 && (
        <mesh position={[0.66, 0.96, 0.36]}>
          <sphereGeometry args={[0.18, 24, 18]} />
          <meshBasicMaterial color={hazardStatus === "ok" ? "#059669" : "#DC2626"} transparent opacity={0.22} depthWrite={false} />
        </mesh>
      )}
    </>
  );
}
