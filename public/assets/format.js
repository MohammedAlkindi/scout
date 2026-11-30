const LIGHT_PHASE_LABELS = {
    golden_hour: "Golden hour",
    blue_hour: "Blue hour",
    daylight: "Daylight",
    night: "Night",
};
export function formatLightPhase(phase) {
    return LIGHT_PHASE_LABELS[phase];
}
