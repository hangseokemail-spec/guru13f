"""13F 구루 트래커 설정: 추적할 30개 운용사(selection 최신 판)와 기간."""

UA = {"User-Agent": "13F guru tracker research contact@example.com"}

# 분석(표시) 기간: 최근 13개 분기 (변화량 12개 = 3년)
DISPLAY_QUARTERS = 13
# 보유기간 계산용 수집 기간 (5년 + 1분기)
HISTORY_QUARTERS = 21

# style: 가치 / 성장 / 퀀트 / 매크로 / 행동·역발상 / 연기금
# short: 좁은 화면용 짧은 이름 (4글자 안팎)
# 2026-12-08 석스님 "20개 아니라 30개" — 화면 구루 = selection 최신 판(db/history.jsonl 마지막 줄)의 30곳.
# 이름·성향·CIK 예외는 아래 META(기존 20곳 + 새로 든 곳). selection이 META에 없는 곳을 고르면
# candidates.json의 ko·name·person·style로 채우고, 그것도 없으면 id를 그대로 쓴다(분기 갱신 때 META에 한 줄 더할 것).
import json as _json, os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_SEL = _os.path.join(_HERE, "..", "selection")

META = {
    # ---- 옛 20곳(빠진 곳도 기록용으로 남김)
    "berkshire": dict(short="버크셔", name="Berkshire Hathaway", ko="버크셔 해서웨이", person="워런 버핏", style="가치"),
    "himalaya": dict(short="히말라야", name="Himalaya Capital", ko="히말라야 캐피탈", person="리 루", style="가치"),
    "dorsey": dict(short="도시", name="Dorsey Asset Management", ko="도시 애셋", person="팻 도시", style="가치"),
    "baupost": dict(short="바우포스트", name="Baupost Group", ko="바우포스트", person="세스 클라만", style="가치"),
    "baillie": dict(short="베일리", name="Baillie Gifford", ko="베일리 기포드", person="장기 성장투자", style="성장"),
    "tiger": dict(short="타이거", name="Tiger Global", ko="타이거 글로벌", person="체이스 콜먼", style="성장"),
    "coatue": dict(short="코투", name="Coatue Management", ko="코투", person="필립 라퐁", style="성장"),
    "fisher": dict(short="피셔", name="Fisher Asset Management", ko="피셔 애셋", person="켄 피셔", style="성장"),
    "renaissance": dict(short="르네상스", name="Renaissance Technologies", ko="르네상스", person="퀀트 (짐 사이먼스 창업)", style="퀀트"),
    "aqr": dict(short="AQR", name="AQR Capital", ko="AQR", person="클리프 애스니스", style="퀀트"),
    "man": dict(short="맨", name="Man Group", ko="맨 그룹", person="상장 최대 헤지펀드", style="퀀트"),
    "duquesne": dict(short="듀케인", name="Duquesne Family Office", ko="듀케인", person="스탠리 드러켄밀러", style="매크로"),
    "bridgewater": dict(short="브리지워터", name="Bridgewater Associates", ko="브리지워터", person="레이 달리오 창업", style="매크로"),
    "soros": dict(short="소로스", name="Soros Fund Management", ko="소로스 펀드", person="조지 소로스", style="매크로"),
    # Pershing: 2026-06-30분부터 새 법인 PERSHING SQUARE INC.
    "pershing": dict(short="퍼싱", name="Pershing Square", ko="퍼싱스퀘어", person="빌 애크먼", style="행동·역발상",
                     ciks=[(1336528, None, "2026-03-31"), (2026053, "2026-06-30", None)],
                     exclude_issuers=["PERSHING SQUARE"]),  # 자사(운용사) 지분은 포트폴리오에서 제외
    "thirdpoint": dict(short="서드포인트", name="Third Point", ko="서드포인트", person="댄 롭", style="행동·역발상"),
    # Oaktree: 2026-09-30분부터 Brookfield Corp 보고서 안에 포함 (otherManager로 분리)
    "oaktree": dict(short="오크트리", name="Oaktree Capital", ko="오크트리", person="하워드 막스", style="행동·역발상",
                    ciks=[(949509, None, "2026-06-30"), (1001085, "2026-09-30", None)], via_other_manager="OAKTREE"),
    "appaloosa": dict(short="아팔루사", name="Appaloosa", ko="아팔루사", person="데이비드 테퍼", style="행동·역발상"),
    "nps": dict(short="국민연금", name="National Pension Service", ko="국민연금", person="연기금 (기준선)", style="연기금"),
    "cppib": dict(short="캐나다연금", name="CPP Investments", ko="캐나다 연금", person="연기금 (기준선)", style="연기금"),
    # ---- 2026-12-08 30곳 판에서 새로 든 곳
    "elliott": dict(short="엘리엇", name="Elliott Investment Management", ko="엘리엇", person="폴 싱어", style="행동·역발상",
                    ciks=[(1048445, None, "2020-09-30"), (1791786, "2020-12-31", None)]),
    "paulson": dict(short="폴슨", name="Paulson & Co.", ko="폴슨 앤 코", person="존 폴슨", style="가치"),
    "hh": dict(short="H&H", name="H&H International Investment", ko="H&H 인터내셔널", person="돤융핑", style="가치"),
    "pabrai": dict(short="파브라이", name="Dalal Street (Pabrai)", ko="파브라이 펀드", person="모니시 파브라이", style="가치"),
    "glenview": dict(short="글렌뷰", name="Glenview Capital", ko="글렌뷰 캐피탈", person="래리 로빈스", style="가치"),
    "yacktman": dict(short="야크트먼", name="Yacktman Asset Management", ko="야크트먼", person="스티븐 야크트먼", style="가치"),
    "altarock": dict(short="알타록", name="AltaRock Partners", ko="알타록", person="마크 매슬로", style="가치"),
    "valueact": dict(short="밸류액트", name="ValueAct Capital", ko="밸류액트", person="메이슨 모핏", style="행동·역발상"),
    "whalerock": dict(short="웨일록", name="Whale Rock Capital", ko="웨일 록", person="알렉스 사카리아스", style="성장"),
    "primecap": dict(short="프라임캡", name="PRIMECAP Management", ko="프라임캡", person="공동 운용팀", style="성장"),
    "lightstreet": dict(short="라이트스트리트", name="Light Street Capital", ko="라이트 스트리트", person="글렌 캐처", style="성장"),
    "kahn": dict(short="칸", name="Kahn Brothers", ko="칸 브러더스", person="칸 가문 (어빙 칸 창업)", style="가치"),
    "maverick": dict(short="매버릭", name="Maverick Capital", ko="매버릭 캐피탈", person="리 에인슬리", style="성장"),
    "fairfax": dict(short="페어팩스", name="Fairfax Financial", ko="페어팩스", person="프렘 왓사", style="가치"),
    "cas": dict(short="CAS", name="CAS Investment Partners", ko="CAS 인베스트먼트", person="클리퍼드 소신", style="가치"),
    "ark": dict(short="아크", name="ARK Investment", ko="아크 인베스트", person="캐시 우드", style="성장"),
    "bravewarrior": dict(short="브레이브", name="Brave Warrior Advisors", ko="브레이브 워리어", person="글렌 그린버그", style="가치"),
    "semper": dict(short="셈퍼", name="Semper Augustus", ko="셈퍼 오거스터스", person="크리스 블룸스트란", style="가치"),
    "fairholme": dict(short="페어홈", name="Fairholme Capital", ko="페어홈", person="브루스 버코위츠", style="가치"),
    "firsteagle": dict(short="퍼스트이글", name="First Eagle Investment", ko="퍼스트 이글", person="글로벌 가치 운용", style="가치"),
    "oakmark": dict(short="오크마크", name="Harris Associates (Oakmark)", ko="오크마크", person="빌 나이그렌", style="가치"),
    "point72": dict(short="포인트72", name="Point72 Asset Management", ko="포인트72", person="스티브 코언", style="퀀트"),
    "polen": dict(short="폴렌", name="Polen Capital", ko="폴렌 캐피탈", person="집중 성장 운용", style="성장"),
}
_STYLE_FIX = {"행동주의": "행동·역발상"}


def _selected():
    """selection/db/history.jsonl 마지막 판의 (분기, 뽑힌 id 목록, why)."""
    last = None
    with open(_os.path.join(_SEL, "db", "history.jsonl")) as fh:
        for line in fh:
            if line.strip():
                last = _json.loads(line)
    return last


def _build():
    h = _selected()
    cands = {c["id"]: c for c in _json.load(open(_os.path.join(_SEL, "candidates.json")))}
    out = []
    for fid in h["chosen"]:
        c = cands.get(fid, {})
        m = dict(META.get(fid, {}))
        m.setdefault("name", c.get("name") or c.get("filer") or fid)
        m.setdefault("ko", c.get("ko") or m["name"])
        m.setdefault("short", m["ko"])
        m.setdefault("person", c.get("person") or "")
        m["style"] = _STYLE_FIX.get(m.get("style") or c.get("style") or "가치", m.get("style") or c.get("style") or "가치")
        if "ciks" not in m:
            m["ciks"] = [(k, None, None) for k in c.get("ciks", [])][:1]
        out.append(dict(id=fid, why=h.get("why", {}).get(fid, []), **m))
    return out, h


FIRMS, SELECTION = _build()

STYLE_ORDER = ["가치", "성장", "퀀트", "매크로", "행동·역발상", "연기금"]
STYLE_ORDER = [s for s in STYLE_ORDER if any(f["style"] == s for f in FIRMS)]  # 빈 스타일(30곳 판의 연기금)은 화면에서 뺌

# PRN 오기 보정: 한 공시(운용사-분기)의 옵션 아닌 행 중 이 비율 이상이 PRN(채권 원금)이고 행 수가 이 이상이면
# 공시 실수로 보고 그 PRN 행을 주식(SH)으로 취급 (예: 맨 그룹 2022Q2·2023Q1·2023Q3). 정상 공시는 최대 70% 수준.
PRN_AS_SH_MIN_SHARE = 0.95
PRN_AS_SH_MIN_ROWS = 20
