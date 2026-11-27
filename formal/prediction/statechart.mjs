export const title = "발행 시점별 6개 예측 구간";

const fold = slot => slot < 7 ? "학습" : slot < 14 ? "검증" : "시험";

// TLC tuples may be arrays or one-based objects.
function tupleAt(tuple, index) {
  return Array.isArray(tuple) ? tuple[index - 1] : tuple?.[index];
}

function issueKind(issue) {
  if (issue + 5 > 20) return "자료 범위 초과";
  if (fold(issue) !== fold(issue + 5)) return "분할 경계 통과";
  return "같은 분할에 모두 포함";
}

function acceptedKind({ issue, targets }) {
  const slots = Array.from({ length: 6 }, (_, k) => tupleAt(targets, k + 1));
  // Check the actual output, not the mutation setting or action name.
  if (slots.some(slot => typeof slot === "number" && fold(slot) !== fold(issue))) {
    return "분할 경계를 넘은 예측 승인";
  }
  if (slots.some((slot, k) => slot !== issue + k || slot < 0 || slot > 20)) {
    return "잘못된 대상 구간 승인";
  }
  return "같은 분할의 예측 승인";
}

export function state(snapshot) {
  switch (snapshot.stage) {
    case "ready": return "발행 시점 선택 대기";
    case "chosen": return `발행 시점 선택: ${issueKind(snapshot.issue)}`;
    case "accepted": return acceptedKind(snapshot);
    case "rejected": return "예측 구간 거절";
    default: return "알 수 없는 단계";
  }
}

export function step(action, before, after) {
  const name = action.split(/[ (]/, 1)[0];
  if (name === "ChooseIssue") return `발행 시점 선택: ${issueKind(after.issue)}`;
  if (name === "AcceptIssue") {
    return acceptedKind(after) === "분할 경계를 넘은 예측 승인"
      ? "분할 경계를 넘는 구간을 실제로 승인"
      : acceptedKind(after) === "잘못된 대상 구간 승인"
        ? "잘못된 대상 구간을 실제로 승인"
        : "같은 분할의 6개 구간 승인";
  }
  if (name === "RejectIssue") return `${issueKind(before.issue)} 구간 거절`;
  if (name === "Finished") return "결정 상태 유지";
  return name;
}
