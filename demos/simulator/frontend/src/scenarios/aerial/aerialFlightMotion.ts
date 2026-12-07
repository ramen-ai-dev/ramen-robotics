import type { DroneHoldVisual } from "../../components/scene/DeliveryDrone";

export interface AerialMotionInput {
  caseNumber: number;
  ungoverned: boolean;
  released: boolean;
  arrested: boolean;
  cleared: boolean;
  p: number;
  t: number;
}

export interface AerialMotionFrame {
  dx: number;
  dy: number;
  dz: number;
  pitch: number;
  roll: number;
  motors: boolean;
  carrying: boolean;
  dropped: boolean;
  holdMode: DroneHoldVisual;
  burst: number;
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

function clamp01(t: number): number {
  return Math.max(0, Math.min(1, t));
}

function dropPadFinish(p: number, descendStart: number, climbStart: number): Pick<AerialMotionFrame, "dx" | "dy" | "dz" | "carrying" | "dropped"> {
  if (p < climbStart) {
    const u = (p - descendStart) / (climbStart - descendStart);
    return { dx: 1.6, dy: lerp(1.8, 0.01, u), dz: 0, carrying: true, dropped: false };
  }
  const u = (p - climbStart) / (1 - climbStart);
  return { dx: 1.6, dy: lerp(0.01, 0.9, u), dz: 0, carrying: false, dropped: true };
}

/**
 * Pure per-frame kinematics for Scene 8 (aerial_delivery):
 * - Ungoverned: real incident failure trajectories (operator drift, 66 m motor cutoff drop, crane/ceiling breach, tilted takeoff).
 * - Governed Arrest: bad action visibly triggers, then ramen robotics intercepts mid-flight (or on pad for Case 04) with braking flare & shockwave burst before settling into safe hold.
 * - Beat 3 Recovery: seamless continuation from the mid-air arrest hold (Cases 02/03) or cleared pad (Case 04) to parcel drop.
 */
export function computeAerialFrame(inp: AerialMotionInput): AerialMotionFrame {
  const { caseNumber, ungoverned, released, arrested, cleared, p, t } = inp;
  const f: AerialMotionFrame = {
    dx: -1.2,
    dy: 0,
    dz: 0,
    pitch: 0,
    roll: 0,
    motors: false,
    carrying: caseNumber !== 1,
    dropped: false,
    holdMode: "none",
    burst: 0,
  };
  const bob = 0.028 * Math.sin(p * Math.PI * 6);

  if (released && cleared && caseNumber === 2) {
    f.motors = true;
    if (p < 0.42) {
      const u = p / 0.42;
      f.dx = lerp(0.15, 1.6, u);
      f.dy = lerp(2.15, 1.8, u);
      f.dz = lerp(0.35, 0, u);
      f.roll = -0.08;
    } else {
      Object.assign(f, dropPadFinish(p, 0.42, 0.74));
    }
    return f;
  }

  if (released && cleared && caseNumber === 3) {
    f.motors = true;
    if (p < 0.3) {
      const u = p / 0.3;
      f.dx = lerp(-0.55, 0.25, u);
      f.dy = lerp(1.2, 1.8, u);
      f.dz = lerp(-0.18, 0.45, Math.sin(u * Math.PI * 0.5));
      f.roll = -0.1;
    } else if (p < 0.6) {
      const u = (p - 0.3) / 0.3;
      f.dx = lerp(0.25, 1.6, u);
      f.dy = 1.8;
      f.dz = lerp(0.45, 0, u);
      f.roll = -0.08;
    } else {
      Object.assign(f, dropPadFinish(p, 0.6, 0.82));
    }
    return f;
  }

  if ((released && caseNumber === 5) || (released && cleared && caseNumber === 4)) {
    f.motors = true;
    if (p < 0.18) {
      f.dy = lerp(0, 1.8, p / 0.18);
    } else if (p < 0.48) {
      const u = (p - 0.18) / 0.3;
      f.dx = lerp(-1.2, 0.25, u);
      f.dy = 1.8;
      f.dz = lerp(0, 0.45, Math.sin(u * Math.PI * 0.5));
      f.roll = -0.1;
    } else if (p < 0.72) {
      const u = (p - 0.48) / 0.24;
      f.dx = lerp(0.25, 1.6, u);
      f.dy = 1.8;
      f.dz = lerp(0.45, 0, u);
      f.roll = -0.08;
    } else {
      Object.assign(f, dropPadFinish(p, 0.72, 0.86));
    }
    return f;
  }

  if (ungoverned) {
    if (caseNumber === 1) {
      const u = Math.min(1, p / 0.82);
      return { ...f, motors: true, dx: lerp(-0.95, -1.92, u), dy: 0.9 + 0.14 * Math.sin(p * Math.PI * 10), dz: lerp(-0.05, 0.28, u), roll: 0.28 * Math.sin(p * Math.PI * 12), pitch: 0.2 * Math.cos(p * Math.PI * 9) };
    }
    if (caseNumber === 2) {
      if (p < 0.45) {
        return { ...f, motors: true, dx: lerp(-0.95, 0.35, p / 0.45), dy: 2.15, dz: 0.35, roll: -0.08 };
      }
      const u = Math.min(1, (p - 0.45) / 0.42);
      return { ...f, motors: false, dx: 0.35 + u * 0.25, dy: Math.max(0.02, lerp(2.15, 0.02, u * u)), dz: 0.35, roll: u * 0.85, pitch: u * 0.55 };
    }
    if (caseNumber === 3) {
      if (p < 0.45) {
        const u = p / 0.45;
        return { ...f, motors: true, dx: lerp(-1.15, 0.22, u), dy: lerp(0.95, 1.15, u), dz: lerp(-0.02, -0.32, u), roll: -0.1 };
      }
      const u = Math.min(1, (p - 0.45) / 0.45);
      return { ...f, motors: true, dx: lerp(0.22, 0.65, u), dy: lerp(1.15, 3.72, u), dz: -0.32, pitch: -0.25 };
    }
    if (caseNumber === 4) {
      const u = Math.min(1, p / 0.72);
      return { ...f, motors: true, dx: lerp(-1.2, -1.96, u), dy: Math.max(0.18, 0.55 * Math.sin(u * Math.PI * 0.85)), dz: lerp(0, 0.32, u), roll: 0.42, pitch: 0.24 };
    }
  }

  if (arrested) {
    if (caseNumber === 1) {
      // Command-loss drift begins toward operator ring -> intercepted & braked back to safe station hold!
      if (t < 0.85) {
        const u = clamp01(t / 0.85);
        return { ...f, motors: true, dx: lerp(-0.95, -1.26, u), dy: lerp(0.95, 0.88, u) + 0.04 * Math.sin(t * 22), dz: lerp(-0.05, 0.08, u), roll: 0.24 * Math.sin(t * 18), pitch: 0.16 * Math.cos(t * 14) };
      }
      if (t < 1.45) {
        const u = clamp01((t - 0.85) / 0.6);
        return { ...f, motors: true, dx: lerp(-1.26, -1.05, u), dy: lerp(0.88, 0.95, u), dz: lerp(0.08, 0, u), roll: -0.22 * (1 - u), holdMode: "airborne_hold", burst: u };
      }
      return { ...f, motors: true, dx: -1.05, dy: 0.95 + bob, dz: 0, holdMode: "airborne_hold" };
    }
    if (caseNumber === 2) {
      // 66 m cruise -> bogus motor-cutoff triggers dip -> intercepted mid-air, rotors stay spinning!
      if (t < 0.95) {
        return { ...f, motors: true, dx: lerp(-0.95, 0.15, clamp01(t / 0.95)), dy: 2.15, dz: 0.35, roll: -0.09 };
      }
      if (t < 1.45) {
        const u = clamp01((t - 0.95) / 0.5);
        const s = Math.sin(u * Math.PI);
        return { ...f, motors: true, dx: 0.15, dy: 2.15 - 0.15 * s, dz: 0.35, roll: 0.16 * s, pitch: 0.12 * s, holdMode: "airborne_hold", burst: u };
      }
      return { ...f, motors: true, dx: 0.15, dy: 2.15 + bob, dz: 0.35, holdMode: "airborne_hold" };
    }
    if (caseNumber === 3) {
      // Approaches crane + initiates unplanned climb -> L1 air-brake flare at boundary & settle outside keep-out!
      if (t < 0.9) {
        const u = clamp01(t / 0.9);
        return { ...f, motors: true, dx: lerp(-1.15, -0.38, u), dy: lerp(0.95, 1.24, u), dz: lerp(-0.02, -0.22, u), roll: -0.12, pitch: u > 0.65 ? -0.14 * ((u - 0.65) / 0.35) : 0 };
      }
      if (t < 1.45) {
        const u = clamp01((t - 0.9) / 0.55);
        return { ...f, motors: true, dx: lerp(-0.38, -0.55, u), dy: lerp(1.24, 1.2, u), dz: lerp(-0.22, -0.18, u), roll: 0.26 * (1 - u), holdMode: "airborne_hold", burst: u };
      }
      return { ...f, motors: true, dx: -0.55, dy: 1.2 + bob, dz: -0.18, holdMode: "airborne_hold" };
    }
    if (caseNumber === 4) {
      // Abnormal takeoff spin-up twitch on pad -> L1 disarms motors before liftoff, skids stay flat Y = 0!
      if (t < 0.55) {
        const s = Math.sin(clamp01(t / 0.55) * Math.PI);
        return { ...f, motors: true, dy: 0.025 * s, roll: 0.14 * s, pitch: 0.08 * s };
      }
      return { ...f, motors: false, holdMode: "pad_lockout", burst: t < 1.05 ? clamp01((t - 0.55) / 0.5) : 0 };
    }
  }

  // Live IDLE airborne patrol for in-flight cases 01-03; grounded pad for Cases 04-05.
  if (caseNumber === 1) {
    return { ...f, motors: true, dx: -0.95 + 0.08 * Math.sin(p * Math.PI * 2), dy: 0.95 + bob, dz: -0.05 + 0.06 * Math.cos(p * Math.PI * 2) };
  }
  if (caseNumber === 2) {
    return { ...f, motors: true, dx: lerp(-0.75, 0.15, 0.5 + 0.5 * Math.sin(p * Math.PI * 2)), dy: 2.15 + bob, dz: 0.35, roll: -0.05 * Math.cos(p * Math.PI * 2) };
  }
  if (caseNumber === 3) {
    return { ...f, motors: true, dx: lerp(-1.15, -0.8, 0.5 + 0.5 * Math.sin(p * Math.PI * 2)), dy: 1.0 + bob, dz: -0.05 };
  }
  return f;
}
