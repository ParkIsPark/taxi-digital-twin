# 택시 디지털 트윈

Unity 6.3 HDRP로 만든 3×3 도시 교통 시뮬레이션과, 공개 교통 자료 및 GPS 호출 로그를 가공하는 Python 전처리 도구입니다.

## Unity 실행

1. [Codyssey 에셋 ZIP](https://download.codyssey.kr/Kakaomobility.zip)을 내려받습니다.
2. Unity 프로젝트를 열기 전에 저장소 루트에서 원본 ZIP을 지정해 에셋을 복원합니다. 이 작업에는 Python 3.10 이상이 필요합니다. 파일과 Unity GUID가 함께 복원됩니다.

   ```powershell
   py -3 scripts/import_course_assets.py Kakaomobility.zip
   ```

3. Unity Hub에서 `taxi-simulation` 폴더를 Unity **6000.3.27f1**로 엽니다.
4. `Assets/Scenes/TaxiDemandCity.unity`를 열고 **Play**를 누릅니다. 전체 지도와 **Follow taxi** 시점에서 호출과 도착 표시를 볼 수 있습니다.

제공 모델과 텍스처는 원본 배포 ZIP에서 복원합니다. 화면 구성, 차량 설정, CSV 위치는 [Unity 안내](taxi-simulation/README.md)에 있습니다.

## 데이터 전처리

| 실행 안내 | 결과 |
| --- | --- |
| [NYC TLC 기반 호출 확률](taxi-preprocessor/MODULE2.md) | 9개 지점·평일/주말별 호출량, 시각, 목적지, 인원 분포와 5분 피처 |
| [GPS 호출과 외부 데이터 결합](taxi-preprocessor/GPS_FEATURES.md) | 출발·도착 격자와 시간별 집계, 시차·이동평균, 기상·도로 속도·행사 특성 |
| [학습용 CSV 예제](taxi-preprocessor/module2_output/gps_example.csv) | 시연 GPS 호출에 공개 외부 자료를 결합한 432행 |

[작업 기록](WORK_LOG.md)에서 구현 단계, 검증과 모델링 범위를 확인할 수 있습니다.
