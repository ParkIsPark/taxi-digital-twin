# 택시 3D 시뮬레이션

새로 내려받은 프로젝트는 Unity를 열기 전에 [원본 에셋 복원 절차](../README.md#unity-실행)를 먼저 실행합니다. 제공 프리팹을 수정해 공유할 때는 Unity의 Prefab Variant나 새 프로필을 만들어 `Assets/TaxiCityMaterials` 또는 Git에서 추적하는 새 폴더에 저장합니다.

1. Unity Hub에 이 폴더를 추가하고 Unity **6000.3.27f1**로 엽니다.
2. Project 창에서 `Assets/Scenes/TaxiDemandCity.unity`를 열고 **Play**를 누릅니다.
3. Game 뷰에서 A1–C3 지점별 대기 호출, 전체 대기열, 완료 건수를 확인합니다. **Follow taxi**는 최근 배정된 택시를 따라가고 **City overview**는 9개 지점을 한 화면에 표시합니다.

## 씬 두 가지

- `TaxiDemandCity`는 CSV에서 읽은 확률로 승객을 생성합니다. 호출 순서대로 승차 지점까지 주행할 경로가 가장 짧은 빈 택시를 배정합니다. 택시 위에는 승차 전 `Pickup` 지점, 승차 후 `Drop-off` 지점이 표시됩니다.
- `TaxiCity`는 택시 한 대가 호출을 받아 승객을 태우고 내려주는 고정 시나리오입니다. `Route Waypoints`에서 경로를 수정할 수 있고 **Replay trip**으로 다시 재생합니다.

도로·택시·트럭·SUV와 조명 프로필의 Bloom은 Codyssey 제공 에셋입니다. 배경에는 일반 차량 4종 각 5대, 자율주행 시연 차량 1대, 장애 차량 2대가 있습니다. 택시와 배경 차량은 지도에 맞춘 우측 차로를 사용하고, 교차로와 정차 구간에서 감속합니다. 같은 방향의 앞차와 간격을 유지하고 차량이 교차로를 통과할 때까지 다음 차가 진입 전에 멈춥니다. 택시는 연석에서 출발하기 전에 같은 차로의 접근 차량을 보냅니다. 제공 차량의 애니메이션 재생 속도는 주행 속도에 맞춥니다.

## 확률과 실행 기록

Play 전에 `Demand Simulation` 오브젝트의 Inspector에서 `Seed`, `Weekend`, `Sample Fraction`, 시간 배율과 택시 속도를 조정합니다. 기본 시나리오는 평일 07:00부터 22:00까지 호출을 생성합니다. 대기 중인 운행까지 처리하면 시계가 멈춥니다. 동일한 CSV와 설정, 시드를 사용하면 동일한 호출 목록을 얻습니다.

| 파일 | 역할 |
| --- | --- |
| `Assets/DemandData/city_points.csv` | A1–C3에 대응하는 NYC TLC 구역, 차로 위치, 실제 씬의 대기 위치 |
| `Assets/DemandData/point_distributions.csv` | 지점 및 평일·주말별 일간 호출 건수, 호출 시각, 목적지, 승객 수의 확률 |
| `Assets/DemandData/point_statistics.csv` | 원천 관측 건수, 일간·5분 호출량의 왜도와 초과첨도 |

호출 시각은 관측 30분 구간 비중을 가중치로 사용한 가우시안 혼합에서 뽑습니다. 각 가우시안의 평균은 구간 가운데, 표준편차는 18분이며 자정 경계에서 하루를 순환합니다. 일간 호출량은 관측 일별 건수 가운데 하나를 뽑고, 그만큼 독립적으로 `Sample Fraction` 확률을 적용합니다. 목적지는 같은 지점의 하차도 포함하며, 승객 수는 옐로 택시의 관측 인원 분포에서 뽑습니다. NYC 구역과 3D 위치 간 대응은 시연용입니다. 같은 블록 안에서도 승차와 하차 위치를 구분하며 택시별 정차 간격을 둡니다.

실행마다 Unity의 `Application.persistentDataPath`에 `taxi-events-*.csv`가 생성됩니다. Console에 표시되는 경로를 열면 요청·배정·승차·하차 시각과 출발지·목적지·승객 수를 볼 수 있습니다. 전처리 재현 방법은 [데이터 안내](../taxi-preprocessor/MODULE2.md)를 참고하세요.
