// Compact trace labels; the dashboard is a snapshot, not a live fleet view.
export const title = "Assignment effects";

const show = value => {
  if (typeof value === "string") return value.replace(/^"|"$/g, "");
  if (value == null) return "?";
  if (Array.isArray(value)) return value.map(show).join(",");
  if (typeof value === "object") return Object.values(value).map(show).join(",");
  return String(value);
};

export function state(s) {
  return `#${show(s.steps)} ${show(s.policy)} | ${show(s.status)} | loc ${show(s.location)} → ${show(s.destination)}`;
}

export function step(action, before, after) {
  if (!before || !after) return "";
  if (show(before.policy) !== show(after.policy)) return `toggle ${show(after.policy)}`;
  if (show(before.samples) !== show(after.samples)) return "sample";
  if (show(before.starts) !== show(after.starts)) return "start";
  if (show(before.arrivals) !== show(after.arrivals)) return "physical arrival";
  if (show(before.status) !== show(after.status)) {
    const previous = before.status;
    const current = after.status;
    if (previous && current && typeof previous === "object" && typeof current === "object") {
      for (const taxi of Object.keys(previous)) {
        const from = show(previous[taxi]);
        const to = show(current[taxi]);
        if (from === "Idle" && to === "Busy") return "pickup";
        if (from === "Busy" && to === "Idle") return "service complete";
      }
    }
    return `service ${show(previous)} → ${show(current)}`;
  }
  return "stutter";
}
