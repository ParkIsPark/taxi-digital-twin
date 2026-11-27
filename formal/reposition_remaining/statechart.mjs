export const title = "Reposition remaining-demand gate";

function show(value) {
  if (value == null) return "?";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value).replace(/^"|"$/g, "");
}

function pair(value) {
  const match = show(value).match(/\b[12]\b/);
  return match ? `pair ${match[0]}` : "none";
}

export function state(snapshot) {
  const { phase, input, on, queued, started } = snapshot;
  return `${show(phase)} | started: ${pair(started)} | on: ${show(on)} | queued: ${show(queued)} | input: ${show(input)}`;
}

export function step(action, before, after) {
  const name = action.split(/[ (]/, 1)[0];
  if (name === "PolicyTick") {
    const started = pair(after.started);
    return started === "none" ? "Tick: no relocation" : `Tick: start ${started}`;
  }
  if (name === "Finished") return "Decision complete";
  return name;
}
