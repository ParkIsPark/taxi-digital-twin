export const title = "수요·공급 인센티브 결정";

const inputs = {
  NewestZero: "최신 자료 · 격차 0",
  NewestIntermediate: "최신 자료 · 격차 4",
  NewestCap: "최신 자료 · 격차 8",
  StaleSupply: "공급 시각이 오래됨",
  WrongPoint: "지역 지점 불일치",
  Incomplete: "6개 예측 구간 미완성",
  Shifted: "예측 대상 시각 이동",
};

function inputName(snapshot) {
  return inputs[snapshot.scenario] ?? "알 수 없는 입력";
}

function published(snapshot) {
  const m = snapshot.multiplier;
  // Label actual output and input, never just the mutant's configuration.
  if (snapshot.scenario === "StaleSupply") {
    return `오래된 공급 자료로 발행 · ${m / 10}배`;
  }
  if (["WrongPoint", "Incomplete", "Shifted"].includes(snapshot.scenario)) {
    return `준비되지 않은 입력 발행 · ${inputName(snapshot)}`;
  }
  if (typeof m !== "number") return "발행 배수 확인 불가";
  if (m < 10 || m > 15) return `범위 밖 배수 발행 · ${m / 10}배`;
  if (m === 10) return "정상 발행 · 1.0배";
  if (m === 15) return "정상 발행 · 상한 1.5배";
  return `정상 발행 · 중간 ${m / 10}배`;
}

export function state(vars) {
  switch (vars.stage) {
    case "initial": return "입력 선택 대기";
    case "chosen": return `입력 선택 · ${inputName(vars)}`;
    case "rejected": return `거절 · ${inputName(vars)}`;
    case "published": return published(vars);
    default: return "알 수 없는 단계";
  }
}

export function step(action, before, after) {
  const name = action.split(/[ (]/, 1)[0];
  switch (name) {
    case "ChooseInput": return `입력 선택 · ${inputName(after)}`;
    case "Publish":
    case "Resolve":
      return after.stage === "rejected"
        ? `거절 · ${inputName(before)}`
        : published(after);
    case "Reject": return `거절 · ${inputName(before)}`;
    case "Finished": return "결정 상태 유지";
    default: return name;
  }
}
