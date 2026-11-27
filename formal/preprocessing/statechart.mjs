const stages = {
  ready: "관측 대기",
  loaded: "현재 시간 관측 완료",
  published: "1시간 전 지연값 게시",
  done: "세 시간 처리 완료",
};

export const title = "셀별 시간 관측과 1시간 전 지연값";

// TLC tuples can be decoded as JavaScript arrays or one-based objects.
function tupleLength(tuple) {
  return Array.isArray(tuple) ? tuple.length : Object.keys(tuple).length;
}

function tupleAt(tuple, index) {
  return Array.isArray(tuple) ? tuple[index - 1] : tuple[index];
}

export function state({ stage, observed, history, lag, publishedFrom, hour }) {
  if (stage === "loaded") {
    return `${stages.loaded}: ${observed === 0 ? "관측 0" : observed === 1 ? "관측 1" : "잘못된 관측"}`;
  }
  if (stage === "published") {
    const length = tupleLength(history);
    const expected = length === 0 ? -1 : tupleAt(history, length);
    const invalid = publishedFrom >= hour || publishedFrom !== length || lag !== expected;
    const result = invalid ? "잘못된 지연값 또는 출처"
      : lag === -1 ? "이전 기록 없음"
      : lag === 0 ? "관측 0"
      : lag === 1 ? "관측 1"
      : "잘못된 지연값";
    return `${stages.published}: ${result}`;
  }
  return stages[stage] ?? "알 수 없는 단계";
}

export function step(action, before, after) {
  const name = action.split(/[ (]/, 1)[0];
  if (name === "LoadObserved") return `현재 시간 관측 ${after.observed} 기록`;
  if (name === "Publish") return after.publishedFrom >= after.hour
    ? "현재 시간 건수를 지연값에 사용"
    : "이전 기록에서 지연값 게시";
  return {
    Advance: "게시 후 현재 관측을 이력에 추가",
    Finished: "처리 완료 유지",
  }[name] ?? name;
}
