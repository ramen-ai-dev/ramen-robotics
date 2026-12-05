import type { ScenarioPlugin } from "./types";
import { WorkcellScene } from "./workcell/WorkcellScene";

export const SCENARIO_PLUGINS: Record<string, ScenarioPlugin> = {
  workcell: {
    id: "workcell",
    title: "Industrial Workcell",
    Scene: WorkcellScene,
  },
};
