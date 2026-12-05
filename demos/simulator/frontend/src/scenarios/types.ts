import type { ComponentType } from "react";
import type { CaseDetail, VisualGateState } from "../api/types";

export interface ScenarioSceneProps {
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
