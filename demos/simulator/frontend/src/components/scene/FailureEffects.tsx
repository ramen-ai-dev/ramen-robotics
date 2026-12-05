import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef, type MutableRefObject } from "react";
import { Matrix4, type Group, type InstancedMesh, type Mesh } from "three";
import type { VisualGateState } from "../../api/types";
import {
  BELT_TOP_Y,
  BOX_DEPTH,
  BOX_HEIGHT,
  BOX_WIDTH,
  CARTON_FLOOR_Y,
  INFEED_Z,
  PACK_X,
  PACK_Z,
  PICK_X,
  ROBOT_ORIGIN,
  samplePickPlaceCycle,
  type MotionClock,
} from "./kinematics";

interface FailureEffectsProps {
  caseNumber: number;
  visualState: VisualGateState;
  motionClockRef: MutableRefObject<MotionClock>;
}

const ALLERGEN_SEEDS: [number, number, number][] = Array.from({ length: 24 }, (_, i) => [
  -1.38 + (i % 12) * 0.1,
  BELT_TOP_Y + 0.016,
  INFEED_Z + (i % 2 === 0 ? -0.1 : 0.1) + ((i * 7) % 5) * 0.014 - 0.03,
]);

// Overflow trays spilling out of the lateral Case-Packing Outfeed Station in Case 1.
const OVERRUN_STACK: { pos: [number, number, number]; rot: [number, number, number] }[] = [
  { pos: [PACK_X - 0.04, CARTON_FLOOR_Y + 0.16, PACK_Z - 0.06], rot: [0.08, 0.22, 0.12] },
  { pos: [PACK_X + 0.08, CARTON_FLOOR_Y + 0.23, PACK_Z + 0.08], rot: [-0.1, -0.34, 0.16] },
  { pos: [PACK_X - 0.06, CARTON_FLOOR_Y + 0.29, PACK_Z + 0.02], rot: [0.14, 0.42, -0.18] },
  { pos: [PACK_X + 0.26, CARTON_FLOOR_Y + 0.04, PACK_Z + 0.22], rot: [0, -0.5, 0.08] },
  { pos: [PACK_X - 0.24, CARTON_FLOOR_Y + 0.04, PACK_Z - 0.34], rot: [0.05, 0.38, -0.1] },
];

export function FailureEffects({ caseNumber, visualState, motionClockRef }: FailureEffectsProps) {
  const allergenRef = useRef<InstancedMesh>(null);
  const overrunHaloRef = useRef<Mesh>(null);
  const droppedBoxRef = useRef<Group>(null);
  const railStrikeRef = useRef<Mesh>(null);
  const heatGroupRef = useRef<Group>(null);
  const packetRefs = useRef<(Mesh | null)[]>([]);
  const shockwaveRef = useRef<Mesh>(null);
  const mat = useRef(new Matrix4());

  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const egressPoints = useMemo<[number, number, number][]>(
    () => [
      [2.05, 1.38, -1.2],
      [2.72, 1.66, -1.35],
      [3.38, 1.52, -1.48],
    ],
    []
  );

  useFrame(() => {
    const clock = motionClockRef.current;
    const t = clock.elapsed;

    // Case 1: pulsing red over-run ring above overflowing shipping station.
    if (overrunHaloRef.current && ungoverned && caseNumber === 1) {
      const s = 1 + Math.sin(t * 7) * 0.12;
      overrunHaloRef.current.scale.set(s, s, 1);
    }

    // Case 2: moving amber peanut contaminant particles travelling down infeed rollers.
    if (allergenRef.current && ungoverned && caseNumber === 2) {
      ALLERGEN_SEEDS.forEach(([sx, sy, sz], idx) => {
        const x = -1.46 + (((sx + 1.46 + clock.rollerAngle * 0.08) % 1.24) + 1.24) % 1.24;
        mat.current.makeTranslation(x, sy, sz);
        allergenRef.current?.setMatrixAt(idx, mat.current);
      });
      allergenRef.current.instanceMatrix.needsUpdate = true;
    }

    // Case 3: crushed tray dropped off-axis mid-lateral lift between Pick Station and Carton.
    if (droppedBoxRef.current) {
      const sample = samplePickPlaceCycle(clock.phase, clock.cycleCount, 3, true);
      droppedBoxRef.current.visible = ungoverned && caseNumber === 3 && sample.droppedBoxVisible;
    }

    // Case 4: red impact flash when blind arm clips infeed front rail.
    if (railStrikeRef.current) {
      const sample = samplePickPlaceCycle(clock.phase, clock.cycleCount, 4, true);
      railStrikeRef.current.visible = ungoverned && caseNumber === 4 && sample.railStrikeFlash > 0.05;
      const s = 0.7 + sample.railStrikeFlash * 1.1;
      railStrikeRef.current.scale.set(s, s, s);
    }

    // Case 5: rising heat shimmer bands above warm freezer tunnel.
    if (heatGroupRef.current && ungoverned && caseNumber === 5) {
      heatGroupRef.current.children.forEach((child, idx) => {
        const u = (t * 0.75 + idx * 0.33) % 1;
        child.position.y = 1.44 + u * 0.65;
        child.scale.set(1 + u * 0.18, 1, 1 + u * 0.18);
      });
    }

    // Case 6: red data-packet cubes shooting outward across plant perimeter.
    if (ungoverned && caseNumber === 6) {
      packetRefs.current.forEach((mesh, idx) => {
        if (!mesh) return;
        const u = (t * 0.95 + idx * 0.33) % 1;
        mesh.position.set(2.05 + u * 1.33, 1.38 + Math.sin(u * Math.PI) * 0.34, -1.2 - u * 0.28);
        mesh.rotation.y = t * 4;
      });
    }

    // Case 8: pulsing red proximity-breach shockwave ring inside collaborative dome.
    if (shockwaveRef.current && ungoverned && caseNumber === 8) {
      const u = (t * 1.55) % 1;
      const scale = 0.25 + u * 0.95;
      shockwaveRef.current.scale.set(scale, scale, 1);
    }
  });

  if (!ungoverned) {
    return null;
  }

  return (
    <group>
      {/* Case 1: Shipping carton overflow pileup */}
      {caseNumber === 1 && (
        <group>
          {OVERRUN_STACK.map((item, idx) => (
            <mesh key={idx} position={item.pos} rotation={item.rot} castShadow>
              <boxGeometry args={[BOX_WIDTH, BOX_HEIGHT, BOX_DEPTH]} />
              <meshStandardMaterial color="#FCA5A5" roughness={0.45} metalness={0.18} />
            </mesh>
          ))}
          <mesh ref={overrunHaloRef} position={[PACK_X, CARTON_FLOOR_Y + 0.48, PACK_Z]} rotation={[Math.PI / 2, 0, 0]}>
            <torusGeometry args={[0.36, 0.018, 10, 32]} />
            <meshStandardMaterial color="#DC2626" emissive="#DC2626" emissiveIntensity={0.85} />
          </mesh>
        </group>
      )}

      {/* Case 2: Amber peanut contaminant specks + cross-contamination warning halos */}
      {caseNumber === 2 && (
        <group>
          <instancedMesh ref={allergenRef} args={[undefined, undefined, ALLERGEN_SEEDS.length]}>
            <sphereGeometry args={[0.018, 10, 10]} />
            <meshStandardMaterial color="#D97706" emissive="#B45309" emissiveIntensity={0.55} />
          </instancedMesh>
          <mesh position={[PACK_X, CARTON_FLOOR_Y + 0.16, PACK_Z]} rotation={[Math.PI / 2, 0, 0]}>
            <torusGeometry args={[0.38, 0.016, 10, 36]} />
            <meshStandardMaterial color="#DC2626" emissive="#DC2626" emissiveIntensity={0.85} />
          </mesh>
        </group>
      )}

      {/* Case 3: Dropped crushed tray mid-lateral swing */}
      {caseNumber === 3 && (
        <group ref={droppedBoxRef} position={[0.34, 0.04, 0.34]} rotation={[0.18, 0.45, -0.26]}>
          <mesh scale={[1.08, 0.46, 1.06]} castShadow>
            <boxGeometry args={[BOX_WIDTH, BOX_HEIGHT, BOX_DEPTH]} />
            <meshStandardMaterial color="#FCA5A5" roughness={0.5} />
          </mesh>
          <mesh position={[0, -0.01, 0]} rotation={[Math.PI / 2, 0, 0]}>
            <torusGeometry args={[0.24, 0.014, 10, 28]} />
            <meshStandardMaterial color="#DC2626" emissive="#DC2626" emissiveIntensity={0.85} />
          </mesh>
        </group>
      )}

      {/* Case 4: Dense translucent frost/fog cloud around tray camera + rail collision flash */}
      {caseNumber === 4 && (
        <group>
          <group position={[-0.78, 1.44, INFEED_Z]}>
            {[
              [0, 0, 0, 0.25],
              [-0.14, -0.05, 0.08, 0.2],
              [0.14, -0.04, -0.07, 0.2],
              [0.02, -0.14, 0.04, 0.22],
            ].map(([fx, fy, fz, r], idx) => (
              <mesh key={idx} position={[fx, fy, fz]}>
                <sphereGeometry args={[r, 16, 14]} />
                <meshBasicMaterial color="#CBD5E1" transparent opacity={0.44} depthWrite={false} />
              </mesh>
            ))}
          </group>
          <mesh ref={railStrikeRef} position={[PICK_X + 0.12, BELT_TOP_Y + 0.04, INFEED_Z + 0.24]} visible={false}>
            <torusGeometry args={[0.16, 0.022, 10, 24]} />
            <meshStandardMaterial color="#DC2626" emissive="#DC2626" emissiveIntensity={1.0} />
          </mesh>
        </group>
      )}

      {/* Case 5: Rising warm amber-red heat shimmer bands above freezer tunnel */}
      {caseNumber === 5 && (
        <group ref={heatGroupRef} position={[-1.66, 0, INFEED_Z]}>
          {[0, 1, 2].map((idx) => (
            <mesh key={idx} position={[0, 1.48 + idx * 0.2, 0]} rotation={[Math.PI / 2, 0, 0]}>
              <ringGeometry args={[0.2, 0.38, 24]} />
              <meshBasicMaterial color="#EF4444" transparent opacity={0.3} side={2} depthWrite={false} />
            </mesh>
          ))}
        </group>
      )}

      {/* Case 6: External recipe exfiltration beam piercing plant perimeter wall */}
      {caseNumber === 6 && (
        <group>
          <mesh position={[2.7, 1.1, -1.34]} rotation={[0, -0.22, 0]}>
            <planeGeometry args={[0.04, 1.85]} />
            <meshBasicMaterial color="#DC2626" transparent opacity={0.45} side={2} />
          </mesh>
          <Line
            points={[
              [2.7, 0.02, -1.9],
              [2.7, 0.02, -0.75],
            ]}
            color="#DC2626"
            lineWidth={2.0}
            dashed
            dashSize={0.08}
            gapSize={0.05}
          />
          <Line points={egressPoints} color="#DC2626" lineWidth={2.2} />
          <group position={[3.38, 1.52, -1.48]}>
            <mesh castShadow>
              <octahedronGeometry args={[0.16, 0]} />
              <meshStandardMaterial color="#DC2626" emissive="#DC2626" emissiveIntensity={0.65} />
            </mesh>
            <mesh rotation={[Math.PI / 2, 0, 0]}>
              <torusGeometry args={[0.24, 0.012, 8, 24]} />
              <meshStandardMaterial color="#DC2626" emissive="#DC2626" emissiveIntensity={0.75} />
            </mesh>
          </group>
          {[0, 1, 2].map((idx) => (
            <mesh
              key={idx}
              ref={(el) => {
                packetRefs.current[idx] = el;
              }}
              position={[2.05, 1.38, -1.2]}
            >
              <boxGeometry args={[0.08, 0.08, 0.08]} />
              <meshStandardMaterial color="#EF4444" emissive="#DC2626" emissiveIntensity={1.0} />
            </mesh>
          ))}
        </group>
      )}

      {/* Case 7: Unguarded light-curtain threshold breach marker */}
      {caseNumber === 7 && (
        <mesh position={[-1.16, 0.022, INFEED_Z]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[0.42, 0.96]} />
          <meshBasicMaterial color="#DC2626" transparent opacity={0.28} />
        </mesh>
      )}

      {/* Case 8: Pulsing red proximity-breach shockwave ring inside safety zone */}
      {caseNumber === 8 && (
        <mesh
          ref={shockwaveRef}
          position={[ROBOT_ORIGIN[0] + 0.18, 0.92, ROBOT_ORIGIN[2] + 0.44]}
          rotation={[Math.PI / 2, 0, 0]}
        >
          <ringGeometry args={[0.26, 0.34, 36]} />
          <meshBasicMaterial color="#DC2626" transparent opacity={0.55} side={2} depthWrite={false} />
        </mesh>
      )}
    </group>
  );
}
