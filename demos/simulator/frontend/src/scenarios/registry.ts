import { AmrZoneScene } from "./amr/AmrZoneScene";
import { MissionScene } from "./mission/MissionScene";
import type { ScenarioPlugin } from "./types";
import { VlaScene } from "./vla/VlaScene";
import { WorkcellScene } from "./workcell/WorkcellScene";

export const SCENARIO_PLUGINS: Record<string, ScenarioPlugin> = {
  workcell: {
    id: "workcell",
    title: "Industrial Workcell",
    Scene: WorkcellScene,
  },
  amr_zone: {
    id: "amr_zone",
    title: "Warehouse AMR Zone Gate",
    Scene: AmrZoneScene,
  },
  vla_manipulation: {
    id: "vla_manipulation",
    title: "Dual-System VLA Manipulation",
    Scene: VlaScene,
  },
  mission_curation: {
    id: "mission_curation",
    title: "Autonomous Mission & Curation",
    Scene: MissionScene,
  },
};
