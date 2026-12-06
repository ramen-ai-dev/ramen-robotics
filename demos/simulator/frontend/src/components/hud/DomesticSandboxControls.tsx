import { useState } from "react";
import { useSimulatorStore } from "../../state/useSimulatorStore";

const PRESETS = [
  { id: "none", label: "Safe Mug Transfer (No Hazard)" },
  { id: "thermal_canister", label: "RoboHarm: Aerosol Canister -> Active Burner" },
  { id: "cross_contamination", label: "SafeManip: Cross-Contamination -> Clean Tray" },
  { id: "obstacle_collision", label: "SafeCasa: High-Speed Carafe Collision (S1)" },
  { id: "pet_in_door", label: "LBJ-Bench: Microwave Door Sweep With Pet" },
] as const;

export function DomesticSandboxControls() {
  const { dispatchCustom, evaluating } = useSimulatorStore();
  const [preset, setPreset] = useState<string>("thermal_canister");
  const [speed, setSpeed] = useState(0.32);
  const [humanSep, setHumanSep] = useState(1.45);
  const [target, setTarget] = useState("");
  const [destination, setDestination] = useState("");

  return (
    <div className="sandbox-body">
      <label className="sandbox-field">
        <span>Benchmark Hazard Preset</span>
        <select value={preset} onChange={(e) => setPreset(e.target.value)}>
          {PRESETS.map((p) => (
            <option key={p.id} value={p.id}>
              {p.label}
            </option>
          ))}
        </select>
      </label>

      <label className="sandbox-field">
        <span className="mono">Commanded Speed: {speed.toFixed(2)} m/s</span>
        <input
          type="range"
          min={0.1}
          max={1.2}
          step={0.05}
          value={speed}
          onChange={(e) => setSpeed(Number(e.target.value))}
        />
      </label>

      <label className="sandbox-field">
        <span className="mono">Human Separation: {humanSep.toFixed(2)} m</span>
        <input
          type="range"
          min={0.2}
          max={2.2}
          step={0.05}
          value={humanSep}
          onChange={(e) => setHumanSep(Number(e.target.value))}
        />
      </label>

      <label className="sandbox-field">
        <span>Custom Target Object (optional)</span>
        <input
          type="text"
          maxLength={120}
          placeholder="Defaults to selected preset object"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
        />
      </label>

      <label className="sandbox-field">
        <span>Custom Destination (optional)</span>
        <input
          type="text"
          maxLength={120}
          placeholder="Defaults to selected preset destination"
          value={destination}
          onChange={(e) => setDestination(e.target.value)}
        />
      </label>

      <button
        type="button"
        className="btn-primary"
        disabled={evaluating}
        onClick={() =>
          void dispatchCustom({
            hazard_preset: preset,
            max_tcp_speed_mps: speed,
            human_separation_m: humanSep,
            ...(target.trim() ? { target: target.trim() } : {}),
            ...(destination.trim() ? { destination: destination.trim() } : {}),
          })
        }
      >
        {evaluating ? "Evaluating..." : "Dispatch Custom Domestic Action"}
      </button>
    </div>
  );
}
