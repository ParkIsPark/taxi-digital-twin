// Logical milestones of the bounded model, not production execution.
export const title = "Loop19: sample join and policy lock (bounded)";

const scalar = value => typeof value === "string"
  ? value.replace(/^"|"$/g, "") : value;
const truth = value => value === true || scalar(value) === "TRUE";

export function state(s) {
  const phase = scalar(s.phase);
  if (phase === "Start") return "ready";
  if (phase === "Snapshot") return "snapshot captured";
  if (phase === "Joined") {
    const snapshot = s.snapshot || {};
    const exact = scalar(s.externalValue) === "Exact";
    const unsafe = exact && (scalar(snapshot.availability) !== "PastKnown" ||
                             scalar(snapshot.key) !== "Closed");
    const permit = truth(s.permitFeature);
    if (unsafe && permit) return "joined | multiple leaks";
    if (unsafe) return "joined | causal leak";
    if (permit) return "joined | permit leak";
    return exact ? "joined | exact past" : "joined | missing";
  }
  if (phase === "Calibrated") return "calibration complete";
  if (phase === "Locked") return "finalist pinned";
  if (phase === "Evaluated") {
    return Number(scalar(s.lockCount)) === 1 && truth(s.calibrationDone)
      ? "holdout after lock" : "holdout before lock";
  }
  return "unknown phase";
}

// Derive concise steps from phase changes; TLC action text may be omitted.
export function step(action, before, after) {
  if (!before || !after) return "";
  const from = scalar(before.phase), to = scalar(after.phase);
  if (from === to) return "stutter";
  if (to === "Snapshot") return "classify snapshot";
  if (to === "Joined") return "join exact key; separate outcome";
  if (to === "Calibrated") return "complete calibration";
  if (to === "Locked") return "pin one finalist";
  if (to === "Evaluated") return "read holdout";
  return "transition";
}
