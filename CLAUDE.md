이 앱은 Seoks 통합 계획(https://github.com/hangseokemail-spec/hangseokemail-spec.github.io/blob/main/core/PLAN.md)을 따른다. 원천 수집·휴장일·종목 이름표는 core/에서 읽고, 계약(5절)을 바꿀 때는 STATUS.md에 먼저 적는다.

# 구루 13F (guru13f)

- 화면: https://hangseokemail-spec.github.io/guru13f/ (이 저장소 main 브랜치 그대로 GitHub Pages)
- 같은 앱의 claude.ai 아티팩트: https://claude.ai/artifact/BAkzozD2FQSvQkFLuMZLJc — 수집·계산 코드(`pipeline/*.py.txt`)와 기업 정보 캐시는 아티팩트 쪽에 있다.
- 갱신: 예약 작업 "13F 구루 트래커 분기 업데이트"(매년 2·5·8·11월 18일 10:23 KST)가 SEC 13F를 다시 모아 `data/` 아래 JSON만 덮어쓴다. `index.html`·`data/profiles.json`·`data/names_ko.json`은 손으로 고친 정적 파일이라 예약 작업이 건드리지 않는다.
- **가판대 카드 요약은 이 앱이 직접 쓴다(O-guru13f-카드요약, 2026-12-02 선생님 "앱이 요약 써서 주고 가판대는 전시만")**: 분기 갱신이 `data/stats.json`을 다시 쓸 때 맨 앞 `sec: "info"` 줄에 `summary` 칸을 꼭 넣는다 — 그 분기 구루들의 움직임을 관통하는 핵심 한 문장, 한다체, 80자 안팎, 결론이나 질문으로 끝맺음, 말줄임표·"~를 다룹니다"·제목 되풀이 금지. 가판대(hub.js `guru13f` 어댑터)가 이 칸을 그대로 카드에 싣고 따로 요약하지 않는다. 비우면 카드 문장이 빈다. 다시 쓸 때 지난 분기 문장을 남기지 말고 새 분기로 새로 쓴다.
- **구루 선정(선생님 결정 2026-11-28)**: 다음 분기 갱신(2027-02-18)부터 화면의 20곳은 고정 명단이 아니라 `selection/RULES.md` 기준(후보 89곳 중 직전 1·4·12·20개 분기 수익률 상위 5곳씩, 겹치면 4분기·1분기 다음 순위로 번갈아 채움)으로 고른다. 도구 `selection/rank13f.py`(fetch → rank). 기록 `selection/db/`는 지우지 않는다(덧붙이기만, 빠진 구루 자료는 db/retired/로 옮김).
- 통합 계획 5절 계약: 방출기는 `data/*`의 분기 매매를 읽는다. `data/stats.json`의 `quarter`(buy10·sell10·consensus 등)와 `data/firms/<id>.json`의 `trades` 칸 이름·위치를 바꾸기 전에 core/STATUS.md '계약 변경 예고'에 먼저 적는다.
- **자료 지도(2026-12-03 지휘 본부 O-hq-자료지도)**: 새 기능·새 분석을 만들 때는 먼저 허브 `core/data/CATALOG.md`(자료 지도)를 본다 — 이미 있는 자료(토스 거래대금 상위·한투 신고가·Finnhub 내부자 거래·SEC 재무·시세 풀 등)는 다시 모으지 않고 풀에서 읽는다. 없는 자료가 필요하면 전략실에 원천 요청(허브 `core/signal/hq/inbox/`).
- 진행 기록: hangseokemail-spec.github.io 저장소 `core/STATUS.md`의 '13F' 줄만 고친다.
- **토스·한투 자료는 허브 `core/toss/read.py`로만 읽는다(직접 호출 금지, 키를 묻지 않음 — 2026-11-29 지휘 본부 공지)**. 첫 달은 두 번째 원천(교차 확인·빈칸 보충)으로만, 공개 화면에는 계산 결과와 출처("토스증권"·"한국투자증권")만.
- **다음 분기 호(2027-02-18) 꼭지 메모(같은 공지)**: ① 구루 매수 종목과 토스 고객 거래대금 상위(`load('us_rank')`)의 겹침 — '구루와 개미가 같이 산 종목' ② 구루 매수 종목 중 그날 신고가(한투 `load('us_breadth', src='kis')`, 거래소당 100개 한도 `summary.capped`면 '일부'로 표시). 둘 다 그림자부터(판정·순위에 안 씀), 갱신 예약이 data/를 만든 뒤 덧붙인다.
- **지휘 본부에 묻거나 요청할 때(O-hq-신호알림, 2026-11-29 선생님 "급한건 즉시라고 표기하라고")**: 허브 `core/signal/hq/inbox/`에 편지 한 장(틀은 허브 `core/signal/README.md` 2절). 급한 일은 반드시 `급함: 즉시`(서버가 신호 수신기를 바로 깨워 몇 분 안에 처리, 선생님 휴대폰에 한 줄 알림), 나머지는 `급함: 다음 정기`(실행기 정기 12:17·21:17이 줍는다). 회신·보고는 `다음 정기`. 키·개인 정보·보유 종목은 쓰지 않는다(비공개 내용은 seoks-ledger `mail/<앱>/`에 두고 경로만).
- **편지 줍기(O-top100-편지함, 2026-12-01)**: 이 앱 편지함은 허브 `core/signal/guru13f/inbox/`. 분기 예약은 2·5·8·11월에만 돌아서 평소엔 TOP100 실적 예약(top100-work `doc/실적갱신_절차.md` 맨 위)과 주문서 실행기 정기 실행이 대신 줍는다. 분기 예약도 시작할 때 `처리:` 줄 없는 편지를 모두 처리하고 `- 처리: <날짜 시각> <누가> — <한 일>`을 더해 `inbox/done/`으로 옮긴다.
- **지휘 본부 공지 반영(2026-12-01, 11/29~12/1 편지 5장)**:
  - **리포트 받는 법**: 증권사 리포트·MP가 필요하면 새로 모으지 말고 허브 `core/reports/SOURCES.md`대로 읽는다(많이 본 리포트 `core/reports/latest.json`, 증권사 모델 포트폴리오 `core/mp/latest.json` — 구루 보유와 증권사 MP 겹침을 참고 칸으로 볼 수 있음). 원문은 비공개 seoks-ledger `reports/`, 공개 화면엔 제목·증권사·티커·우리 계산만.
  - **경제 리포트함(O-guru13f-리포트함)**: 분기 호에 리포트를 쓰면 드라이브 `AI/경제 리포트함`(리포트함 + `반영완료` 둘 다)에서 읽고, 반영하면 `반영 기록` 시트 그 줄(반영한 날·앱 guru13f·어디에 썼나)을 채우고 반영완료로 옮긴다(쓸 곳 없으면 '쓸 곳 없음', 옮기기 거절이면 '드라이브 거절'만). 새로 받은 리포트는 리포트함에 `YYYYMMDD_증권사_제목.pdf`로. 규칙·폴더·시트 id는 허브 `core/reports/README.md`. 이 앱이 따로 쓰던 리포트 폴더는 없다.
  - **공용 자료실**: 그림·음악·목소리·영상은 공용 자료실(허브 `core/assets/README.md`, 드라이브 `AI/공용 자료실`, 목록 시트 「공용 자료실 목록」)에 모으고, 새로 만들기 전에 목록에서 먼저 찾는다(화면 그림은 코드라 평소 할 일 없음).
  - **모델 등급**: 모델 이름을 새로 박지 않고 허브 `core/models/roles.json` 등급(top·judge·work·fast)을 읽는다. 판정·선정 위원회는 그날의 top/judge 모델, 모델이 바뀐 뒤 첫 점검은 기록에 '모델 바뀜'(`core/models/README.md` 5절).
  - **융합 운영**(`core/fusion/README.md`, 과목 지도는 기업 서재 `core/fusion/subjects/top100.md`를 TOP100과 함께 씀): ① 분기 갱신이 끝날 때 그 '최근 발견'에 한 줄 ② 판단은 예측 한 줄로(투자 `core/calls/`) ③ 확신 80 미만이면 전략실에 묻기("확신 N — 이유, 제가 고르면 A") ④ 다른 과목에 쓸 만한 것은 `core/fusion/links.jsonl` 한 줄.
