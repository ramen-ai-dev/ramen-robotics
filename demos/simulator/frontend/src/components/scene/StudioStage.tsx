import { Grid, Line, OrbitControls } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import type { ComponentRef } from "react";
import type { ThemeMode } from "../../state/useSimulatorStore";

interface StudioStageProps {
  theme: ThemeMode;
  resetSeq: number;
  cameraPos?: [number, number, number];
  cameraTarget?: [number, number, number];
}

const DEFAULT_CAMERA: [number, number, number] = [4.55, 3.55, 5.15];
const DEFAULT_TARGET: [number, number, number] = [0.1, 0.82, 0.02];

export function StudioStage({
  theme,
  resetSeq,
  cameraPos = DEFAULT_CAMERA,
  cameraTarget = DEFAULT_TARGET,
}: StudioStageProps) {
  const controlsRef = useRef<ComponentRef<typeof OrbitControls>>(null);
  const { camera } = useThree();
  const light = theme === "light";

  useEffect(() => {
    camera.position.set(...cameraPos);
    if (controlsRef.current) {
      controlsRef.current.target.set(...cameraTarget);
      controlsRef.current.update();
    }
  }, [camera, resetSeq, cameraPos, cameraTarget]);

  const bg = light ? "#EEF2F6" : "#10151C";
  const floorColor = light ? "#E6ECF2" : "#10151C";
  const cellColor = light ? "#CBD5E1" : "#1B2531";
  const sectionColor = light ? "#94A3B8" : "#2B3B4D";

  return (
    <>
      <color attach="background" args={[bg]} />
      <fog attach="fog" args={[bg, 12, 26]} />

      <hemisphereLight
        args={[light ? "#FFFFFF" : "#B8CBE0", light ? "#CBD5E1" : "#10151C", light ? 0.95 : 0.6]}
      />
      <directionalLight
        position={[5.2, 8.6, 4.8]}
        intensity={light ? 1.48 : 1.25}
        color={light ? "#FFFFFF" : "#E6EEF8"}
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-camera-near={1}
        shadow-camera-far={24}
        shadow-camera-left={-5}
        shadow-camera-right={5}
        shadow-camera-top={5}
        shadow-camera-bottom={-5}
        shadow-bias={-0.0003}
      />
      <directionalLight
        position={[-5.2, 4.5, 3.0]}
        intensity={light ? 0.58 : 0.36}
        color={light ? "#DCEAFE" : "#35A9DB"}
      />
      <directionalLight
        position={[0.5, 3.5, -5.5]}
        intensity={light ? 0.38 : 0.32}
        color={light ? "#BAE6FD" : "#35A9DB"}
      />

      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.002, 0]} receiveShadow>
        <planeGeometry args={[32, 32]} />
        <meshStandardMaterial color={floorColor} roughness={0.92} metalness={0.04} />
      </mesh>

      <Grid
        position={[0, 0.001, 0]}
        args={[24, 24]}
        cellSize={0.5}
        cellThickness={0.65}
        cellColor={cellColor}
        sectionSize={2.0}
        sectionThickness={1.0}
        sectionColor={sectionColor}
        fadeDistance={18}
        fadeStrength={1.5}
        infiniteGrid
      />

      {/* Minimal world-frame XYZ coordinate axes */}
      <group position={[-2.35, 0.015, 2.05]}>
        <Line points={[[0, 0, 0], [0.42, 0, 0]]} color="#DC2626" lineWidth={1.8} />
        <Line points={[[0, 0, 0], [0, 0.42, 0]]} color="#059669" lineWidth={1.8} />
        <Line points={[[0, 0, 0], [0, 0, 0.42]]} color="#0284C7" lineWidth={1.8} />
      </group>

      <OrbitControls
        ref={controlsRef}
        makeDefault
        enableDamping
        dampingFactor={0.08}
        minPolarAngle={0.22}
        maxPolarAngle={1.44}
        minDistance={2.6}
        maxDistance={12.0}
        target={DEFAULT_TARGET}
      />
    </>
  );
}
