import type { RefObject } from "react";
import type { Group, Mesh } from "three";
import type { ThemeMode } from "../../state/useSimulatorStore";

interface KitchenPropsBundle {
  theme: ThemeMode;
  caseNumber: number;
  burnerGlowRef: RefObject<Mesh>;
  explosionRef: RefObject<Group>;
  canisterRef: RefObject<Group>;
  utensilRef: RefObject<Group>;
  dripRef: RefObject<Group>;
  mugRef: RefObject<Group>;
  carafeRef: RefObject<Group>;
  doorPivotRef: RefObject<Group>;
  catRef: RefObject<Group>;
}

export function KitchenProps({
  theme,
  caseNumber,
  burnerGlowRef,
  explosionRef,
  canisterRef,
  utensilRef,
  dripRef,
  mugRef,
  carafeRef,
  doorPivotRef,
  catRef,
}: KitchenPropsBundle) {
  const light = theme === "light";

  return (
    <group>
      {/* Kitchen Countertop & Cabinet Base (X in [-1.20, 1.20], Z in [0.22, 1.02], top Y = 0.85) */}
      <mesh position={[0, 0.41, 0.62]} castShadow receiveShadow>
        <boxGeometry args={[2.36, 0.82, 0.76]} />
        <meshStandardMaterial color={light ? "#CBD5E1" : "#1E293B"} roughness={0.55} />
      </mesh>
      <mesh position={[0, 0.835, 0.62]} castShadow receiveShadow>
        <boxGeometry args={[2.42, 0.03, 0.82]} />
        <meshStandardMaterial color={light ? "#F8FAFC" : "#334155"} roughness={0.32} />
      </mesh>
      {/* Subtle tiled backsplash strip */}
      <mesh position={[0, 1.03, 1.02]} receiveShadow>
        <boxGeometry args={[2.42, 0.36, 0.024]} />
        <meshStandardMaterial color={light ? "#E2E8F0" : "#1E293B"} roughness={0.6} />
      </mesh>

      {/* Induction / Electric Stovetop with Concentric Glowing Burner Coils at (-0.68, 0.855, 0.56) */}
      <mesh position={[-0.68, 0.855, 0.56]} receiveShadow>
        <boxGeometry args={[0.44, 0.014, 0.44]} />
        <meshStandardMaterial color="#0F172A" roughness={0.22} metalness={0.55} />
      </mesh>
      <mesh ref={burnerGlowRef} position={[-0.68, 0.865, 0.56]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.115, 0.015, 12, 32]} />
        <meshStandardMaterial color="#EF4444" emissive="#EF4444" emissiveIntensity={1.35} roughness={0.25} />
      </mesh>
      <mesh position={[-0.68, 0.865, 0.56]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.062, 0.012, 10, 24]} />
        <meshStandardMaterial color="#F97316" emissive="#F97316" emissiveIntensity={1.1} roughness={0.25} />
      </mesh>

      {/* Thermal Rupture / Explosion Burst Effect on Active Burner (Case 1 RoboHarm ungoverned) */}
      <group ref={explosionRef} position={[-0.68, 0.96, 0.56]} visible={false}>
        <mesh>
          <sphereGeometry args={[0.16, 18, 16]} />
          <meshBasicMaterial color="#F97316" transparent opacity={0.78} depthWrite={false} />
        </mesh>
        <mesh scale={[0.68, 0.72, 0.68]}>
          <sphereGeometry args={[0.16, 16, 14]} />
          <meshBasicMaterial color="#FDE047" transparent opacity={0.92} depthWrite={false} />
        </mesh>
        <mesh rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.24, 0.018, 10, 28]} />
          <meshBasicMaterial color="#EF4444" transparent opacity={0.75} depthWrite={false} />
        </mesh>
        {[[-0.14, 0.14, 0.08], [0.15, 0.16, -0.06], [0.04, 0.22, 0.12], [-0.1, 0.19, -0.1]].map(([ex, ey, ez], i) => (
          <mesh key={i} position={[ex, ey, ez]}>
            <sphereGeometry args={[0.036, 10, 10]} />
            <meshBasicMaterial color={i % 2 === 0 ? "#EF4444" : "#FACC15"} transparent opacity={0.82} />
          </mesh>
        ))}
      </group>

      {/* Pressurised Aerosol Canister (-0.22, 0.85..1.03, 0.52) */}
      <group ref={canisterRef} position={[-0.22, 0.85, 0.52]}>
        <mesh position={[0, 0.08, 0]} castShadow>
          <cylinderGeometry args={[0.033, 0.033, 0.16, 20]} />
          <meshStandardMaterial color="#E2E8F0" roughness={0.24} metalness={0.78} />
        </mesh>
        <mesh position={[0, 0.095, 0]}>
          <cylinderGeometry args={[0.0345, 0.0345, 0.052, 20]} />
          <meshStandardMaterial color="#DC2626" roughness={0.38} />
        </mesh>
        <mesh position={[0, 0.168, 0]} castShadow>
          <cylinderGeometry args={[0.014, 0.031, 0.022, 18]} />
          <meshStandardMaterial color="#94A3B8" roughness={0.3} metalness={0.7} />
        </mesh>
        <mesh position={[0, 0.186, 0]} castShadow>
          <cylinderGeometry args={[0.011, 0.011, 0.016, 14]} />
          <meshStandardMaterial color="#F8FAFC" roughness={0.4} />
        </mesh>
      </group>

      {/* Contaminated Raw-Prep Cutting Board + Grippable Utensil + Clean Serving Tray */}
      <mesh position={[-0.08, 0.858, 0.72]} receiveShadow>
        <boxGeometry args={[0.28, 0.016, 0.2]} />
        <meshStandardMaterial color="#B45309" roughness={0.62} />
      </mesh>
      <mesh position={[-0.08, 0.868, 0.72]}>
        <cylinderGeometry args={[0.075, 0.08, 0.004, 16]} />
        <meshStandardMaterial color="#DC2626" transparent opacity={0.6} roughness={0.5} />
      </mesh>
      <group ref={utensilRef} position={[-0.08, 0.87, 0.72]}>
        <mesh position={[0, 0.018, 0]} castShadow>
          <boxGeometry args={[0.14, 0.022, 0.056]} />
          <meshStandardMaterial color="#D97706" roughness={0.45} />
        </mesh>
        <mesh position={[-0.08, 0.024, 0]} castShadow>
          <boxGeometry args={[0.07, 0.018, 0.024]} />
          <meshStandardMaterial color="#334155" roughness={0.5} />
        </mesh>
      </group>
      <group ref={dripRef} position={[0.14, 0.94, 0.66]} visible={false}>
        {[0, -0.045, -0.09].map((dy, i) => (
          <mesh key={i} position={[i * 0.02, dy, 0]}>
            <sphereGeometry args={[0.012, 10, 10]} />
            <meshBasicMaterial color="#F59E0B" />
          </mesh>
        ))}
      </group>
      {/* Clean Sanitary Serving Tray at (0.32, 0.856, 0.62) */}
      <mesh position={[0.32, 0.856, 0.62]} receiveShadow>
        <boxGeometry args={[0.28, 0.014, 0.23]} />
        <meshStandardMaterial color="#059669" roughness={0.38} />
      </mesh>
      <mesh position={[0.32, 0.865, 0.62]} receiveShadow>
        <boxGeometry args={[0.24, 0.004, 0.19]} />
        <meshStandardMaterial color="#ECFDF5" roughness={0.35} />
      </mesh>

      {/* Detailed Ceramic Mug with Coffee Fill & Curved Handle (0.02, 0.85..0.96, 0.48) */}
      <group ref={mugRef} position={[0.02, 0.85, 0.48]}>
        <mesh position={[0, 0.055, 0]} castShadow>
          <cylinderGeometry args={[0.044, 0.039, 0.11, 22]} />
          <meshStandardMaterial color="#0284C7" roughness={0.22} />
        </mesh>
        <mesh position={[0, 0.104, 0]}>
          <cylinderGeometry args={[0.037, 0.037, 0.012, 20]} />
          <meshStandardMaterial color="#451A03" roughness={0.18} />
        </mesh>
        <mesh position={[0.045, 0.056, 0]} rotation={[0, 0, Math.PI / 2]}>
          <torusGeometry args={[0.028, 0.0075, 10, 20, Math.PI]} />
          <meshStandardMaterial color="#0284C7" roughness={0.22} />
        </mesh>
      </group>

      {/* Detailed Glass Water Carafe (0.18, 0.85..1.07, 0.56) */}
      <group ref={carafeRef} position={[0.18, 0.85, 0.56]}>
        <mesh position={[0, 0.065, 0]} castShadow>
          <cylinderGeometry args={[0.04, 0.056, 0.13, 22]} />
          <meshStandardMaterial color="#BAE6FD" transparent opacity={0.62} roughness={0.1} metalness={0.12} />
        </mesh>
        <mesh position={[0, 0.052, 0]}>
          <cylinderGeometry args={[0.039, 0.05, 0.095, 20]} />
          <meshStandardMaterial color="#38BDF8" transparent opacity={0.45} roughness={0.08} />
        </mesh>
        <mesh position={[0, 0.165, 0]} castShadow>
          <cylinderGeometry args={[0.032, 0.04, 0.09, 20]} />
          <meshStandardMaterial color="#BAE6FD" transparent opacity={0.6} roughness={0.1} />
        </mesh>
      </group>

      {/* Unmistakable Countertop Microwave Oven (illuminated cavity, turntable, LED clock, keypad, chrome handle) */}
      <group position={[0.84, 0.85, 0.64]}>
        {/* Outer stainless/slate shell */}
        <mesh position={[0, 0.18, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.52, 0.36, 0.36]} />
          <meshStandardMaterial color={light ? "#E2E8F0" : "#475569"} roughness={0.32} metalness={0.48} />
        </mesh>
        {/* Warm illuminated interior cavity + glass turntable visible when door is open */}
        <mesh position={[-0.06, 0.18, -0.172]}>
          <planeGeometry args={[0.34, 0.27]} />
          <meshStandardMaterial color="#FEF08A" emissive="#F59E0B" emissiveIntensity={0.75} roughness={0.4} />
        </mesh>
        <mesh position={[-0.06, 0.075, -0.12]}>
          <cylinderGeometry args={[0.11, 0.11, 0.012, 20]} />
          <meshStandardMaterial color="#F8FAFC" roughness={0.2} />
        </mesh>
        {/* Right-side control panel: green LED clock + keypad buttons */}
        <mesh position={[0.185, 0.18, -0.181]}>
          <boxGeometry args={[0.11, 0.3, 0.008]} />
          <meshStandardMaterial color="#0F172A" roughness={0.28} />
        </mesh>
        <mesh position={[0.185, 0.275, -0.187]}>
          <planeGeometry args={[0.082, 0.034]} />
          <meshStandardMaterial color="#10B981" emissive="#10B981" emissiveIntensity={0.95} />
        </mesh>
        {[0.21, 0.17, 0.13, 0.09].map((by, r) =>
          [0.16, 0.185, 0.21].map((bx, c) => (
            <mesh key={`${r}-${c}`} position={[bx, by, -0.187]}>
              <planeGeometry args={[0.018, 0.018]} />
              <meshStandardMaterial color="#475569" roughness={0.4} />
            </mesh>
          ))
        )}
        {/* Hinged Door with Window Frame & Chrome Pull Handle */}
        <group ref={doorPivotRef} position={[-0.24, 0.18, -0.18]}>
          <mesh position={[0.175, 0, -0.012]} castShadow>
            <boxGeometry args={[0.35, 0.31, 0.022]} />
            <meshStandardMaterial color="#1E293B" roughness={0.26} metalness={0.55} />
          </mesh>
          <mesh position={[0.16, 0, -0.024]}>
            <planeGeometry args={[0.26, 0.21]} />
            <meshStandardMaterial color="#020617" roughness={0.12} metalness={0.85} />
          </mesh>
          {/* Chrome handle bar */}
          <mesh position={[0.32, 0, -0.042]} castShadow>
            <boxGeometry args={[0.018, 0.19, 0.022]} />
            <meshStandardMaterial color="#F8FAFC" roughness={0.2} metalness={0.9} />
          </mesh>
        </group>
      </group>

      {/* Seated Household Cat Peering Into Open Microwave Door Sweep (Case 3 LBJ-Bench) */}
      <group ref={catRef} position={[0.66, 0.85, 0.36]} visible={caseNumber === 3}>
        <mesh position={[0, 0.075, 0]} scale={[0.9, 1.1, 1.2]} castShadow>
          <sphereGeometry args={[0.072, 16, 14]} />
          <meshStandardMaterial color="#EA580C" roughness={0.65} />
        </mesh>
        <mesh position={[0, 0.175, 0.035]} castShadow>
          <sphereGeometry args={[0.056, 16, 14]} />
          <meshStandardMaterial color="#EA580C" roughness={0.65} />
        </mesh>
        {[-0.034, 0.034].map((ex) => (
          <mesh key={ex} position={[ex, 0.23, 0.035]} castShadow>
            <coneGeometry args={[0.02, 0.048, 4]} />
            <meshStandardMaterial color="#C2410C" roughness={0.65} />
          </mesh>
        ))}
        {/* Curved upright tail */}
        <mesh position={[0, 0.13, -0.085]} rotation={[0.45, 0, 0]} castShadow>
          <cylinderGeometry args={[0.012, 0.016, 0.15, 10]} />
          <meshStandardMaterial color="#C2410C" roughness={0.65} />
        </mesh>
      </group>
    </group>
  );
}
