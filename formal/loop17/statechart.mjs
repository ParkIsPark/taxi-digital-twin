// Bounded CommitPolicyTick self-composition, not a proof of C# behavior.
export const title = "Loop17 decision trace: OFF / ON (bounded)";

// TLC sequences can be arrays or objects with numeric keys. Integer keys in
// Object.values are visited in numeric order, including for nested sequences.
const sequence = value => {
  if (Array.isArray(value)) return value;
  if (value && typeof value === "object" &&
      Object.keys(value).every(key => /^[1-9]\d*$/.test(key))) {
    return Object.values(value);
  }
  return null;
};

const scalar = value => typeof value === "string"
  ? value.replace(/^"|"$/g, "") : value;

// Compare TLC values structurally without putting their contents in labels.
const equal = (a, b) => {
  if (a == null || b == null) return a === b;
  if (typeof a !== "object" || typeof b !== "object") {
    return String(scalar(a)) === String(scalar(b));
  }
  const as = sequence(a), bs = sequence(b);
  if (as || bs) {
    return !!as && !!bs && as.length === bs.length &&
      as.every((value, i) => equal(value, bs[i]));
  }
  const ak = Object.keys(a).sort(), bk = Object.keys(b).sort();
  return ak.length === bk.length && ak.every((key, i) =>
    key === bk[i] && equal(a[key], b[key]));
};

export function state(s) {
  const tick = Number(scalar(s.tick));
  if (tick === 0) return "ready";

  const inputs = sequence(s.inputs);
  const offDecisions = sequence(s.off?.decisions);
  const onDecisions = sequence(s.on?.decisions);
  const offExpected = sequence(s.off?.expected);
  const onExpected = sequence(s.on?.expected);
  const trace = sequence(s.traceOn);
  const snapshot = inputs?.[tick - 1];
  const scenario = scalar(snapshot?.scenario);
  const permission = scenario == null ? "permission unknown" :
    scenario === "queue" || scenario === "disabled" ? "blocked" : "allowed";

  const outcome = decisions => {
    const commits = sequence(decisions?.[tick - 1]);
    return commits ? (commits.length ? "start" : "no start") : "start unknown";
  };
  const offOutcome = outcome(offDecisions), onOutcome = outcome(onDecisions);
  const starts = offOutcome === onOutcome ? onOutcome :
    `OFF ${offOutcome}, ON ${onOutcome}`;
  const recorded = trace == null ? "record unknown" :
    trace.some(row => Number(scalar(row?.tick)) === tick) ? "recorded" : "not recorded";

  const marks = [];
  if (s.off?.bucket != null && s.on?.bucket != null &&
      !equal(s.off.bucket, s.on.bucket)) marks.push("trace writes state");
  if ((offDecisions && offExpected && !equal(offDecisions, offExpected)) ||
      (onDecisions && onExpected && !equal(onDecisions, onExpected))) {
    marks.push("ranking mismatch");
  }
  if (trace && trace.length < tick) marks.push("trace missing row");
  if ([offDecisions, onDecisions].some(decisions =>
    decisions?.some(entry => (sequence(entry)?.length ?? 0) > 1))) {
    marks.push("double start");
  }

  const milestone = tick === 1 ? "first tick" : tick === 2 ? "second tick" : `tick ${tick}`;
  return `${milestone} | ${permission}, ${starts} | ${recorded}` +
    (marks.length ? ` | ${marks.join(", ")}` : "");
}

// TLC may omit action labels; derive the short step from the state delta.
export function step(action, before, after) {
  if (!before || !after) return "";
  if (equal(before.tick, after.tick)) return "terminal stutter";
  return "shared snapshot processed";
}
