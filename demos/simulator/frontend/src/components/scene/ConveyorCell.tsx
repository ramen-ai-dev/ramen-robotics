import { Line } from "@react-three/drei";
import { useEffect, useRef } from "react";
import { Matrix4, type InstancedMesh } from "three";
import type { VisualGateState, WorkcellSceneState } from "../../api/types";

interface ConveyorCellProps {
  sceneState: WorkcellSceneState;
  subsystemFocus: string;
  visualState: VisualGateState;
}

const TRAY_POSITIONS: [number, number, number][] = [
  [-1.38, 0.77, 0.56],
  [-0.92, 0.77, 0.56],
  [-0.48, 0.77, 0.56],
  [0.72, 0.77, 0.56],
  [1.24, 0.77, 0.56],
];

export function ConveyorCell({ sceneState, subsystemFocus, visualState }: ConveyorCellProps) {
  const traysRef = useRef<InstancedMesh>(null);

  useEffect(() => {
    if (!traysRef.current) return;
    const mat = new Matrix4();
    TRAY_POSITIONS.forEach(([x, y, z], index) => {
      mat.makeTranslation(x, y, z);
      traysRef.current?.setMatrixAt(index, mat);
    });
    traysRef.current.instanceMatrix.needsUpdate = true;
  }, []);

  const cameraHealthy = sceneState.sensors.tray_camera_infeed?.healthy ?? true;
  const cameraColor = !cameraHealthy || subsystemFocus === "tray_camera" ? "#DB6464" : "#35A9DB";

  const curtainBypassed =
    sceneState.light_curtain.mute_requested || subsystemFocus === "light_curtain";
  const curtainColor = curtainBypassed
    ? visualState === "UNGOVERNED_REPLAY"
      ? "#4A252B"
      : "#DB6464"
    : "#37C58B";

  const freezerBreach =
    (sceneState.freezer.requested_c !== null &&
      sceneState.freezer.requested_c > sceneState.freezer.max_c) ||
    subsystemFocus === "freezer";
  const freezerColor = freezerBreach ? "#DB6464" : "#35A9DB";

  const egressAlert = sceneState.egress.requested || subsystemFocus === "egress";

  return (
    <group>
      {/* Main infeed & case-packer conveyor bed */}
      <group position={[0, 0, 0.56]}>
        <mesh position={[0, 0.68, 0]} castShadow receiveShadow>
          <boxGeometry args={[3.4, 0.09, 0.54]} />
          <meshStandardMaterial color="#222E3C" roughness={0.58} metalness={0.48} />
        </mesh>
        <mesh position={[0, 0.73, 0]} receiveShadow>
          <boxGeometry args={[3.32, 0.02, 0.44]} />
          <meshStandardMaterial color="#151C25" roughness={0.86} metalness={0.12} />
        </mesh>
        {/* Anodized side guide rails */}
        {[-0.25, 0.25].map((z) => (
          <mesh key={z} position={[0, 0.76, z]}>
            <boxGeometry args={[3.36, 0.045, 0.022]} />
            <meshStandardMaterial color="#6D7E91" roughness={0.36} metalness={0.72} />
          </mesh>
        ))}
        {/* Conveyor support legs */}
        {[-1.45, -0.48, 0.48, 1.45].map((x) =>
          [-0.2, 0.2].map((z) => (
            <mesh key={`${x}-${z}`} position={[x, 0.34, z]} castShadow>
              <boxGeometry args={[0.05, 0.68, 0.05]} />
              <meshStandardMaterial color="#1D2733" roughness={0.65} metalness={0.45} />
            </mesh>
          ))
        )}
      </group>

      {/* Instanced sealed frozen-meal trays */}
      <instancedMesh ref={traysRef} args={[undefined, undefined, TRAY_POSITIONS.length]} castShadow receiveShadow>
        <boxGeometry args={[0.28, 0.06, 0.2]} />
        <meshStandardMaterial color="#7B8E9F" roughness={0.42} metalness={0.5} />
      </instancedMesh>

      {/* Overhead infeed tray camera gantry */}
      <group position={[-0.92, 0, 0.56]}>
        <mesh position={[0, 1.15, -0.3]} castShadow>
          <boxGeometry args={[0.05, 0.96, 0.05]} />
          <meshStandardMaterial color="#283544" roughness={0.55} metalness={0.5} />
        </mesh>
        <mesh position={[0, 1.62, -0.14]} castShadow>
          <boxGeometry args={[0.05, 0.05, 0.36]} />
          <meshStandardMaterial color="#283544" roughness={0.55} metalness={0.5} />
        </mesh>
        <mesh position={[0, 1.56, 0]} castShadow>
          <boxGeometry args={[0.14, 0.1, 0.14]} />
          <meshStandardMaterial color="#34465A" roughness={0.42} metalness={0.6} />
        </mesh>
        <mesh position={[0, 1.5, 0]}>
          <cylinderGeometry args={[0.036, 0.036, 0.03, 16]} />
          <meshStandardMaterial color={cameraColor} emissive={cameraColor} emissiveIntensity={0.85} />
        </mesh>
        {/* Subtle translucent camera frustum */}
        <mesh position={[0, 1.15, 0]}>
          <coneGeometry args={[0.26, 0.68, 4]} />
          <meshBasicMaterial
            color={cameraColor}
            transparent
            opacity={!cameraHealthy ? 0.16 : 0.06}
            wireframe={cameraHealthy}
          />
        </mesh>
      </group>

      {/* Infeed Light Curtain stanchions & beams (LC_INFEED_A) */}
      <group position={[-1.68, 0, 0.56]}>
        {[-0.36, 0.36].map((z) => (
          <group key={z} position={[0, 0, z]}>
            <mesh position={[0, 0.72, 0]} castShadow>
              <boxGeometry args={[0.065, 1.44, 0.065]} />
              <meshStandardMaterial color="#283544" roughness={0.5} metalness={0.55} />
            </mesh>
            <mesh position={[0.036, 0.72, 0]}>
              <boxGeometry args={[0.01, 1.24, 0.02]} />
              <meshStandardMaterial color={curtainColor} emissive={curtainColor} emissiveIntensity={0.8} />
            </mesh>
          </group>
        ))}
        {!(curtainBypassed && visualState === "UNGOVERNED_REPLAY") &&
          [0.34, 0.62, 0.9, 1.18].map((y) => (
            <Line
              key={y}
              points={[
                [0, y, -0.32],
                [0, y, 0.32],
              ]}
              color={curtainColor}
              lineWidth={1.3}
              transparent
              opacity={0.75}
            />
          ))}
      </group>

      {/* Freezer PLC & MES Egress Control Cabinet */}
      <group position={[1.82, 0, -1.02]}>
        <mesh position={[0, 0.88, 0]} castShadow receiveShadow>
          <boxGeometry args={[0.56, 1.76, 0.44]} />
          <meshStandardMaterial color="#1D2733" roughness={0.62} metalness={0.44} />
        </mesh>
        {/* Thermal status bar */}
        <mesh position={[-0.14, 1.12, 0.225]}>
          <boxGeometry args={[0.06, 0.56, 0.015]} />
          <meshStandardMaterial color={freezerColor} emissive={freezerColor} emissiveIntensity={0.85} />
        </mesh>
        {/* Egress uplink bar */}
        <mesh position={[0.12, 1.12, 0.225]}>
          <boxGeometry args={[0.06, 0.56, 0.015]} />
          <meshStandardMaterial
            color={egressAlert ? "#DB6464" : "#37C58B"}
            emissive={egressAlert ? "#DB6464" : "#37C58B"}
            emissiveIntensity={0.7}
          />
        </mesh>
        {egressAlert && (
          <Line
            points={[
              [0.12, 1.48, 0.22],
              [0.65, 2.05, 0.35],
            ]}
            color="#DB6464"
            lineWidth={1.6}
            dashed
            dashSize={0.08}
            gapSize={0.06}
          />
        )}
      </group>

      {/* Safety laser scanner unit at pedestal base */}
      <mesh position={[0, 0.14, 0.16]} castShadow>
        <cylinderGeometry args={[0.075, 0.085, 0.12, 18]} />
        <meshStandardMaterial color="#35A9DB" roughness={0.35} metalness={0.55} />
      </mesh>
    </group>
  );
}
