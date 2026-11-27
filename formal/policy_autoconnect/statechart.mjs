// Presentation only. Invariant failures come from TLC's witness, not these labels.
export const title = "Policy Autoconnect";

const NONE = 2;
const number = (snapshot, key) => Number(snapshot[key]);
const phase = (snapshot) => String(snapshot.phase).replace(/^"|"$/g, "");
const preset = (value) => ["OFF", "P1", "—"][Number(value)] ?? "?";

// Collapse concrete generations, clocks and presets into seven lifecycle states.
export function state(snapshot) {
  const current = phase(snapshot);
  if (current !== "Ready") return current;
  if (number(snapshot, "inFlight") !== NONE) return "Ready · awaiting result";
  if (number(snapshot, "pending") !== NONE) return "Ready · selection pending";
  return "Ready · idle";
}

export function step(action, before, after) {
  const from = phase(before);
  const to = phase(after);
  const value = (key) => number(after, key);
  const changed = (key) => number(before, key) !== value(key);

  // Use the concrete snapshots, not their groups: a capture or selection can
  // change the run without changing its lifecycle label.
  if (to === "Starting" && changed("generation")) return `Play ${value("generation")}`;
  if (from === "Starting" && to === "Ready") {
    const owner = value("readyGeneration");
    return owner === value("generation")
      ? `PortReady · Play ${owner}`
      : `Accept stale PortReady · Play ${owner} → ${value("generation")}`;
  }
  if (from !== to && to === "Stopped") return "Stop";
  if (from !== to && to === "Fault") {
    return from === "Starting" ? "StartupFail" : "Reject result · freeze run";
  }
  if (from === "Ready" && to === "Ready") {
    if (changed("tick")) return `BoundaryTick · capture ${preset(value("inFlight"))}`;
    if (changed("committedTick")) return `Confirm · ${preset(value("confirmed"))}`;
    if (changed("steps")) {
      if (changed("active")) return `Select ${preset(value("active"))} · apply early`;
      return value("pending") === NONE
        ? `Select active ${preset(value("active"))} · clear pending`
        : `Select ${preset(value("pending"))} · queue`;
    }
  }

  // A grouped self-edge need not be a stutter. Here the concrete updates
  // have already been checked; only name an ignored input if TLC named it.
  const name = String(action?.name ?? action?.label ?? action ?? "");
  if (from === "Starting" && to === "Starting" && /\bPortReady\b/.test(name)) {
    return "Ignore stale PortReady";
  }
  if (from === "Ready" && to === "Ready" && /\b(?:Receive|BoundaryResult)\b/.test(name)) {
    return "Ignore obsolete result";
  }
  return "No change";
}
