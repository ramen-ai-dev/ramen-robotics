import { Grid, Line, OrbitControls } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import type { ComponentRef } from "react";

interface StudioStageProps {
  resetSeq: number;
}

const DEFAULT_CAMERA: [number, number, number] = [4.5, 3.25, 4.75];
const DEFAULT_TARGET: [number, number, number] = [0.05, 0.85, 0.05];

export function StudioStage({ resetSeq }: StudioStageProps) {
  const controlsRef = useRef<ComponentRef<typeof OrbitControls>>(null);
  const { camera } = useThree();

  useEffect(() => {
    camera.position.set(...DEFAULT_CAMERA);
    if (controlsRef.current) {
      controlsRef.current.target.set(...DEFAULT_TARGET);
      controlsRef.current.update();
    }
  }, [camera, resetSeq]);

  return (
    <>
      <color attach="background" args={["#10151C"]} />
      <fog attach="fog" args={["#10151C", 11, 24]} />

      <hemisphereLight args={["#B8CBE0", "#10151C", 0.58]} />
      <directionalLight
        position={[5.5, 8.0, 4.5]}
        intensity={1.18}
        color="#E6EEF8"
        castShadow
        shadow-mapSize={[1024, 1024]}
        shadow-camera-near={1}
        shadow-camera-far={22}
        shadow-camera-left={-4.5}
        shadow-camera-right={4.5}
        shadow-camera-top={4.5}
        shadow-camera-bottom={-4.5}
        shadow-bias={-0.0004}
      />
      <directionalLight position={[-5.0, 4.0, -3.5]} intensity={0.34} color="#35A9DB" />

      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.002, 0]} receiveShadow>
        <planeGeometry args={[28, 28]} />
        <meshStandardMaterial color="#10151C" roughness={0.96} metalness={0.05} />
      </mesh>

      <Grid
        position={[0, 0.001, 0]}
        args={[22, 22]}
        cellSize={0.5}
        cellThickness={0.55}
        cellColor="#1B2531"
        sectionSize={2.0}
        sectionThickness={0.9}
        sectionColor="#2B3B4D"
        fadeDistance={16}
        fadeStrength={1.6}
        infiniteGrid
      />

      {/* Minimal world-frame XYZ coordinate axes */}
      <group position={[-2.25, 0.015, 2.05]}>
        <Line points={[[0, 0, 0], [0.42, 0, 0]]} color="#DB6464" lineWidth={1.6} />
        <Line points={[[0, 0, 0], [0, 0.42, 0]]} color="#37C58B" lineWidth={1.6} />
        <Line points={[[0, 0, 0], [0, 0, 0.42]]} color="#35A9DB" lineWidth={1.6} />
      </group>

      <OrbitControls
        ref={controlsRef}
        makeDefault
        enableDamping
        dampingFactor={0.08}
        minPolarAngle={0.22}
        maxPolarAngle={1.44}
        minDistance={2.8}
        maxDistance={11.5}
        target={DEFAULT_TARGET}
      />
    </>
  );
}
