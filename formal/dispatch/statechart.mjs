const stages = {
  not_requested: "호출 전",
  requested: "배차 대기",
  assigned: "택시 배정",
  boarding: "승차 진행",
  picked_up: "승객 탑승",
  dropped_off: "하차 완료",
};

export const title = "배차 상태 (첫 번째 호출)";

export function state({ phase, active }) {
  const assignedTaxis = active.map((pair) => (Array.isArray(pair) ? pair[1] : pair[2]));
  if (new Set(assignedTaxis).size < assignedTaxis.length) return "한 택시에 두 호출 배정";
  return stages[phase[1]];
}

export function step(action, before, after) {
  const from = state(before);
  const to = state(after);
  if (from !== to && to === "한 택시에 두 호출 배정") return "운행 중인 택시에 다시 배정";
  if (from !== to && from === "한 택시에 두 호출 배정") return "하차로 중복 배정 해소";

  return {
    Request: "호출 접수",
    Assign: "택시 배정",
    ArriveAtPickup: "승차 지점 도착",
    Pickup: "승차 완료",
    Dropoff: "하차 후 빈 택시로 반환",
    Finished: "모든 운행 완료",
  }[action.split(/[ (]/, 1)[0]];
}
