// The chart describes an abstract admission gate, not measured policy effects.
export const title = "Loop15 matched-pair admission";

const show = value => {
  if (value == null) return "?";
  if (typeof value === "string") return value.replace(/^"|"$/g, "");
  return String(value);
};

export function state(s) {
  return `pair ${show(s.pair)} | OFF ${show(s.offStatus)}/${show(s.offGrid)}` +
    ` P3 ${show(s.policyStatus)}/${show(s.policyGrid)}` +
    ` | hash ${show(s.hashMatch)} settings ${show(s.settingsMatch)}` +
    ` starts ${show(s.offStarts)} | accepted ${show(s.accepted)}` +
    ` finished ${show(s.finished)}`;
}

// Infer a primitive transition from the state delta, so traces remain useful
// even when the TLC action label is unavailable or contains source locations.
export function step(action, before, after) {
  if (!before || !after) return "";
  const changed = key => show(before[key]) !== show(after[key]);
  if (changed("pair")) return `advance to pair ${show(after.pair)}`;
  if (changed("accepted") && show(after.accepted) === "true") return "accept";
  if (changed("finished")) return show(after.accepted) === "true" ? "finish" : "reject";
  if (changed("offGrid")) return "fill OFF grid";
  if (changed("policyGrid")) return "fill P3 grid";
  if (changed("offStatus")) return `OFF ${show(after.offStatus)}`;
  if (changed("policyStatus")) return `P3 ${show(after.policyStatus)}`;
  if (changed("hashMatch") || changed("settingsMatch")) return "compare metadata";
  return "stutter";
}
