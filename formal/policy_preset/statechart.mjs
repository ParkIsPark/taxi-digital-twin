export const title = "Policy preset switching";

function preset(value) {
  if (value === -1 || value === "-1") return "none";
  if (value === 0 || value === "0") return "OFF";
  if ([1, 2, 3, "1", "2", "3"].includes(value)) return `preset ${value}`;
  return "unknown";
}

function truth(value) {
  return value === true || value === "TRUE";
}

// This view reports the actual state, not whether the mutation is enabled.
export function state(snapshot) {
  const mode = truth(snapshot.interactive) ? "interactive" : "fixed";
  const active = preset(snapshot.active);
  const pending = preset(snapshot.pending);
  const decision = preset(snapshot.lastDecision);
  const move = truth(snapshot.moveStarted) ? `new move: ${preset(snapshot.repositionPreset)}` : "no new move";
  return `${mode} | active: ${active} | pending: ${pending} | last tick: ${decision} | ${move}`;
}

export function step(action, before, after) {
  const name = action.split(/[ (]/, 1)[0];
  if (name === "SelectPreset") {
    const selected = preset(after.pending);
    return before.active !== after.active
      ? `Select ${selected}; active changed before tick`
      : `Select ${selected}; wait for tick`;
  }
  if (name === "PolicyTick") {
    const chosen = preset(after.lastDecision);
    return truth(after.moveStarted)
      ? `Tick: apply ${chosen}, send to service, start move`
      : `Tick: apply ${chosen}, send to service, no new move`;
  }
  if (name === "Finished") return "Event bound reached";
  return name;
}
