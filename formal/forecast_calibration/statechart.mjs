// Loop16 plan §§3–5: abstract label provenance, lock and heldout gate only.
export const title = "Loop16 forecast calibration admission";

const show = value => {
  if (value == null) return "?";
  if (typeof value === "string") return value.replace(/^"|"$/g, "");
  return String(value);
};

export function state(s) {
  return `phase ${show(s.phase)} | fit ${show(s.fitLabels)}` +
    ` select ${show(s.selectionLabels)}:${show(s.selected)}` +
    ` | lock ${show(s.lockedCandidate)}@${show(s.lockHash)}` +
    ` #${show(s.lockCount)} first ${show(s.firstCandidate)}@${show(s.firstHash)}` +
    ` | test ${show(s.testRead)}:${show(s.testResult)}` +
    ` | unity ${show(s.unityEntered)}`;
}

// Infer primitive actions from deltas; TLC labels may be absent or source-located.
export function step(action, before, after) {
  if (!before || !after) return "";
  const changed = key => show(before[key]) !== show(after[key]);
  if (changed("lockCount")) return Number(show(after.lockCount)) > 1 ? "re-lock" : "lock";
  if (changed("testRead")) return `read heldout: ${show(after.testResult)}`;
  if (changed("unityEntered")) return "enter Unity";
  if (changed("fitLabels")) return `fit: ${show(after.fitLabels)}`;
  if (changed("selectionLabels")) return `select: ${show(after.selected)}`;
  if (changed("phase") && show(after.phase) === "Done") return "finish";
  return "stutter";
}
