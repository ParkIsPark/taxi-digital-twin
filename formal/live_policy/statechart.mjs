// Project concrete model states onto a small set of policy outcomes.
export const title = "Live policy";

const completedTick = 1;
const decisionTick = 2;

function current(supply, response) {
  return supply === decisionTick && response === decisionTick;
}

export function state(vars) {
  switch (vars?.stage) {
    case "choose":
      return "Choose inputs";
    case "forecast":
      return "Inputs selected";
    case "resolve":
      return vars.forecastBucket === completedTick
        ? "Forecast ready: completed"
        : "Forecast ready: incomplete";
    case "done":
      if (vars.rejected) return "Input rejected";
      if (!current(vars.incentiveSupplyTick, vars.incentiveResponseTick)) {
        return vars.incentiveIssued ? "Stale response accepted" : "Stale response declined";
      }
      if (vars.relocated) {
        return vars.relocationTaxi === "idle" ? "Idle taxi repositioned" : "Busy taxi repositioned";
      }
      return "Current response: no repositioning";
    default:
      return "Unknown state";
  }
}

// Select one scenario per edge rather than displaying concrete action values.
// The no-reposition state groups gates; edge labels retain the reason.
export function step(action, before, after) {
  if (before?.stage === "choose" && after?.stage === "forecast") return "Choose inputs";
  if (before?.stage === "forecast" && after?.stage === "resolve") {
    return after.forecastBucket === completedTick ? "Build completed forecast" : "Build incomplete forecast";
  }
  if (before?.stage === "forecast" && after?.stage === "done") return "Reject incomplete input";
  if (before?.stage === "resolve" && after?.stage === "done") {
    if (!current(after.incentiveSupplyTick, after.incentiveResponseTick)) {
      return after.incentiveIssued ? "Accept stale response" : "Decline stale response";
    }
    if (after.relocated) {
      return after.relocationTaxi === "idle" ? "Reposition idle taxi" : "Reposition busy taxi";
    }
    if (after.relocationQueue) return "Passenger waiting";
    if (after.relocationMode === "baseline") return "Baseline mode";
    return "Busy taxi stays put";
  }
  if (before?.stage === "done" && after?.stage === "done") return "Stay done";
  return "Transition";
}
