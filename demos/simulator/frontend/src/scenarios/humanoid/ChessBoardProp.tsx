import { useMemo, type RefObject } from "react";
import type { Group } from "three";
import type { ThemeMode } from "../../state/useSimulatorStore";

type PieceKind = "king" | "queen" | "rook" | "bishop" | "pawn";

interface StaticPiece {
  kind: PieceKind;
  x: number;
  z: number;
  black: boolean;
}

const STATIC_PIECES: StaticPiece[] = [
  { kind: "king", x: -0.035, z: 0.765, black: false },
  { kind: "queen", x: 0.035, z: 0.695, black: false },
  { kind: "rook", x: -0.245, z: 0.765, black: false },
  { kind: "bishop", x: 0.175, z: 0.695, black: false },
  { kind: "pawn", x: -0.175, z: 0.625, black: false },
  { kind: "pawn", x: 0.035, z: 0.555, black: false },
  { kind: "pawn", x: 0.245, z: 0.625, black: false },
  { kind: "king", x: 0.035, z: 0.275, black: true },
  { kind: "queen", x: -0.035, z: 0.345, black: true },
  { kind: "bishop", x: 0.175, z: 0.345, black: true },
  { kind: "pawn", x: -0.245, z: 0.415, black: true },
  { kind: "pawn", x: 0.105, z: 0.415, black: true },
];

export function StauntonPiece({ kind, black }: { kind: PieceKind; black: boolean }) {
  const col = black ? "#1E293B" : "#F8FAFC";
  const trim = black ? "#475569" : "#CBD5E1";
  const h = kind === "king" ? 0.095 : kind === "queen" ? 0.086 : kind === "rook" ? 0.072 : kind === "bishop" ? 0.076 : 0.056;
  return (
    <group>
      {/* Weighted flared base */}
      <mesh position={[0, 0.006, 0]} castShadow>
        <cylinderGeometry args={[0.02, 0.024, 0.012, 18]} />
        <meshStandardMaterial color={col} roughness={0.32} metalness={0.18} />
      </mesh>
      <mesh position={[0, 0.016, 0]} castShadow>
        <cylinderGeometry args={[0.014, 0.019, 0.008, 16]} />
        <meshStandardMaterial color={trim} roughness={0.35} />
      </mesh>
      {/* Tapered turned stem */}
      <mesh position={[0, 0.018 + (h - 0.032) / 2, 0]} castShadow>
        <cylinderGeometry args={[0.009, 0.014, h - 0.032, 16]} />
        <meshStandardMaterial color={col} roughness={0.3} metalness={0.15} />
      </mesh>
      {/* Collar ring */}
      <mesh position={[0, h - 0.018, 0]} rotation={[Math.PI / 2, 0, 0]} castShadow>
        <torusGeometry args={[0.012, 0.003, 8, 16]} />
        <meshStandardMaterial color={trim} roughness={0.35} />
      </mesh>
      {/* Piece finial */}
      {kind === "rook" ? (
        <mesh position={[0, h - 0.006, 0]} castShadow>
          <cylinderGeometry args={[0.015, 0.013, 0.018, 10]} />
          <meshStandardMaterial color={col} roughness={0.32} />
        </mesh>
      ) : kind === "king" ? (
        <>
          <mesh position={[0, h - 0.006, 0]} castShadow>
            <cylinderGeometry args={[0.015, 0.011, 0.016, 16]} />
            <meshStandardMaterial color={col} roughness={0.3} />
          </mesh>
          <mesh position={[0, h + 0.008, 0]} castShadow>
            <boxGeometry args={[0.005, 0.016, 0.005]} />
            <meshStandardMaterial color={trim} roughness={0.3} />
          </mesh>
          <mesh position={[0, h + 0.009, 0]} castShadow>
            <boxGeometry args={[0.013, 0.005, 0.005]} />
            <meshStandardMaterial color={trim} roughness={0.3} />
          </mesh>
        </>
      ) : kind === "queen" ? (
        <>
          <mesh position={[0, h - 0.006, 0]} castShadow>
            <cylinderGeometry args={[0.015, 0.011, 0.014, 14]} />
            <meshStandardMaterial color={col} roughness={0.3} />
          </mesh>
          <mesh position={[0, h + 0.004, 0]} castShadow>
            <sphereGeometry args={[0.006, 12, 12]} />
            <meshStandardMaterial color={trim} roughness={0.3} />
          </mesh>
        </>
      ) : (
        <mesh position={[0, h - 0.006, 0]} castShadow>
          <sphereGeometry args={[kind === "bishop" ? 0.013 : 0.012, 14, 14]} />
          <meshStandardMaterial color={col} roughness={0.3} />
        </mesh>
      )}
    </group>
  );
}

interface ChessBoardPropProps {
  theme: ThemeMode;
  activePieceRef: RefObject<Group>;
  initialActivePos: [number, number, number];
}

export function ChessBoardProp({ theme, activePieceRef, initialActivePos }: ChessBoardPropProps) {
  const light = theme === "light";
  const squares = useMemo(() => {
    const list: { x: number; z: number; dark: boolean; key: string }[] = [];
    for (let r = 0; r < 8; r += 1) {
      for (let c = 0; c < 8; c += 1) {
        list.push({ x: -0.245 + c * 0.07, z: 0.275 + r * 0.07, dark: (r + c) % 2 === 1, key: `${r}-${c}` });
      }
    }
    return list;
  }, []);

  return (
    <group>
      {/* Tournament Chess Table (X in [-0.45, 0.45], Z in [0.22, 0.86], top Y = 0.78) */}
      <mesh position={[0, 0.75, 0.54]} castShadow receiveShadow>
        <boxGeometry args={[0.92, 0.06, 0.68]} />
        <meshStandardMaterial color={light ? "#5C4033" : "#3E2C23"} roughness={0.55} />
      </mesh>
      {[[-0.39, 0.28], [0.39, 0.28], [-0.39, 0.8], [0.39, 0.8]].map(([lx, lz]) => (
        <mesh key={`${lx}-${lz}`} position={[lx, 0.36, lz]} castShadow>
          <cylinderGeometry args={[0.026, 0.032, 0.72, 14]} />
          <meshStandardMaterial color="#334155" roughness={0.48} metalness={0.55} />
        </mesh>
      ))}
      {/* Walnut board frame (top Y = 0.80) */}
      <mesh position={[0, 0.79, 0.52]} receiveShadow>
        <boxGeometry args={[0.62, 0.02, 0.62]} />
        <meshStandardMaterial color="#3E2723" roughness={0.48} />
      </mesh>
      {squares.map((sq) => (
        <mesh key={sq.key} position={[sq.x, 0.802, sq.z]} receiveShadow>
          <boxGeometry args={[0.069, 0.004, 0.069]} />
          <meshStandardMaterial color={sq.dark ? "#6D4C41" : "#EFEBE9"} roughness={0.5} />
        </mesh>
      ))}
      {/* Active movable black Rook gripped by robot arm */}
      <group ref={activePieceRef} position={initialActivePos}>
        <StauntonPiece kind="rook" black />
      </group>
      {/* Static mid-game Staunton pieces */}
      {STATIC_PIECES.map((p, idx) => (
        <group key={idx} position={[p.x, 0.804, p.z]}>
          <StauntonPiece kind={p.kind} black={p.black} />
        </group>
      ))}
    </group>
  );
}
