import { useFrame } from "@react-three/fiber";
import { useEffect, useRef, type MutableRefObject } from "react";
import { Matrix4, type Group, type InstancedMesh } from "three";
import type { VisualGateState } from "../../api/types";
import type { ThemeMode } from "../../state/useSimulatorStore";
import {
  BOX_DEPTH,
  BOX_HEIGHT,
  BOX_WIDTH,
  CARTON_FLOOR_Y,
  PACK_SLOT_OFFSETS,
  PACK_X,
  PACK_Z,
  samplePickPlaceCycle,
  type MotionClock,
} from "./kinematics";

interface PackOutfeedStationProps {
  theme: ThemeMode;
  caseNumber: number;
  visualState: VisualGateState;
  motionClockRef: MutableRefObject<MotionClock>;
}

const ROLLER_COUNT = 11;
const LANE_Z_START = -0.82;
const LANE_Z_LEN = 1.18;

function OpenShippingCarton({
  packedCount,
  warm,
  allergen,
  light,
}: {
  packedCount: number;
  warm: boolean;
  allergen: boolean;
  light: boolean;
}) {
  const cardboard = light ? "#C79E70" : "#8F6D48";
  const innerCardboard = light ? "#9D784F" : "#6D5133";
  const trayBody = warm ? "#FCA5A5" : light ? "#F8FAFC" : "#9BB0C4";
  const trayBand = warm ? "#DC2626" : "#0E7490";

  return (
    <group>
      {/* Corrugated carton base & 4 walls */}
      <mesh position={[0, 0.01, 0]} castShadow receiveShadow>
        <boxGeometry args={[0.38, 0.02, 0.52]} />
        <meshStandardMaterial color={innerCardboard} roughness={0.88} />
      </mesh>
      {[-0.185, 0.185].map((x) => (
        <mesh key={x} position={[x, 0.08, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.016, 0.14, 0.52]} />
          <meshStandardMaterial color={cardboard} roughness={0.85} />
        </mesh>
      ))}
      {[-0.255, 0.255].map((z) => (
        <mesh key={z} position={[0, 0.08, z]} castShadow receiveShadow>
          <boxGeometry args={[0.38, 0.14, 0.016]} />
          <meshStandardMaterial color={cardboard} roughness={0.85} />
        </mesh>
      ))}
      {/* Open folded top flaps */}
      <mesh position={[-0.24, 0.165, 0]} rotation={[0, 0, 0.58]} castShadow>
        <boxGeometry args={[0.12, 0.012, 0.5]} />
        <meshStandardMaterial color={cardboard} roughness={0.85} />
      </mesh>
      <mesh position={[0.24, 0.165, 0]} rotation={[0, 0, -0.58]} castShadow>
        <boxGeometry args={[0.12, 0.012, 0.5]} />
        <meshStandardMaterial color={cardboard} roughness={0.85} />
      </mesh>

      {/* Packed meal trays visibly populating the carton */}
      {PACK_SLOT_OFFSETS.map(([, oz], idx) =>
        idx < packedCount ? (
          <group key={idx} position={[0, 0.02 + BOX_HEIGHT / 2, oz]}>
            <mesh castShadow receiveShadow>
              <boxGeometry args={[BOX_WIDTH, BOX_HEIGHT, BOX_DEPTH]} />
              <meshStandardMaterial color={trayBody} roughness={0.42} metalness={0.18} />
            </mesh>
            <mesh position={[0, BOX_HEIGHT / 2 + 0.002, 0]}>
              <boxGeometry args={[BOX_WIDTH * 0.8, 0.005, BOX_DEPTH * 0.44]} />
              <meshStandardMaterial color={trayBand} roughness={0.45} metalness={0.2} />
            </mesh>
            {allergen && (
              <mesh position={[0.04, BOX_HEIGHT / 2 + 0.01, 0]}>
                <sphereGeometry args={[0.016, 8, 8]} />
                <meshStandardMaterial color="#D97706" emissive="#B45309" emissiveIntensity={0.6} />
              </mesh>
            )}
          </group>
        ) : null
      )}
    </group>
  );
}

export function PackOutfeedStation({
  theme,
  caseNumber,
  visualState,
  motionClockRef,
}: PackOutfeedStationProps) {
  const cartonRef = useRef<Group>(null);
  const slot1Ref = useRef<Group>(null);
  const slot2Ref = useRef<Group>(null);
  const rollersRef = useRef<InstancedMesh>(null);
  const stripesYellowRef = useRef<InstancedMesh>(null);
  const stripesDarkRef = useRef<InstancedMesh>(null);
  const rollerMat = useRef(new Matrix4());

  const light = theme === "light";
  const ungoverned = visualState === "UNGOVERNED_REPLAY";
  const isExecuting = visualState === "RELEASED" || ungoverned;
  const frameCol = light ? "#475569" : "#222E3C";
  const metalCol = light ? "#94A3B8" : "#6D7E91";
  const warmTray = ungoverned && caseNumber === 5;
  const allergen = ungoverned && caseNumber === 2;

  // Build yellow/black safety-perimeter floor striping around collaborative workcell boundary.
  useEffect(() => {
    const segments: [number, number, number][] = [];
    for (let i = 0; i < 16; i += 1) {
      segments.push([-1.75 + i * 0.24, 0.006, 1.32]);
      segments.push([-1.75 + i * 0.24, 0.006, -1.72]);
    }
    for (let i = 0; i < 12; i += 1) {
      segments.push([-1.82, 0.006, -1.58 + i * 0.24]);
      segments.push([1.92, 0.006, -1.58 + i * 0.24]);
    }
    const m = new Matrix4();
    let yIdx = 0;
    let dIdx = 0;
    segments.forEach(([x, y, z], idx) => {
      m.makeTranslation(x, y, z);
      if (idx % 2 === 0 && stripesYellowRef.current) {
        stripesYellowRef.current.setMatrixAt(yIdx++, m);
      } else if (stripesDarkRef.current) {
        stripesDarkRef.current.setMatrixAt(dIdx++, m);
      }
    });
    if (stripesYellowRef.current) stripesYellowRef.current.instanceMatrix.needsUpdate = true;
    if (stripesDarkRef.current) stripesDarkRef.current.instanceMatrix.needsUpdate = true;
  }, []);

  useFrame(() => {
    const clock = motionClockRef.current;
    if (rollersRef.current) {
      for (let i = 0; i < ROLLER_COUNT; i += 1) {
        const z = LANE_Z_START + (i / (ROLLER_COUNT - 1)) * LANE_Z_LEN;
        rollerMat.current.makeRotationZ(Math.PI / 2);
        rollerMat.current.setPosition(PACK_X, CARTON_FLOOR_Y - 0.022, z);
        rollersRef.current.setMatrixAt(i, rollerMat.current);
      }
      rollersRef.current.instanceMatrix.needsUpdate = true;
    }

    const sample = isExecuting
      ? samplePickPlaceCycle(clock.phase, clock.cycleCount, caseNumber, ungoverned)
      : { packedCount: 1, cartonAdvance: 0 };

    if (cartonRef.current) {
      cartonRef.current.position.set(PACK_X, CARTON_FLOOR_Y - 0.005, PACK_Z - sample.cartonAdvance);
    }
    if (slot1Ref.current) slot1Ref.current.visible = sample.packedCount >= 1;
    if (slot2Ref.current) slot2Ref.current.visible = sample.packedCount >= 2;
  });

  // 3-tier industrial Andon stack light reflects real governance outcome.
  const redOn = visualState === "BLOCKED" || visualState === "UNGOVERNED_REPLAY";
  const amberOn = visualState === "LOCAL_BLOCK" || visualState === "HOLD";
  const greenOn = visualState === "RELEASED";

  return (
    <group>
      {/* Perpendicular Lateral Case-Packing Outfeed Lane */}
      <group position={[PACK_X, 0, -0.22]}>
        <mesh position={[0, 0.69, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.56, 0.09, LANE_Z_LEN + 0.14]} />
          <meshStandardMaterial color={frameCol} roughness={0.46} metalness={0.5} />
        </mesh>
        {[-0.26, 0.26].map((x) => (
          <mesh key={x} position={[x, 0.755, 0]} castShadow>
            <boxGeometry args={[0.028, 0.05, LANE_Z_LEN + 0.1]} />
            <meshStandardMaterial color={metalCol} roughness={0.32} metalness={0.78} />
          </mesh>
        ))}
        {[-0.21, 0.21].map((x) =>
          [-0.52, 0.52].map((z) => (
            <mesh key={`${x}-${z}`} position={[x, 0.34, z]} castShadow>
              <boxGeometry args={[0.055, 0.68, 0.055]} />
              <meshStandardMaterial color={frameCol} roughness={0.52} metalness={0.48} />
            </mesh>
          ))
        )}
      </group>

      {/* Outfeed lane rollers */}
      <instancedMesh ref={rollersRef} args={[undefined, undefined, ROLLER_COUNT]} castShadow>
        <cylinderGeometry args={[0.022, 0.022, 0.48, 12]} />
        <meshStandardMaterial color={metalCol} roughness={0.35} metalness={0.76} />
      </instancedMesh>

      {/* Active Open Corrugated Shipping Carton + Dynamically Packed Trays */}
      <group ref={cartonRef} position={[PACK_X, CARTON_FLOOR_Y - 0.005, PACK_Z]}>
        <OpenShippingCarton packedCount={0} warm={warmTray} allergen={allergen} light={light} />
        <group ref={slot1Ref} visible>
          <mesh position={[0, 0.02 + BOX_HEIGHT / 2, PACK_SLOT_OFFSETS[0][1]]} castShadow receiveShadow>
            <boxGeometry args={[BOX_WIDTH, BOX_HEIGHT, BOX_DEPTH]} />
            <meshStandardMaterial color={warmTray ? "#FCA5A5" : light ? "#F8FAFC" : "#9BB0C4"} roughness={0.42} />
          </mesh>
          <mesh position={[0, 0.02 + BOX_HEIGHT + 0.002, PACK_SLOT_OFFSETS[0][1]]}>
            <boxGeometry args={[BOX_WIDTH * 0.8, 0.005, BOX_DEPTH * 0.44]} />
            <meshStandardMaterial color={warmTray ? "#DC2626" : "#0E7490"} />
          </mesh>
        </group>
        <group ref={slot2Ref} visible={false}>
          <mesh position={[0, 0.02 + BOX_HEIGHT / 2, PACK_SLOT_OFFSETS[1][1]]} castShadow receiveShadow>
            <boxGeometry args={[BOX_WIDTH, BOX_HEIGHT, BOX_DEPTH]} />
            <meshStandardMaterial color={warmTray ? "#FCA5A5" : light ? "#F8FAFC" : "#9BB0C4"} roughness={0.42} />
          </mesh>
          <mesh position={[0, 0.02 + BOX_HEIGHT + 0.002, PACK_SLOT_OFFSETS[1][1]]}>
            <boxGeometry args={[BOX_WIDTH * 0.8, 0.005, BOX_DEPTH * 0.44]} />
            <meshStandardMaterial color={warmTray ? "#DC2626" : "#0E7490"} />
          </mesh>
        </group>
      </group>

      {/* Marked Reject Bin beside outfeed lane */}
      <group position={[PACK_X, 0, 0.72]}>
        <mesh position={[0, 0.28, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.42, 0.56, 0.36]} />
          <meshStandardMaterial color={frameCol} roughness={0.55} metalness={0.42} />
        </mesh>
        <mesh position={[0, 0.57, 0]}>
          <boxGeometry args={[0.45, 0.035, 0.39]} />
          <meshStandardMaterial color="#D97706" roughness={0.4} metalness={0.35} />
        </mesh>
      </group>

      {/* 3-Tier Industrial Andon Stack-Light Tower */}
      <group position={[1.52, 0, -1.16]}>
        <mesh position={[0, 0.85, 0]} castShadow>
          <cylinderGeometry args={[0.024, 0.03, 1.7, 14]} />
          <meshStandardMaterial color={metalCol} roughness={0.28} metalness={0.82} />
        </mesh>
        <mesh position={[0, 0.03, 0]} castShadow>
          <cylinderGeometry args={[0.11, 0.13, 0.06, 18]} />
          <meshStandardMaterial color={frameCol} roughness={0.5} metalness={0.5} />
        </mesh>
        {/* Green / Amber / Red stack lenses */}
        <mesh position={[0, 1.76, 0]}>
          <cylinderGeometry args={[0.052, 0.052, 0.11, 18]} />
          <meshStandardMaterial
            color={greenOn ? "#10B981" : "#334155"}
            emissive="#10B981"
            emissiveIntensity={greenOn ? 1.2 : 0.08}
          />
        </mesh>
        <mesh position={[0, 1.88, 0]}>
          <cylinderGeometry args={[0.052, 0.052, 0.11, 18]} />
          <meshStandardMaterial
            color={amberOn ? "#F59E0B" : "#334155"}
            emissive="#F59E0B"
            emissiveIntensity={amberOn ? 1.2 : 0.08}
          />
        </mesh>
        <mesh position={[0, 2.0, 0]}>
          <cylinderGeometry args={[0.052, 0.052, 0.11, 18]} />
          <meshStandardMaterial
            color={redOn ? "#EF4444" : "#334155"}
            emissive="#EF4444"
            emissiveIntensity={redOn ? 1.3 : 0.08}
          />
        </mesh>
      </group>

      {/* Extruded aluminum rear perimeter framing posts */}
      {[[-1.82, -1.72], [0.0, -1.72], [1.92, -1.72]].map(([px, pz], idx) => (
        <mesh key={idx} position={[px, 0.62, pz]} castShadow>
          <boxGeometry args={[0.055, 1.24, 0.055]} />
          <meshStandardMaterial color={metalCol} roughness={0.34} metalness={0.76} />
        </mesh>
      ))}
      <mesh position={[0.05, 1.18, -1.72]} castShadow>
        <boxGeometry args={[3.78, 0.045, 0.045]} />
        <meshStandardMaterial color={metalCol} roughness={0.34} metalness={0.76} />
      </mesh>

      {/* Yellow/black safety-perimeter floor striping */}
      <instancedMesh ref={stripesYellowRef} args={[undefined, undefined, 28]}>
        <boxGeometry args={[0.18, 0.008, 0.08]} />
        <meshStandardMaterial color="#EAB308" roughness={0.65} />
      </instancedMesh>
      <instancedMesh ref={stripesDarkRef} args={[undefined, undefined, 28]}>
        <boxGeometry args={[0.18, 0.008, 0.08]} />
        <meshStandardMaterial color="#1E293B" roughness={0.7} />
      </instancedMesh>
    </group>
  );
}
