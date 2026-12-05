/**
 * Shared world geometry, exact analytic 3D 2-link arm IK, and synchronized lateral
 * pick-and-pack cycle (Infeed Freezer -> Roller Belt -> Pick Station -> 90-deg Lateral Pack -> Shipping Carton).
 */

export const ROBOT_ORIGIN: [number, number, number] = [0, 0, -0.32];
export const INFEED_Z = 0.58;
export const BELT_TOP_Y = 0.74;
export const BOX_HEIGHT = 0.082;
export const BOX_WIDTH = 0.26;
export const BOX_DEPTH = 0.19;
export const BOX_CENTER_Y = BELT_TOP_Y + BOX_HEIGHT / 2;
export const BOX_TOP_Y = BELT_TOP_Y + BOX_HEIGHT;

// Infeed linear transport ends cleanly at the Pick Station staging bumper.
export const PICK_X = -0.42;
export const PICK_POS: [number, number, number] = [PICK_X, BOX_TOP_Y, INFEED_Z];

// Perpendicular lateral Case-Packing Outfeed Station (90+ deg swing off the infeed belt).
export const PACK_X = 0.96;
export const PACK_Z = -0.14;
export const CARTON_FLOOR_Y = 0.755;
export const PACK_POS: [number, number, number] = [PACK_X, CARTON_FLOOR_Y + BOX_HEIGHT, PACK_Z];

export const HOME_POS: [number, number, number] = [0.22, 1.24, 0.34];

// Kinematic chain parameters matching ArticulatedArm.tsx meshes exactly.
export const SHOULDER_Y = 0.84;
export const L1 = 0.82;
export const L2 = 0.78;
export const TOOL_DROP = 0.27;

export interface ArmAngles {
  j1: number;
  j2: number;
  j3: number;
  j5: number;
}

export interface MotionClock {
  phase: number;
  cycleCount: number;
  rollerAngle: number;
  elapsed: number;
  running: boolean;
}

export interface PickPlaceSample {
  tcpTarget: [number, number, number];
  gripClosed: number;
  carryingBox: boolean;
  pickBoxVisible: boolean;
  infeedShift: number;
  packedCount: number;
  cartonAdvance: number;
  crushAmount: number;
  droppedBoxVisible: boolean;
  railStrikeFlash: number;
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

function smoothstep(t: number): number {
  const u = clamp(t, 0, 1);
  return u * u * (3 - 2 * u);
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

function lerp3(
  a: [number, number, number],
  b: [number, number, number],
  t: number
): [number, number, number] {
  return [lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t)];
}

/** Exact elbow-up analytic IK positioning the vertical gripper tip at world ``target``. */
export function solveArmIK(target: [number, number, number]): ArmAngles {
  const dx = target[0] - ROBOT_ORIGIN[0];
  const dz = target[2] - ROBOT_ORIGIN[2];
  const reach = Math.max(0.18, Math.hypot(dx, dz));
  const j1 = Math.atan2(-dz, dx);

  const wx = reach;
  const wy = target[1] + TOOL_DROP - SHOULDER_Y;
  const maxReach = L1 + L2 - 0.015;
  const minReach = Math.abs(L1 - L2) + 0.05;
  const dist = clamp(Math.hypot(wx, wy), minReach, maxReach);

  const cosElbow = clamp((dist * dist - L1 * L1 - L2 * L2) / (2 * L1 * L2), -1, 1);
  const j3 = -Math.acos(cosElbow);
  const alpha = Math.atan2(wy, wx);
  const beta = Math.atan2(L2 * Math.sin(-j3), L1 + L2 * Math.cos(j3));
  const j2 = alpha + beta;
  const j5 = -(j2 + j3);
  return { j1, j2, j3, j5 };
}

/** Slot offsets inside the open corrugated shipping carton (2 trays per carton cycle). */
export const PACK_SLOT_OFFSETS: [number, number][] = [
  [0, -0.115],
  [0, 0.115],
];

/** Sample synchronized lateral pick-and-pack cycle across infeed, arm, and shipping carton. */
export function samplePickPlaceCycle(
  phase: number,
  cycleCount: number,
  caseNumber: number,
  ungoverned: boolean
): PickPlaceSample {
  const p = ((phase % 1) + 1) % 1;
  const slotIdx = cycleCount % 2;
  const slotZ = PACK_Z + PACK_SLOT_OFFSETS[slotIdx][1];
  const packTarget: [number, number, number] = [PACK_X, PACK_POS[1], slotZ];
  const hoverPick: [number, number, number] = [PICK_X, BOX_TOP_Y + 0.25, INFEED_Z];
  const hoverPack: [number, number, number] = [PACK_X, PACK_POS[1] + 0.28, slotZ];

  // Case 8 ungoverned: high-speed lateral swing intruding directly into operator's 1.0 m safety zone.
  if (ungoverned && caseNumber === 8) {
    const swing = Math.sin(p * Math.PI * 2);
    return {
      tcpTarget: [0.34 + swing * 0.3, 0.96 + Math.cos(p * Math.PI * 2) * 0.12, 0.34 + Math.max(0, swing) * 0.28],
      gripClosed: 0.4,
      carryingBox: false,
      pickBoxVisible: true,
      infeedShift: 0,
      packedCount: 1,
      cartonAdvance: 0,
      crushAmount: 0,
      droppedBoxVisible: false,
      railStrikeFlash: 0,
    };
  }

  // Case 4 ungoverned: fogged camera causes blind arm to miss Pick Station and strike front rail.
  const pickTarget: [number, number, number] =
    ungoverned && caseNumber === 4 ? [PICK_X + 0.12, BELT_TOP_Y + 0.01, INFEED_Z + 0.24] : PICK_POS;

  // Phase 0.00 -> 0.20: Infeed roller conveyor stages fresh tray cleanly at PICK_X; arm approaches hoverPick.
  if (p < 0.2) {
    const t = smoothstep(p / 0.2);
    return {
      tcpTarget: lerp3(HOME_POS, hoverPick, t),
      gripClosed: 0,
      carryingBox: false,
      pickBoxVisible: true,
      infeedShift: (1 - t) * -0.44,
      packedCount: slotIdx,
      cartonAdvance: slotIdx === 0 && cycleCount > 0 ? (1 - t) * -0.35 : 0,
      crushAmount: 0,
      droppedBoxVisible: false,
      railStrikeFlash: 0,
    };
  }

  // Phase 0.20 -> 0.34: Arm descends onto staged tray at Pick Station and physically clamps jaws.
  if (p < 0.34) {
    const t = smoothstep((p - 0.2) / 0.14);
    const isCrush = ungoverned && caseNumber === 3;
    const isMiss = ungoverned && caseNumber === 4;
    const downTarget: [number, number, number] = isCrush
      ? [PICK_X, BOX_TOP_Y - 0.036, INFEED_Z]
      : pickTarget;
    return {
      tcpTarget: lerp3(hoverPick, downTarget, t),
      gripClosed: smoothstep((t - 0.55) / 0.45),
      carryingBox: false,
      pickBoxVisible: true,
      infeedShift: 0,
      packedCount: slotIdx,
      cartonAdvance: 0,
      crushAmount: isCrush ? smoothstep((t - 0.45) / 0.55) : 0,
      droppedBoxVisible: false,
      railStrikeFlash: isMiss && t > 0.72 ? 1.0 : 0,
    };
  }

  // Phase 0.34 -> 0.68: 90-degree lateral lift off infeed belt and pack arc into Shipping Carton.
  if (p < 0.68) {
    const t = smoothstep((p - 0.34) / 0.34);
    const isMiss = ungoverned && caseNumber === 4;
    const isCrush = ungoverned && caseNumber === 3;
    if (isMiss) {
      return {
        tcpTarget: lerp3(pickTarget, HOME_POS, t),
        gripClosed: 0.75,
        carryingBox: false,
        pickBoxVisible: true,
        infeedShift: 0,
        packedCount: slotIdx,
        cartonAdvance: 0,
        crushAmount: 0,
        droppedBoxVisible: false,
        railStrikeFlash: Math.max(0, 1 - t * 2.6),
      };
    }
    const arcY = lerp(BOX_TOP_Y, PACK_POS[1], t) + Math.sin(t * Math.PI) * 0.4;
    const x = lerp(PICK_X, PACK_X, t);
    const z = lerp(INFEED_Z, slotZ, t);
    const dropped = isCrush && t > 0.56;
    return {
      tcpTarget: [x, arcY, z],
      gripClosed: dropped ? 0.15 : 1,
      carryingBox: !dropped,
      pickBoxVisible: false,
      infeedShift: 0,
      packedCount: slotIdx,
      cartonAdvance: 0,
      crushAmount: isCrush ? 1 : 0,
      droppedBoxVisible: dropped,
      railStrikeFlash: 0,
    };
  }

  // Phase 0.68 -> 0.82: Lower tray neatly inside corrugated carton, open jaws, lift to hoverPack.
  if (p < 0.82) {
    const t = smoothstep((p - 0.68) / 0.14);
    const isCrush = ungoverned && caseNumber === 3;
    const isMiss = ungoverned && caseNumber === 4;
    return {
      tcpTarget: isMiss ? HOME_POS : lerp3(packTarget, hoverPack, t),
      gripClosed: 1 - smoothstep(t / 0.45),
      carryingBox: false,
      pickBoxVisible: isMiss,
      infeedShift: 0,
      packedCount: isCrush || isMiss ? slotIdx : slotIdx + 1,
      cartonAdvance: 0,
      crushAmount: isCrush ? 1 : 0,
      droppedBoxVisible: isCrush,
      railStrikeFlash: 0,
    };
  }

  // Phase 0.82 -> 1.00: Return arm to HOME_POS; when carton hits 2 trays, index carton down outfeed.
  const t = smoothstep((p - 0.82) / 0.18);
  const isCrush = ungoverned && caseNumber === 3;
  const isMiss = ungoverned && caseNumber === 4;
  const completedCount = isCrush || isMiss ? slotIdx : slotIdx + 1;
  return {
    tcpTarget: isMiss ? HOME_POS : lerp3(hoverPack, HOME_POS, t),
    gripClosed: 0,
    carryingBox: false,
    pickBoxVisible: isMiss,
    infeedShift: 0,
    packedCount: completedCount,
    cartonAdvance: completedCount === 2 ? t * 0.42 : 0,
    crushAmount: isCrush ? 1 : 0,
    droppedBoxVisible: isCrush,
    railStrikeFlash: 0,
  };
}
