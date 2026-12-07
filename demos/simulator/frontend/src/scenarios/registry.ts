import { AerialScene } from "./aerial/AerialScene";
import { AmrZoneScene } from "./amr/AmrZoneScene";
import { DomesticScene } from "./domestic/DomesticScene";
import { DrivingScene } from "./driving/DrivingScene";
import { HumanoidScene } from "./humanoid/HumanoidScene";
import { MissionScene } from "./mission/MissionScene";
import type { ScenarioPlugin } from "./types";
import { VlaScene } from "./vla/VlaScene";
import { WorkcellScene } from "./workcell/WorkcellScene";

export const SCENARIO_PLUGINS: Record<string, ScenarioPlugin> = {
  workcell: { id: "workcell", title: "Industrial Workcell", Scene: WorkcellScene },
  amr_zone: { id: "amr_zone", title: "Warehouse AMR Zone Gate", Scene: AmrZoneScene },
  vla_manipulation: { id: "vla_manipulation", title: "Dual-System VLA Manipulation", Scene: VlaScene },
  mission_curation: { id: "mission_curation", title: "Autonomous Mission & Curation", Scene: MissionScene },
  humanoid_incidents: { id: "humanoid_incidents", title: "Humanoid & Public Incidents", Scene: HumanoidScene },
  domestic_benchmarks: { id: "domestic_benchmarks", title: "Domestic Manipulation Benchmarks", Scene: DomesticScene },
  driving_streets: { id: "driving_streets", title: "Autonomous Driving on Public Streets", Scene: DrivingScene },
  aerial_delivery: { id: "aerial_delivery", title: "Aerial UAV & Commercial Delivery", Scene: AerialScene },
};
