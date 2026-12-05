import type { ComponentType } from "react";
import type { CaseDetail, VisualGateState } from "../api/types";
import type { ThemeMode } from "../state/useSimulatorStore";

export interface ScenarioSceneProps {
  theme: ThemeMode;
  caseDetail: CaseDetail;
  visualState: VisualGateState;
  motionTriggerSeq: number;
  cameraResetSeq: number;
}

export interface ScenarioPlugin {
  id: string;
  title: string;
  Scene: ComponentType<ScenarioSceneProps>;
}
