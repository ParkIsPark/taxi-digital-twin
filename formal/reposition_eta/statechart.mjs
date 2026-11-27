export const title = "Reposition ETA gate";

function pair(value) {
  const match = String(value ?? "").match(/\b[12]\b/);
  return match ? `pair ${match[0]}` : "none";
}

export function state(snapshot) {
  const phase = String(snapshot.phase).replace(/^"|"$/g, "");
  return `${phase} | started: ${pair(snapshot.started)} | assigned: ${pair(snapshot.assigned)}`;
}

export function step(action, before, after) {
  const name = action.split(/[ (]/, 1)[0];
  if (name === "PolicyTick") {
    const started = pair(after.started);
    return started === "none" ? "Tick: no relocation" : `Tick: start ${started}`;
  }
  if (name === "NextAssignment") return `Assign: ${pair(after.assigned)}`;
  if (name === "Finished") return "Decision complete";
  return name;
}
