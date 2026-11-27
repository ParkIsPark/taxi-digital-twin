# Loop8 과제 대조 검증 계획

범위는 모듈 1–4와 `docs/ASSIGNMENT_SOURCE.md` §1·§2·§5·§7이다. 검증을 실행했으며 결과와 남은 판단은 [감사 문서](../../LOOP8_ASSIGNMENT_AUDIT.md)와 [검증 기록](../../VERIFICATION_LOG.md)의 루프 8에 기록했다. 실행자는 기존 소스와 설정을 보존하고 검증 산출물만 만든다. 구체적인 결함 때문에 수정이 꼭 필요하면 근거와 영향 범위를 감사 문서에 남기고 별도 승인 없이 제품 코드를 고치지 않는다. 이 계획의 명령은 저장소 루트의 Bash 기준이며 실행 로그와 중간 산출물은 `output/sdlc/loop8`에 둔다.

실제 실행은 Windows PowerShell에서 pstack·Java와 unittest를 사용했다.

- [ ] **범위와 독립 검토 준비**  
  원문 조항별로 필수, 선택, 권장 사항을 구분하고 증거 위치와 판정 기준을 적는다. §1의 네 모듈 시나리오와 §5의 기능, §7의 데이터 및 공간 인덱싱 제약을 각각 추적한다. §2의 저장소 구조와 산출물도 빠짐없이 대조한다. 원문을 바꾸지 않는다.  
  Pleum의 `claude-fable-5-2`와 `gpt-6.2-astra`에 각각 같은 독립 브리프를 보낸다. 두 요청 모두 다른 검토자의 결과를 넣지 않고 `docs/ASSIGNMENT_SOURCE.md`의 §1·§2·§5·§7을 직접 읽은 뒤 모듈별 증거, 미충족, 불확실성, 형식 모델과 구현의 차이를 원문 조항과 경로로 보고하도록 요청한다. 응답 전에 서로의 결과를 공유하지 않는다. 요청 시각, 모델, 원문 전달 방식, 응답 원본을 별도 파일에 보관한다. 이용할 수 없거나 응답이 없으면 그 사실을 기록하고 대체 결과를 만들지 않는다.

  ```bash
  mkdir -p output/sdlc/loop8/{formal,tests,unity,review,inventory}
  git status --short | tee output/sdlc/loop8/inventory/git-status-before.txt
  git rev-parse HEAD | tee output/sdlc/loop8/inventory/revision.txt
  sha256sum docs/ASSIGNMENT_SOURCE.md | tee output/sdlc/loop8/inventory/assignment.sha256
  rg --files -g '*.tla' -g '*.cfg' -g '*test*.py' -g '*Loop7*' -g '*loop7*' -g '*.csv' -g '*audit*' -g '*README*' -g '*REPORT*' -g '*.ipynb' \
    | sort | tee output/sdlc/loop8/inventory/files.txt
  ```

- [ ] **형식 모델 기준선과 결함 설정 실행**  
  `TaxiDispatch`, `GpsLag`, `ForecastWindow`, `CausalInputs`, `IncentivePolicy`, `LivePolicy`, `PresetSwitch` 각각의 TLA 모듈과 기존 normal 및 모든 fault 설정을 목록에서 찾아 원문과 함께 읽는다. 기존 설정마다 상수, 상태 공간 범위, 제한 조건, 검사 속성, fault 주입과 기대 위반 속성의 정확한 이름 및 그 근거를 실행 전에 기록한다. 모델별 normal 설정이 없거나 fault의 기대 속성을 특정할 수 없으면 미충족 또는 미확인으로 남긴다. 없는 설정이나 속성을 만들어 통과 처리하지 않는다.  
  `output/sdlc/loop8/formal/runs.tsv`를 실제 경로로 작성한다. 각 행은 탭으로 구분한 `고유이름`, 모델 절대경로, 설정 절대경로, `normal` 또는 `fault`, normal의 `-` 또는 fault의 기대 속성 이름 순서다. 기존 설정을 빠짐없이 포함하고 주석이나 헤더는 넣지 않는다. 아래에서 `TLA2TOOLS`는 실제 TLC jar의 절대경로로 지정한다.

  ```bash
  test -r "$TLA2TOOLS" && test -s output/sdlc/loop8/formal/runs.tsv
  while IFS="$(printf '\t')" read -r name model cfg kind property; do
    test -n "$name" && test -r "$model" && test -r "$cfg" || exit 1
    (
      cd "$(dirname "$model")" || exit 1
      java -cp "$TLA2TOOLS" tlc2.TLC -config "$cfg" "$(basename "$model")"
    ) > "output/sdlc/loop8/formal/$name.log" 2>&1
    rc=$?
    printf '%s\t%s\t%s\t%s\n' "$name" "$kind" "$property" "$rc" \
      >> output/sdlc/loop8/formal/exit-status.tsv
  done < output/sdlc/loop8/formal/runs.tsv
  ```

  재실행 전에는 기존 `exit-status.tsv`를 별도 보존하거나 지워 중복을 방지한다. normal은 탐색이 정상 완료되고 불변식 위반이 없어야 한다. fault는 해당 설정에서 사전에 지정한 이름의 속성이 실제 위반으로 보고되어야 한다. 임의의 오류나 다른 속성의 위반은 성공이 아니다. 로그와 종료 코드를 함께 확인하고 도구 오류, 시간 초과, 미완료 탐색은 미확인으로 기록한다. 각 모델에 대해 유한 상태와 시간·위치·입력·정책의 추상화, 빠진 환경 가정, 원문 요구, 실제 코드 및 실행 증거를 나란히 적고 formal drift를 명시한다. 유한 모델 통과를 소프트웨어 전체의 증명으로 취급하지 않는다.

- [ ] **필요한 실행과 산출물만 추가 확인**  
  목록과 기존 실행 안내를 읽어 관련 Python 테스트, Unity 실행 방식, 현재 Loop7 frozen CSV, parser와 audit 명령을 먼저 확인한다. 임의의 파일이나 옵션을 추측하지 않는다. 테스트 경로는 실제 확인한 파일로 채우고 원시 로그와 종료 코드를 보관한다. 공간 인덱싱과 시간·공휴일·결측·외부 데이터 결합, 과거 피처와 누출 방지, 시간순 train/validation/test 및 입력·미래 타깃, 6개 5분 구간 예측, 평가 지표, 수급 및 인센티브, CSV parser와 audit를 다루는 필요한 테스트만 고른다. 테스트가 없으면 없다고 기록한다.

  ```bash
  python -m pytest -q <확인한_관련_테스트_경로들> \
    > output/sdlc/loop8/tests/pytest.log 2>&1
  printf '%s\n' "$?" > output/sdlc/loop8/tests/pytest.exit
  sha256sum <확인한_Loop7_frozen_CSV> \
    | tee output/sdlc/loop8/unity/input-before.sha256
  ```

  실제 Unity의 현재 Loop7 장면과 frozen CSV로 ON과 OFF를 각각 실행한다. 기존 안내에서 확인한 실행 파일, 프로젝트·장면, 호출 입력, seed, 시간 범위와 정책 스위치를 명시한 명령을 `output/sdlc/loop8/unity/run-on.sh`와 `run-off.sh`에 각각 기록한다. 두 명령은 정책 스위치와 출력 경로만 다르게 하고 같은 호출 ID·순서·시간, 입력과 조건을 사용한다. 각 실행의 버전, 명령, 종료 코드, 원시 로그와 CSV를 서로 다른 디렉터리에 보관한다. 스크립트에 실제 실행 명령이 준비된 경우에만 다음을 실행한다.

  ```bash
  bash output/sdlc/loop8/unity/run-on.sh > output/sdlc/loop8/unity/on.log 2>&1
  printf '%s\n' "$?" > output/sdlc/loop8/unity/on.exit
  bash output/sdlc/loop8/unity/run-off.sh > output/sdlc/loop8/unity/off.log 2>&1
  printf '%s\n' "$?" > output/sdlc/loop8/unity/off.exit
  sha256sum <확인한_Loop7_frozen_CSV> \
    | tee output/sdlc/loop8/unity/input-after.sha256
  diff -u output/sdlc/loop8/unity/input-before.sha256 output/sdlc/loop8/unity/input-after.sha256
  ```

  실제 산출물을 기존 parser와 audit에 넣고 확인한 명령, 출력, 종료 코드, 입력 및 출력 경로를 보관한다. 호출 ID 집합과 건수 및 조건이 일치하는지 검증한 뒤에만 짝지어 대기 시간, 수요 집중 지역 이동, 차량 분포와 수급 변화를 비교한다. 결측·미완료 호출과 지표 정의 및 분모도 적는다. 입력 불일치나 Unity 실행 불가, parser 또는 audit 실패는 비교 불가로 남긴다. 테스트 fixture나 이전 실행을 현재 Unity 실행으로 대체하지 않는다.  
  §2 최소 구성은 실제 장면과 audit 출력 양쪽에서 3×3 블록, 탑승자 5명, 택시 3대, 일반 차량 4종 각 5대, 자율주행 차량 1대, 장애물 2개를 확인한다. 제공 Map·Object·Animation 사용, 이동과 호출 재현 및 전후 화면도 증거와 함께 확인한다. 데이터의 공개 또는 유사 생성 출처, 기간과 특성, 외부 데이터 결합, 시간순 분할, H3·Geohash 등 공간 인덱싱과 모델 학습·튜닝·지역 및 시간대별 평가를 대조한다. §2의 디렉터리, notebook, EDA와 예측 실제값 비교 시각화, 통합 보고서 및 README 실행 안내를 실제 파일과 내용으로 점검한다. 권장과 선택을 필수로 격상하지 않는다.

- [ ] **감사 결과와 verify-only 인계**  
  `docs/LOOP8_ASSIGNMENT_AUDIT.md`에 조항별 요구, 필수 여부, 코드·설정·실행·시각 증거의 경로와 해당 구간, 판정 및 미충족·미확인 사유를 기록한다. 형식 모델의 경계와 drift, 각 normal 및 fault 결과와 기대 속성, Unity 짝 비교 조건과 지표, asset 수, 두 독립 검토의 일치·차이 및 미응답을 포함한다. 측정하지 않은 효과는 주장하지 않는다. `VERIFICATION_LOG`에는 실제 위치를 확인해 명령, 환경과 버전, 시각, 종료 코드, 로그 경로, 입력 해시와 결과를 추가한다. 파일이 없거나 위치가 모호하면 새 위치를 임의로 정하지 말고 인계에 기록한다.  
  마지막으로 다음 명령의 결과를 보관하고 계획 외 소스 변경이 없는지 확인한다.

  ```bash
  sha256sum docs/ASSIGNMENT_SOURCE.md | tee output/sdlc/loop8/inventory/assignment-after.sha256
  diff -u output/sdlc/loop8/inventory/assignment.sha256 output/sdlc/loop8/inventory/assignment-after.sha256
  git status --short | tee output/sdlc/loop8/inventory/git-status-after.txt
  git diff --stat | tee output/sdlc/loop8/inventory/diff-stat.txt
  ```

  사용자 인계에는 검증만 수행했다는 범위, 실제 실행과 미실행, 통과·실패·미확인, 근거 경로, 남은 조치와 사용자 결정이 필요한 항목을 적는다. 유한 형식 모델과 제한된 실행 결과만으로 실제 서비스나 전체 소프트웨어의 정확성을 증명했다고 주장하지 않는다.
