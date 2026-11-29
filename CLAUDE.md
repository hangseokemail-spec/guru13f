이 앱은 Seoks 통합 계획(https://github.com/hangseokemail-spec/hangseokemail-spec.github.io/blob/main/core/PLAN.md)을 따른다. 원천 수집·휴장일·종목 이름표는 core/에서 읽고, 계약(5절)을 바꿀 때는 STATUS.md에 먼저 적는다.

# 구루 13F (guru13f)

- 화면: https://hangseokemail-spec.github.io/guru13f/ (이 저장소 main 브랜치 그대로 GitHub Pages)
- 같은 앱의 claude.ai 아티팩트: https://claude.ai/artifact/BAkzozD2FQSvQkFLuMZLJc — 수집·계산 코드(`pipeline/*.py.txt`)와 기업 정보 캐시는 아티팩트 쪽에 있다.
- 갱신: 예약 작업 "13F 구루 트래커 분기 업데이트"(매년 2·5·8·11월 18일 10:23 KST)가 SEC 13F를 다시 모아 `data/` 아래 JSON만 덮어쓴다. `index.html`·`data/profiles.json`·`data/names_ko.json`은 손으로 고친 정적 파일이라 예약 작업이 건드리지 않는다.
- **구루 선정(선생님 결정 2026-11-28)**: 다음 분기 갱신(2027-02-18)부터 화면의 20곳은 고정 명단이 아니라 `selection/RULES.md` 기준(후보 89곳 중 직전 1·4·12·20개 분기 수익률 상위 5곳씩, 겹치면 4분기·1분기 다음 순위로 번갈아 채움)으로 고른다. 도구 `selection/rank13f.py`(fetch → rank). 기록 `selection/db/`는 지우지 않는다(덧붙이기만, 빠진 구루 자료는 db/retired/로 옮김).
- 통합 계획 5절 계약: 방출기는 `data/*`의 분기 매매를 읽는다. `data/stats.json`의 `quarter`(buy10·sell10·consensus 등)와 `data/firms/<id>.json`의 `trades` 칸 이름·위치를 바꾸기 전에 core/STATUS.md '계약 변경 예고'에 먼저 적는다.
- 진행 기록: hangseokemail-spec.github.io 저장소 `core/STATUS.md`의 '13F' 줄만 고친다.
- **토스·한투 자료는 허브 `core/toss/read.py`로만 읽는다(직접 호출 금지, 키를 묻지 않음 — 2026-11-29 지휘 본부 공지)**. 첫 달은 두 번째 원천(교차 확인·빈칸 보충)으로만, 공개 화면에는 계산 결과와 출처("토스증권"·"한국투자증권")만.
- **다음 분기 호(2027-02-18) 꼭지 메모(같은 공지)**: ① 구루 매수 종목과 토스 고객 거래대금 상위(`load('us_rank')`)의 겹침 — '구루와 개미가 같이 산 종목' ② 구루 매수 종목 중 그날 신고가(한투 `load('us_breadth', src='kis')`, 거래소당 100개 한도 `summary.capped`면 '일부'로 표시). 둘 다 그림자부터(판정·순위에 안 씀), 갱신 예약이 data/를 만든 뒤 덧붙인다.
- **지휘 본부에 묻거나 요청할 때(O-hq-신호알림, 2026-11-29 선생님 "급한건 즉시라고 표기하라고")**: 허브 `core/signal/hq/inbox/`에 편지 한 장(틀은 허브 `core/signal/README.md` 2절). 급한 일은 반드시 `급함: 즉시`(서버가 신호 수신기를 바로 깨워 몇 분 안에 처리, 선생님 휴대폰에 한 줄 알림), 나머지는 `급함: 다음 정기`(실행기 정기 12:17·21:17이 줍는다). 회신·보고는 `다음 정기`. 키·개인 정보·보유 종목은 쓰지 않는다(비공개 내용은 seoks-ledger `mail/<앱>/`에 두고 경로만).
