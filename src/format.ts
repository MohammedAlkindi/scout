import type { LightPhase } from "./types.js";

const LIGHT_PHASE_LABELS: Record<LightPhase, string> = {
  golden_hour: "Golden hour",
  blue_hour: "Blue hour",
  daylight: "Daylight",
  night: "Night",
};

export function formatLightPhase(phase: LightPhase): string {
  return LIGHT_PHASE_LABELS[phase];
}
