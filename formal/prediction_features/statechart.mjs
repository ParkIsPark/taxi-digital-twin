export const title = "발행 시점의 인과적 입력 특성";

// TLC tuples may be arrays or one-based objects.
function tupleAt(tuple, index) {
  return Array.isArray(tuple) ? tuple[index - 1] : tuple?.[index];
}

function featureLabel(feature) {
  const kind = tupleAt(feature, 1);
  const offset = tupleAt(feature, 2);
  switch (kind) {
    case "recent": return `최근 ${offset}칸 전`;
    case "day": return `일간 지연, 대상 오프셋 ${offset}`;
    case "week": return `주간 지연, 대상 오프셋 ${offset}`;
    case "target": return `대상 오프셋 ${offset}`;
    default: return "특성 미선택";
  }
}

function assembledLabel(snapshot) {
  const feature = featureLabel(snapshot.feature);
  if (snapshot.status === "masked") {
    const reason = snapshot.source < 0 ? "음수 인덱스" : "누락 또는 범위 밖";
    return `${feature}: ${reason}를 읽지 않고 마스킹`;
  }
  if (snapshot.status === "observed" && snapshot.source >= snapshot.issue) {
    return `${feature}: 발행 시점 이후 수요를 읽음 (미래 누출)`;
  }
  if (snapshot.status === "observed") return `${feature}: 과거 수요 관측`;
  return `${feature}: 조립 결과 알 수 없음`;
}

export function state(snapshot) {
  switch (snapshot.stage) {
    case "ready": return "발행 시점 선택 대기";
    case "chosen": return `발행 ${snapshot.issue}: 대상 달력 정보 사용 가능`;
    case "assembled": return assembledLabel(snapshot);
    default: return "알 수 없는 단계";
  }
}

export function step(action, before, after) {
  const name = action.split(/[ (]/, 1)[0];
  switch (name) {
    case "ChooseIssue": return `발행 ${after.issue} 선택 및 달력 준비`;
    case "AssembleHistory": return assembledLabel(after);
    case "InjectFutureLag": return assembledLabel(after);
    case "Finished": return "입력 조립 완료 상태 유지";
    default: return name;
  }
}
