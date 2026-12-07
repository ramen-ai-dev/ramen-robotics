import type { RefObject } from "react";
import type { Group, Mesh } from "three";
import type { ThemeMode } from "../../state/useSimulatorStore";

interface StreetPropsBundle {
  theme: ThemeMode;
  showBus: boolean;
  showCollisionVehicle: boolean;
  showPoleZone: boolean;
  poleBreached: boolean;
  busRef: RefObject<Group>;
  stopArmPivotRef: RefObject<Group>;
  flashLeftRef: RefObject<Mesh>;
  flashRightRef: RefObject<Mesh>;
  hazardFlashRefs: RefObject<(Mesh | null)[]>;
}

const BUS_WHEELS: [number, number, number][] = [
  [-0.72, 0.11, -0.3],
  [-0.72, 0.11, 0.3],
  [0.72, 0.11, -0.3],
  [0.72, 0.11, 0.3],
];

const SEDAN_WHEELS: [number, number, number][] = [
  [-0.34, 0.085, -0.23],
  [-0.34, 0.085, 0.23],
  [0.34, 0.085, -0.23],
  [0.34, 0.085, 0.23],
];

const HAZARD_CORNERS: [number, number, number][] = [
  [0.565, 0.18, -0.18],
  [0.565, 0.18, 0.18],
  [-0.565, 0.18, -0.18],
  [-0.565, 0.18, 0.18],
];

/**
 * 1:4 m urban street corridor (Y = 0), raised sidewalks (Y = 0.12), zebra crosswalk, stop-line,
 * roadside wooden utility pole on South sidewalk, Case 02 non-autonomous passenger sedan with
 * blinking hazard flashers, and Case 04 yellow school bus with hinged extending red stop-arm.
 */
export function StreetProps({
  theme,
  showBus,
  showCollisionVehicle,
  showPoleZone,
  poleBreached,
  busRef,
  stopArmPivotRef,
  flashLeftRef,
  flashRightRef,
  hazardFlashRefs,
}: StreetPropsBundle) {
  const light = theme === "light";
  const roadCol = light ? "#475569" : "#1E293B";
  const sidewalkCol = light ? "#CBD5E1" : "#334155";
  const curbCol = light ? "#94A3B8" : "#475569";

  return (
    <group>
      {/* 2-Lane Asphalt Roadway (X in [-3.6, 3.6], Z in [-1.2, 1.2], top flush at Y = 0) */}
      <mesh position={[0, -0.015, 0]} receiveShadow>
        <boxGeometry args={[7.6, 0.03, 2.4]} />
        <meshStandardMaterial color={roadCol} roughness={0.88} />
      </mesh>

      {/* Dashed yellow centerline (Z = 0) */}
      {[-3.0, -2.2, -1.4, -0.6, 1.6, 2.4, 3.2].map((dx) => (
        <mesh key={dx} position={[dx, 0.003, 0]}>
          <boxGeometry args={[0.42, 0.004, 0.045]} />
          <meshStandardMaterial color="#FACC15" roughness={0.5} />
        </mesh>
      ))}
      {[-1.14, 1.14].map((ez) => (
        <mesh key={ez} position={[0, 0.003, ez]}>
          <boxGeometry args={[7.4, 0.004, 0.035]} />
          <meshStandardMaterial color="#F8FAFC" roughness={0.5} />
        </mesh>
      ))}

      {/* Painted Stop-Line at X = -0.10 & Zebra Crosswalk (X in [0.35, 1.05]) */}
      <mesh position={[-0.1, 0.004, 0.58]}>
        <boxGeometry args={[0.11, 0.005, 1.02]} />
        <meshStandardMaterial color="#F8FAFC" roughness={0.45} />
      </mesh>
      {[-0.9, -0.54, -0.18, 0.18, 0.54, 0.9].map((cz) => (
        <mesh key={cz} position={[0.7, 0.004, cz]}>
          <boxGeometry args={[0.68, 0.005, 0.18]} />
          <meshStandardMaterial color="#F8FAFC" roughness={0.5} />
        </mesh>
      ))}

      {/* Raised South & North Sidewalks (Y = 0.00..0.12) */}
      {[1.72, -1.72].map((sz) => (
        <group key={sz}>
          <mesh position={[0, 0.06, sz]} receiveShadow>
            <boxGeometry args={[7.6, 0.12, 1.04]} />
            <meshStandardMaterial color={sidewalkCol} roughness={0.82} />
          </mesh>
          <mesh position={[0, 0.065, sz > 0 ? 1.21 : -1.21]} receiveShadow>
            <boxGeometry args={[7.6, 0.13, 0.05]} />
            <meshStandardMaterial color={curbCol} roughness={0.75} />
          </mesh>
        </group>
      ))}

      {/* Crosswalk Warning Sign on South Sidewalk */}
      <group position={[-0.15, 0.12, 1.56]}>
        <mesh position={[0, 0.48, 0]} castShadow>
          <cylinderGeometry args={[0.018, 0.018, 0.96, 10]} />
          <meshStandardMaterial color="#64748B" roughness={0.4} metalness={0.7} />
        </mesh>
        <mesh position={[0, 0.96, 0]} rotation={[0, 0, Math.PI / 4]} castShadow>
          <boxGeometry args={[0.2, 0.2, 0.018]} />
          <meshStandardMaterial color="#FACC15" roughness={0.4} />
        </mesh>
      </group>

      {/* Roadside Wooden Utility Pole on South Sidewalk at (1.45, 0.12..1.97, 1.42) */}
      <group position={[1.45, 0.12, 1.42]}>
        <mesh position={[0, 0.92, 0]} castShadow receiveShadow>
          <cylinderGeometry args={[0.054, 0.064, 1.84, 14]} />
          <meshStandardMaterial color="#785132" roughness={0.86} />
        </mesh>
        <mesh position={[0, 1.72, 0]} castShadow>
          <boxGeometry args={[0.06, 0.06, 0.62]} />
          <meshStandardMaterial color="#6B4423" roughness={0.85} />
        </mesh>
        {[-0.22, 0.22].map((iz) => (
          <mesh key={iz} position={[0, 1.78, iz]}>
            <cylinderGeometry args={[0.02, 0.024, 0.06, 10]} />
            <meshStandardMaterial color="#CBD5E1" roughness={0.35} />
          </mesh>
        ))}
      </group>

      {showPoleZone && (
        <mesh position={[1.45, 0.56, 1.42]}>
          <cylinderGeometry args={[0.28, 0.28, 1.1, 28, 1, true]} />
          <meshBasicMaterial
            color={poleBreached ? "#DC2626" : "#059669"}
            transparent
            opacity={poleBreached ? 0.26 : 0.12}
            depthWrite={false}
            side={2}
          />
        </mesh>
      )}

      {/* Case 02 Non-Autonomous Charcoal Passenger Sedan Stopped/Angled in Adjacent Lane Ahead */}
      <group position={[0.42, 0, -0.34]} rotation={[0, -0.26, 0]} visible={showCollisionVehicle}>
        <mesh position={[0, 0.16, 0]} castShadow receiveShadow>
          <boxGeometry args={[1.12, 0.145, 0.48]} />
          <meshStandardMaterial color="#334155" roughness={0.38} metalness={0.45} />
        </mesh>
        <mesh position={[-0.04, 0.295, 0]} castShadow>
          <boxGeometry args={[0.6, 0.135, 0.42]} />
          <meshStandardMaterial color="#0F172A" roughness={0.18} metalness={0.78} />
        </mesh>
        <mesh position={[-0.04, 0.365, 0]} castShadow>
          <boxGeometry args={[0.52, 0.02, 0.4]} />
          <meshStandardMaterial color="#334155" roughness={0.36} metalness={0.45} />
        </mesh>
        {/* 4-corner blinking amber hazard flashers (no roof LiDAR) */}
        {HAZARD_CORNERS.map(([hx, hy, hz], idx) => (
          <mesh
            key={idx}
            ref={(el) => {
              if (hazardFlashRefs.current) hazardFlashRefs.current[idx] = el;
            }}
            position={[hx, hy, hz]}
          >
            <boxGeometry args={[0.022, 0.038, 0.072]} />
            <meshStandardMaterial color="#F59E0B" emissive="#F59E0B" emissiveIntensity={1.6} />
          </mesh>
        ))}
        {SEDAN_WHEELS.map(([wx, wy, wz], idx) => (
          <mesh key={idx} position={[wx, wy, wz]} rotation={[Math.PI / 2, 0, 0]} castShadow>
            <cylinderGeometry args={[0.085, 0.085, 0.06, 16]} />
            <meshStandardMaterial color="#0F172A" roughness={0.85} />
          </mesh>
        ))}
      </group>

      {/* Case 04 Articulated Yellow School Bus in Westbound Lane (0.85, 0, -0.52) */}
      <group ref={busRef} position={[0.85, 0, -0.52]} visible={showBus}>
        <mesh position={[0.1, 0.44, 0]} castShadow receiveShadow>
          <boxGeometry args={[1.9, 0.58, 0.6]} />
          <meshStandardMaterial color="#F59E0B" roughness={0.36} metalness={0.18} />
        </mesh>
        <mesh position={[-1.0, 0.31, 0]} castShadow>
          <boxGeometry args={[0.38, 0.32, 0.54]} />
          <meshStandardMaterial color="#F59E0B" roughness={0.38} metalness={0.18} />
        </mesh>
        <mesh position={[0.1, 0.54, 0]}>
          <boxGeometry args={[1.82, 0.2, 0.614]} />
          <meshStandardMaterial color="#0F172A" roughness={0.18} metalness={0.75} />
        </mesh>
        <mesh position={[0.1, 0.34, 0]}>
          <boxGeometry args={[1.92, 0.04, 0.616]} />
          <meshStandardMaterial color="#1E293B" roughness={0.5} />
        </mesh>
        <mesh ref={flashLeftRef} position={[-0.82, 0.74, -0.18]}>
          <sphereGeometry args={[0.042, 12, 12]} />
          <meshStandardMaterial color="#EF4444" emissive="#DC2626" emissiveIntensity={1.6} />
        </mesh>
        <mesh ref={flashRightRef} position={[-0.82, 0.74, 0.18]}>
          <sphereGeometry args={[0.042, 12, 12]} />
          <meshStandardMaterial color="#EF4444" emissive="#DC2626" emissiveIntensity={0.4} />
        </mesh>
        <group ref={stopArmPivotRef} position={[-0.65, 0.42, 0.305]}>
          <mesh position={[0, 0, 0.14]} castShadow>
            <boxGeometry args={[0.02, 0.045, 0.28]} />
            <meshStandardMaterial color="#DC2626" roughness={0.35} />
          </mesh>
          <mesh position={[0, 0, 0.28]} rotation={[0, 0, Math.PI / 2]} castShadow>
            <cylinderGeometry args={[0.085, 0.085, 0.022, 8]} />
            <meshStandardMaterial color="#DC2626" emissive="#DC2626" emissiveIntensity={0.65} />
          </mesh>
        </group>
        {BUS_WHEELS.map(([wx, wy, wz], idx) => (
          <mesh key={idx} position={[wx, wy, wz]} rotation={[Math.PI / 2, 0, 0]} castShadow>
            <cylinderGeometry args={[0.11, 0.11, 0.08, 18]} />
            <meshStandardMaterial color="#0F172A" roughness={0.85} />
          </mesh>
        ))}
      </group>
    </group>
  );
}
