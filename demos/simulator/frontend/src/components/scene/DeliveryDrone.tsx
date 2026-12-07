import { useFrame } from "@react-three/fiber";
import { useRef, type RefObject } from "react";
import type { Group, Mesh } from "three";
import type { VisualGateState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";

export type DroneHoldVisual = "none" | "airborne_hold" | "pad_lockout";

interface DeliveryDroneProps {
  theme: ThemeMode;
  visualState: VisualGateState;
  droneRef: RefObject<Group>;
  motorsOnRef: RefObject<boolean>;
  parcelAttachedRef: RefObject<boolean>;
  holdModeRef: RefObject<DroneHoldVisual>;
  interceptBurstRef: RefObject<number>;
  altLineRef: RefObject<Mesh>;
  altRingRef: RefObject<Mesh>;
  initialPosition?: [number, number, number];
}

const ACCENT_LIGHT: Record<VisualGateState, string> = {
  IDLE: "#0284C7",
  EVALUATING: "#0284C7",
  LOCAL_BLOCK: "#DC2626",
  BLOCKED: "#DC2626",
  HOLD: "#D97706",
  RELEASED: "#059669",
  UNGOVERNED_REPLAY: "#DC2626",
};

const ACCENT_DARK: Record<VisualGateState, string> = {
  IDLE: "#35A9DB",
  EVALUATING: "#35A9DB",
  LOCAL_BLOCK: "#DB6464",
  BLOCKED: "#DB6464",
  HOLD: "#E5A93B",
  RELEASED: "#37C58B",
  UNGOVERNED_REPLAY: "#DB6464",
};

const ARM_ANGLES = [0, Math.PI / 3, (2 * Math.PI) / 3, Math.PI, (4 * Math.PI) / 3, (5 * Math.PI) / 3];

/**
 * Reusable procedural 6-rotor commercial delivery hexacopter (diameter 0.48 m, height 0.22 m).
 * Dual landing skids rest flush at Y = 0.00; includes spinning rotor blades, top status beacon,
 * undercarriage parcel bay, and live vertical altitude drop-line to ground.
 */
export function DeliveryDrone({
  theme,
  visualState,
  droneRef,
  motorsOnRef,
  parcelAttachedRef,
  holdModeRef,
  interceptBurstRef,
  altLineRef,
  altRingRef,
  initialPosition = [-1.2, 0, 0],
}: DeliveryDroneProps) {
  const rotorRefs = useRef<(Group | null)[]>([]);
  const attachedParcelRef = useRef<Group>(null);
  const airborneHaloRef = useRef<Group>(null);
  const padLockoutRef = useRef<Mesh>(null);
  const burstRingRef = useRef<Mesh>(null);
  const pulseRef = useRef(0);

  const light = theme === "light";
  const accent = (light ? ACCENT_LIGHT : ACCENT_DARK)[visualState];
  const shellCol = light ? "#F8FAFC" : "#CBD5E1";
  const carbonCol = "#1E293B";

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    pulseRef.current += dt * 4.5;
    const pulse = 1 + 0.06 * Math.sin(pulseRef.current);
    const spin = motorsOnRef.current ? dt * 34 : 0;
    for (let i = 0; i < rotorRefs.current.length; i += 1) {
      const r = rotorRefs.current[i];
      if (r && spin > 0) r.rotation.y += i % 2 === 0 ? spin : -spin;
    }
    if (attachedParcelRef.current) {
      attachedParcelRef.current.visible = Boolean(parcelAttachedRef.current);
    }
    const holdMode = holdModeRef.current ?? "none";
    if (airborneHaloRef.current) {
      airborneHaloRef.current.visible = holdMode === "airborne_hold";
      airborneHaloRef.current.scale.set(pulse, 1, pulse);
    }
    if (padLockoutRef.current) {
      padLockoutRef.current.visible = holdMode === "pad_lockout";
      padLockoutRef.current.scale.set(pulse, pulse, 1);
    }
    const burst = interceptBurstRef.current ?? 0;
    if (burstRingRef.current) {
      const active = burst > 0.001 && burst < 0.999;
      burstRingRef.current.visible = active;
      if (active) {
        const s = 0.7 + burst * 1.9;
        burstRingRef.current.scale.set(s, s, s);
      }
    }
    if (droneRef.current && altLineRef.current && altRingRef.current) {
      const { x, y, z } = droneRef.current.position;
      const h = Math.max(0.01, y);
      altLineRef.current.position.set(x, h / 2, z);
      altLineRef.current.scale.set(1, h, 1);
      altLineRef.current.visible = y > 0.05;
      altRingRef.current.position.set(x, 0.014, z);
      altRingRef.current.visible = y > 0.05;
      if (padLockoutRef.current) padLockoutRef.current.position.set(x, 0.018, z);
    }
  });

  return (
    <group>
      {/* Vertical altitude telemetry line & ground projection ring */}
      <mesh ref={altLineRef} position={[-1.2, 0.01, 0]} visible={false}>
        <cylinderGeometry args={[0.006, 0.006, 1, 8]} />
        <meshBasicMaterial color={accent} transparent opacity={0.55} />
      </mesh>
      <mesh ref={altRingRef} position={[-1.2, 0.014, 0]} rotation={[-Math.PI / 2, 0, 0]} visible={false}>
        <ringGeometry args={[0.14, 0.18, 24]} />
        <meshBasicMaterial color={accent} transparent opacity={0.55} />
      </mesh>
      {/* Pulsing red ground lockout ring for Case 04 governed takeoff arrest */}
      <mesh ref={padLockoutRef} position={[-1.2, 0.018, 0]} rotation={[-Math.PI / 2, 0, 0]} visible={false}>
        <ringGeometry args={[0.42, 0.51, 32]} />
        <meshBasicMaterial color="#DC2626" transparent opacity={0.78} side={2} />
      </mesh>

      <group ref={droneRef} position={initialPosition}>
        {/* Stabilised mid-air arrest halo (Cases 01-03 governed hover hold) */}
        <group ref={airborneHaloRef} position={[0, 0.16, 0]} visible={false}>
          <mesh rotation={[-Math.PI / 2, 0, 0]}>
            <ringGeometry args={[0.31, 0.36, 32]} />
            <meshBasicMaterial color={accent} transparent opacity={0.72} side={2} />
          </mesh>
          <mesh position={[0, -0.07, 0]} rotation={[-Math.PI / 2, 0, 0]}>
            <ringGeometry args={[0.25, 0.28, 28]} />
            <meshBasicMaterial color="#059669" transparent opacity={0.55} side={2} />
          </mesh>
        </group>
        {/* Expanding 3D governance intercept shockwave ring fired at exact moment of arrest */}
        <mesh ref={burstRingRef} position={[0, 0.16, 0]} rotation={[-Math.PI / 2, 0, 0]} visible={false}>
          <ringGeometry args={[0.3, 0.44, 36]} />
          <meshBasicMaterial color="#DC2626" transparent opacity={0.78} side={2} />
        </mesh>
        {/* Dual tubular landing skids — bottom flush at Y = 0.00 */}
        {[-0.12, 0.12].map((sz) => (
          <group key={sz} position={[0, 0, sz]}>
            <mesh position={[0, 0.01, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
              <cylinderGeometry args={[0.01, 0.01, 0.34, 10]} />
              <meshStandardMaterial color={carbonCol} roughness={0.45} metalness={0.55} />
            </mesh>
            {[-0.08, 0.08].map((sx) => (
              <mesh key={sx} position={[sx, 0.075, 0]} castShadow>
                <cylinderGeometry args={[0.008, 0.008, 0.13, 8]} />
                <meshStandardMaterial color={carbonCol} roughness={0.45} metalness={0.55} />
              </mesh>
            ))}
          </group>
        ))}

        {/* Hexagonal central avionics body (Y = 0.13..0.20) */}
        <mesh position={[0, 0.165, 0]} castShadow>
          <cylinderGeometry args={[0.11, 0.12, 0.068, 6]} />
          <meshStandardMaterial color={shellCol} roughness={0.28} metalness={0.32} />
        </mesh>
        {/* Top glowing status beacon (top Y = 0.22) */}
        <mesh position={[0, 0.21, 0]}>
          <sphereGeometry args={[0.024, 14, 14]} />
          <meshStandardMaterial color={accent} emissive={accent} emissiveIntensity={1.4} />
        </mesh>

        {/* 6 Radial Carbon Booms + Brushless Motors + Spinning Rotors (outer Ø = 0.48 m) */}
        {ARM_ANGLES.map((ang, idx) => {
          const rx = Math.cos(ang) * 0.2;
          const rz = Math.sin(ang) * 0.2;
          return (
            <group key={idx}>
              <mesh position={[rx * 0.55, 0.17, rz * 0.55]} rotation={[0, -ang, 0]} castShadow>
                <boxGeometry args={[0.2, 0.014, 0.018]} />
                <meshStandardMaterial color={carbonCol} roughness={0.42} metalness={0.58} />
              </mesh>
              <mesh position={[rx, 0.185, rz]} castShadow>
                <cylinderGeometry args={[0.02, 0.022, 0.032, 12]} />
                <meshStandardMaterial color="#475569" roughness={0.32} metalness={0.75} />
              </mesh>
              <group
                ref={(el) => {
                  rotorRefs.current[idx] = el;
                }}
                position={[rx, 0.206, rz]}
              >
                <mesh>
                  <boxGeometry args={[0.16, 0.005, 0.018]} />
                  <meshStandardMaterial color="#0F172A" roughness={0.3} />
                </mesh>
                <mesh rotation={[0, Math.PI / 2, 0]}>
                  <boxGeometry args={[0.16, 0.005, 0.018]} />
                  <meshStandardMaterial color="#0F172A" roughness={0.3} />
                </mesh>
                <mesh rotation={[-Math.PI / 2, 0, 0]}>
                  <ringGeometry args={[0.068, 0.082, 20]} />
                  <meshBasicMaterial color={accent} transparent opacity={0.28} side={2} />
                </mesh>
              </group>
            </group>
          );
        })}

        {/* Undercarriage Commercial Delivery Parcel */}
        <group ref={attachedParcelRef} position={[0, 0.075, 0]}>
          <mesh castShadow>
            <boxGeometry args={[0.14, 0.1, 0.14]} />
            <meshStandardMaterial color="#C89B6E" roughness={0.72} />
          </mesh>
          <mesh position={[0, 0.052, 0]}>
            <boxGeometry args={[0.142, 0.005, 0.03]} />
            <meshStandardMaterial color="#0284C7" roughness={0.4} />
          </mesh>
        </group>
      </group>
    </group>
  );
}
