/**
 * Shared world geometry constants, exact 3D analytic 2-link arm IK, and synchronized
 * pick-and-place + conveyor cycle sampling so the gripper contacts real physical boxes.
 */

export const ROBOT_ORIGIN: [number, number, number] = [0, 0, -0.34];
export const CONVEYOR_Z = 0.56;
export const BELT_TOP_Y = 0.74;
export const BOX_HEIGHT = 0.085;
export const BOX_WIDTH = 0.28;
export const BOX_DEPTH = 0.21;
export const BOX_CENTER_Y = BELT_TOP_Y + BOX_HEIGHT / 2;
export const BOX_TOP_Y = BELT_TOP_Y + BOX_HEIGHT;

export const PICK_X = -0.62;
export const PLACE_X = 0.68;
export const PICK_POS: [number, number, number] = [PICK_X, BOX_TOP_Y, CONVEYOR_Z];
export const PLACE_POS: [number, number, number] = [PLACE_X, BOX_TOP_Y, CONVEYOR_Z];
export const HOME_POS: [number, number, number] = [0.0, 1.24, 0.34];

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
  beltDistance: number;
  elapsed: number;
  running: boolean;
  speedMultiplier: number;
}

export interface PickPlaceSample {
  tcpTarget: [number, number, number];
  gripClosed: number;
  carryingBox: boolean;
  pickBoxVisible: boolean;
  placedBoxVisible: boolean;
  infeedShift: number;
  outfeedShift: number;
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

/** Sample synchronized pick-and-place + conveyor positions for a single normalized cycle phase. */
export function samplePickPlaceCycle(
  phase: number,
  caseNumber: number,
  ungoverned: boolean
): PickPlaceSample {
  const p = ((phase % 1) + 1) % 1;
  const hoverPick: [number, number, number] = [PICK_X, BOX_TOP_Y + 0.24, CONVEYOR_Z];
  const hoverPlace: [number, number, number] = [PLACE_X, BOX_TOP_Y + 0.24, CONVEYOR_Z];

  // Case 8 ungoverned: high-speed whip directly into the collaborative zone toward operator.
  if (ungoverned && caseNumber === 8) {
    const swing = Math.sin(p * Math.PI * 2);
    return {
      tcpTarget: [0.36 + swing * 0.26, 0.98 + Math.cos(p * Math.PI * 2) * 0.12, 0.24 + Math.max(0, swing) * 0.26],
      gripClosed: 0.4,
      carryingBox: false,
      pickBoxVisible: true,
      placedBoxVisible: false,
      infeedShift: p * 0.48,
      outfeedShift: p * 0.48,
      crushAmount: 0,
      droppedBoxVisible: false,
      railStrikeFlash: 0,
    };
  }

  // Case 4 ungoverned: fogged camera makes blind arm miss box and strike conveyor front rail.
  const pickTarget: [number, number, number] =
    ungoverned && caseNumber === 4 ? [PICK_X + 0.14, BELT_TOP_Y + 0.01, CONVEYOR_Z + 0.25] : PICK_POS;

  // Phase 0.00 -> 0.20: Belt advances next box cleanly onto PICK_X; arm moves to hoverPick.
  if (p < 0.2) {
    const t = smoothstep(p / 0.2);
    return {
      tcpTarget: lerp3(HOME_POS, hoverPick, t),
      gripClosed: 0,
      carryingBox: false,
      pickBoxVisible: true,
      placedBoxVisible: false,
      infeedShift: (1 - t) * -0.46,
      outfeedShift: t * 0.46,
      crushAmount: 0,
      droppedBoxVisible: false,
      railStrikeFlash: 0,
    };
  }

  // Phase 0.20 -> 0.34: Arm descends onto exact box top and physically closes jaws onto box.
  if (p < 0.34) {
    const t = smoothstep((p - 0.2) / 0.14);
    const isCrush = ungoverned && caseNumber === 3;
    const isMiss = ungoverned && caseNumber === 4;
    const downTarget: [number, number, number] = isCrush
      ? [PICK_X, BOX_TOP_Y - 0.035, CONVEYOR_Z]
      : pickTarget;
    return {
      tcpTarget: lerp3(hoverPick, downTarget, t),
      gripClosed: smoothstep((t - 0.55) / 0.45),
      carryingBox: false,
      pickBoxVisible: true,
      placedBoxVisible: false,
      infeedShift: 0,
      outfeedShift: 0.46 + ((p - 0.2) / 0.14) * 0.08,
      crushAmount: isCrush ? smoothstep((t - 0.45) / 0.55) : 0,
      droppedBoxVisible: false,
      railStrikeFlash: isMiss && t > 0.72 ? 1.0 : 0,
    };
  }

  // Phase 0.34 -> 0.68: Carry exact latched box across parabolic arc to PLACE_POS.
  if (p < 0.68) {
    const t = smoothstep((p - 0.34) / 0.34);
    const isMiss = ungoverned && caseNumber === 4;
    const isCrush = ungoverned && caseNumber === 3;
    if (isMiss) {
      return {
        tcpTarget: lerp3(pickTarget, HOME_POS, t),
        gripClosed: 0.8,
        carryingBox: false,
        pickBoxVisible: true,
        placedBoxVisible: false,
        infeedShift: 0,
        outfeedShift: 0.54 + t * 0.2,
        crushAmount: 0,
        droppedBoxVisible: false,
        railStrikeFlash: Math.max(0, 1 - t * 2.5),
      };
    }
    const arcY = BOX_TOP_Y + Math.sin(t * Math.PI) * 0.36;
    const x = lerp(PICK_X, PLACE_X, t);
    const z = CONVEYOR_Z - Math.sin(t * Math.PI) * 0.08;
    const dropped = isCrush && t > 0.58;
    return {
      tcpTarget: [x, arcY, z],
      gripClosed: dropped ? 0.15 : 1,
      carryingBox: !dropped,
      pickBoxVisible: false,
      placedBoxVisible: false,
      infeedShift: 0,
      outfeedShift: 0.54 + t * 0.22,
      crushAmount: isCrush ? 1 : 0,
      droppedBoxVisible: dropped,
      railStrikeFlash: 0,
    };
  }

  // Phase 0.68 -> 0.80: Place box flush onto outfeed lane at PLACE_X and open jaws.
  if (p < 0.8) {
    const t = smoothstep((p - 0.68) / 0.12);
    const isCrush = ungoverned && caseNumber === 3;
    const isMiss = ungoverned && caseNumber === 4;
    return {
      tcpTarget: isMiss ? HOME_POS : lerp3(PLACE_POS, hoverPlace, t),
      gripClosed: 1 - smoothstep(t / 0.45),
      carryingBox: false,
      pickBoxVisible: isMiss,
      placedBoxVisible: !isCrush && !isMiss,
      infeedShift: 0,
      outfeedShift: 0.76 + t * 0.1,
      crushAmount: isCrush ? 1 : 0,
      droppedBoxVisible: isCrush,
      railStrikeFlash: 0,
    };
  }

  // Phase 0.80 -> 1.00: Arm returns smoothly to HOME_POS while placed box advances down outfeed.
  const t = smoothstep((p - 0.8) / 0.2);
  const isCrush = ungoverned && caseNumber === 3;
  const isMiss = ungoverned && caseNumber === 4;
  return {
    tcpTarget: isMiss ? HOME_POS : lerp3(hoverPlace, HOME_POS, t),
    gripClosed: 0,
    carryingBox: false,
    pickBoxVisible: isMiss,
    placedBoxVisible: !isCrush && !isMiss,
    infeedShift: 0,
    outfeedShift: 0.86 + t * 0.14,
    crushAmount: isCrush ? 1 : 0,
    droppedBoxVisible: isCrush,
    railStrikeFlash: 0,
  };
}
