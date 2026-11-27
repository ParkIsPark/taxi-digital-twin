export const title = "Incentive profiles: one relocation decision per tick";

function show(value) {
  if (value == null) return "?";
  return typeof value === "object"
    ? JSON.stringify(value)
    : String(value).replace(/^"|"$/g, "");
}

function choice(value) {
  if (value == null) return "?";
  const match = show(value).match(/\b[12]\b/);
  return match ? `candidate ${match[0]}` : "none";
}

export function state({ profile, input, queued, phase, started }) {
  return `${show(profile)} | ${show(phase)} | queue: ${show(queued)} | start: ${choice(started)} | input: ${show(input)}`;
}

export function step(action, before, after) {
  const name = action.split(/[ (]/, 1)[0];
  if (name === "PolicyTick") return `Tick: ${choice(after.started)}`;
  if (name === "Finished") return "Decision complete";
  return name;
}
