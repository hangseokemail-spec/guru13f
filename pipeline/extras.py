"""전달 방식 개편(O-guru13f-1 12/8 덧붙임 ①~⑦)용 새 칸 — compute.py 끝에서 부른다. 전부 코드(AI 0).

stats.json에 sec="brief" 한 줄을 더하고, info.firms 각 줄에 sel(뽑힌 이유·구간 성과·SPY)을 붙인다.
계약 칸(quarter.buy10·sell10·consensus, firms/<id>.trades)은 건드리지 않는다.

확신 점수(한 종목·한 분기):
  구루마다 비중 변화 dw = 이번 비중 − 직전 비중(신규는 직전 0, 전량 매도는 이번 0).
  score = Σ dw(%p, 구루 30곳 합) — 비중은 주가가 오르내려도 바뀐다. 그래서 score는 '비중 변화'라고만 부르고 매수·매도라고 쓰지 않는다.
  산 곳·판 곳(nb·ns, buy·sell)은 주식 수로 센다: compute.py의 status가 NEW·ADD면 산 곳, SOLD·REDUCE면 판 곳(±2% 미만은 안 셈).
    quarter.buy10·sell10의 곳 수와 같은 기준이다(2026-12-24 — 전에는 비중이 늘어난 곳을 '매수'로 세어 META가 15곳 매수·0곳 매도로 나왔음. 실제는 12곳·4곳).
  확신 매수 = 산 곳 가운데 신규 편입 3% 이상 또는 비중 +2%p 이상 / 확신 매도 = 판 곳 가운데 전량 매도 직전 3% 이상 또는 비중 −2%p 이하.
  usd = 순매매 금액(늘리거나 줄인 주식 수 × 분기말 주가) 전부의 합 — quarter.buy10·sell10의 금액과 같다.
장기·단기: selection 이유가 12·20분기면 장기, 1·4분기면 단기, '채움: N분기'는 N으로 판단(둘 다면 둘 다).
"""
import datetime as dt
import gzip
import json
import math
import os
import re

import numpy as np

STRONG_NEW = 0.03
STRONG_DW = 0.02
# 우리 시각 세 축(석스님 투자 원칙 — 병목: AI 인프라 → 반도체, 그리고 사이버). 공개 화면엔 노출 증감만.
AXES = {
    "ai": ("AI 플랫폼·인프라", {"MSFT", "GOOGL", "GOOG", "META", "AMZN", "ORCL", "PLTR", "ANET", "VRT", "CRWV", "SMCI",
                              "DELL", "NOW", "SNOW", "CRM", "IBM", "APP", "NBIS", "CBRS", "ANT", "ETN", "CEG", "VST", "GEV"}),
    "semi": ("반도체", {"NVDA", "AVGO", "AMD", "TSM", "ASML", "MU", "AMAT", "LRCX", "KLAC", "INTC", "QCOM", "MRVL", "ARM",
                      "TXN", "ADI", "NXPI", "ON", "MCHP", "SNPS", "CDNS", "MPWR", "TER", "ALAB", "CRDO", "COHR", "LITE", "WDC",
                      "STX", "SNDK", "ENTG", "SOXX", "SMH"}),
    "cyber": ("사이버보안", {"PANW", "CRWD", "FTNT", "ZS", "NET", "OKTA", "S", "CYBR", "CHKP", "RBRK", "QLYS", "TENB", "VRNS",
                         "GEN", "AKAM", "HACK", "CIBR"}),
}


def _r(x, n=4):
    if x is None:
        return None
    try:
        x = float(x)
    except Exception:
        return None
    if math.isnan(x) or math.isinf(x):
        return None
    return round(x, n)


def _horizon(why):
    s = set()
    for w in why or []:
        for n, tag in (("20분기", "long"), ("12분기", "long"), ("4분기", "short"), ("1분기", "short")):
            if n in w:
                s.add(tag)
                break
    return s


def build(G, sel_dir, top100_path=None):
    eq, chg = G["eq"], G["chg"]
    FIRMS, disp, latest, periods, pidx = G["FIRMS"], G["disp"], G["latest"], G["periods"], G["pidx"]
    name_of, sector_of, filed, is_etf = G["name_of"], G["sector_of"], G["filed"], G["is_etf"]
    T, tix, price, spyv, END = G["T"], G["tix"], G["price"], G["spyv"], G["END"]
    ids = [f["id"] for f in FIRMS]
    why = {f["id"]: f.get("why", []) for f in FIRMS}
    hz = {i: _horizon(why[i]) for i in ids}

    def wmap(p):
        g = eq[(eq["period"] == p) & (eq["firm"].isin(ids))]
        return {(f, k): w for f, k, w in zip(g["firm"], g["key"], g["w"])}

    def conviction(p):
        """분기 p의 종목별 확신 집계."""
        i = pidx[p]
        if i == 0:
            return {}
        p0 = periods[i - 1]
        w1, w0 = wmap(p), wmap(p0)
        c = chg[(chg["period"] == p) & (chg["firm"].isin(ids))]
        act = {(f, k): (st, float(fl)) for f, k, st, fl in zip(c["firm"], c["key"], c["status"], c["flow"])}
        out = {}
        for (f, k) in set(w1) | set(w0) | set(act):
            if not isinstance(k, str) or is_etf(k):
                continue
            a, b = w0.get((f, k), 0.0), w1.get((f, k), 0.0)
            dw = b - a
            st, fl = act.get((f, k), (None, 0.0))
            o = out.setdefault(k, dict(k=k, buy=[], sell=[], score=0.0, usd=0.0, strong_b=0, strong_s=0,
                                        long=0.0, short=0.0, n_long=0, n_short=0))
            o["usd"] += fl
            # 산 곳·판 곳 — 비중이 아니라 주식 수로 센다
            if st in ("NEW", "ADD") and fl > 0:
                strong = (st == "NEW" and b >= STRONG_NEW) or dw >= STRONG_DW
                o["buy"].append([f, _r(dw * 100, 2), st, bool(strong)])
                o["strong_b"] += bool(strong)
            elif st in ("SOLD", "REDUCE") and fl < 0:
                strong = (st == "SOLD" and a >= STRONG_NEW) or dw <= -STRONG_DW
                o["sell"].append([f, _r(dw * 100, 2), st, bool(strong)])
                o["strong_s"] += bool(strong)
            # 비중 변화 합계(0.1%p 미만은 신규·전량 매도만 더함)
            if abs(dw) < 0.001 and a > 0 and b > 0:
                continue
            o["score"] += dw
            if "long" in hz[f]:
                o["long"] += dw
                o["n_long"] += 1
            if "short" in hz[f]:
                o["short"] += dw
                o["n_short"] += 1
        return out

    def agree(o):
        L, S = o["long"], o["short"]
        th = 0.002
        if abs(L) < th and abs(S) < th:
            return "—"
        if abs(L) < th:
            return "단기 강자만"
        if abs(S) < th:
            return "장기 강자만"
        return "양쪽 동의" if (L > 0) == (S > 0) else "엇갈림"

    # 공개일(그 분기 30곳 제출일 중앙값) — 시차 계산 기준
    def filed_median(p):
        ds = sorted(str(filed.get((f, p), "")) for f in ids if str(filed.get((f, p), "")))
        return ds[len(ds) // 2] if ds else None

    def ret_between(k, d0, d1):
        if k == "SPY":
            a, b = spyv[tix(d0)], spyv[tix(d1)]
        else:
            a, b = price(k, tix(d0)), price(k, tix(d1))
        if a is None or b is None or not (a == a and b == b) or a <= 0:
            return None
        return float(b / a - 1)

    today = T[END].strftime("%Y-%m-%d")
    fm = filed_median(latest)

    def row(o, p, fmed):
        k = o["k"]
        lag = dict(q_to_filed=_r(ret_between(k, p, fmed)) if fmed else None,
                   filed_to_now=_r(ret_between(k, fmed, today)) if fmed else None,
                   q_to_now=_r(ret_between(k, p, today)))
        return dict(k=k, n=name_of.get(k, k), s=sector_of.get(k, "미분류"), score=_r(o["score"] * 100, 2),
                    usd=_r(o["usd"], 0), nb=len(o["buy"]), ns=len(o["sell"]), cb=o["strong_b"], cs=o["strong_s"],
                    agree=agree(o), long=_r(o["long"] * 100, 2), short=_r(o["short"] * 100, 2),
                    buy=sorted(o["buy"], key=lambda r: -(r[1] or 0))[:12], sell=sorted(o["sell"], key=lambda r: (r[1] or 0))[:12],
                    lag=lag)

    cur = conviction(latest)
    vals = list(cur.values())
    inflow = sorted([o for o in vals if o["score"] > 0], key=lambda o: (-o["score"], o["k"]))[:10]
    outflow = sorted([o for o in vals if o["score"] < 0], key=lambda o: (o["score"], o["k"]))[:10]
    # 갈린 곳: 산 곳·판 곳이 모두 3곳 이상 — 적은 쪽 머릿수가 많을수록, 양쪽 무게(비중 변화 크기 합)가 클수록 위
    split = [o for o in vals if len(o["buy"]) >= 3 and len(o["sell"]) >= 3]
    split = sorted(split, key=lambda o: (-min(len(o["buy"]), len(o["sell"])),
                                         -min(sum(abs(r[1] or 0) for r in o["buy"]), sum(abs(r[1] or 0) for r in o["sell"])), o["k"]))[:10]
    cards = dict(
        inflow=[row(o, latest, fm) for o in inflow],
        outflow=[row(o, latest, fm) for o in outflow],
        split=[row(o, latest, fm) for o in split],
    )

    # 분기별 비중 변화 상위(화면 분기 선택용, 각 10) — 최근 4분기만
    by_q = {}
    for p in disp[-4:]:
        cv = conviction(p)
        fq = filed_median(p)
        b = sorted([o for o in cv.values() if o["score"] > 0], key=lambda o: (-o["score"], o["k"]))[:10]
        s = sorted([o for o in cv.values() if o["score"] < 0], key=lambda o: (o["score"], o["k"]))[:10]
        by_q[p] = dict(filed=fq, inflow=[row(o, p, fq) for o in b], outflow=[row(o, p, fq) for o in s])

    # ⑦ 채점: 직전 분기 비중 증가 상위 10종목(공개일에 샀다면) vs SPY, 오늘까지
    score = None
    if pidx[latest] >= 1:
        pp = periods[pidx[latest] - 1]
        cv = conviction(pp)
        fq = filed_median(pp)
        top = sorted([o for o in cv.values() if o["score"] > 0], key=lambda o: (-o["score"], o["k"]))[:10]
        rows, rs = [], []
        for o in top:
            r = ret_between(o["k"], fq, today) if fq else None
            rows.append([o["k"], name_of.get(o["k"], o["k"]), _r(o["score"] * 100, 2), _r(r)])
            if r is not None:
                rs.append(r)
        spy_r = ret_between("SPY", fq, today) if fq else None
        avg = sum(rs) / len(rs) if rs else None
        score = dict(p=pp, filed=fq, to=today, rows=rows, avg=_r(avg), spy=_r(spy_r),
                     ex=_r(avg - spy_r) if avg is not None and spy_r is not None else None,
                     hit=sum(1 for r in rs if spy_r is not None and r > spy_r), n=len(rs))

    # ⑥ 세 축 노출(30곳 동일가중 평균 비중) — 이번 vs 직전
    axes = []
    p0 = periods[pidx[latest] - 1] if pidx[latest] else None
    for key, (label, tks) in AXES.items():
        def expo(p):
            if p is None:
                return None
            g = eq[(eq["period"] == p) & (eq["firm"].isin(ids)) & eq["key"].isin(tks)]
            return float(g.groupby("firm")["w"].sum().reindex(ids).fillna(0).mean())
        a, b = expo(p0), expo(latest)
        g = eq[(eq["period"] == latest) & (eq["firm"].isin(ids)) & eq["key"].isin(tks)]
        top = g.groupby("key")["w"].sum().sort_values(ascending=False).head(3)
        axes.append(dict(id=key, label=label, prev=_r(a), now=_r(b), d=_r(b - a) if a is not None else None,
                         holders=int(g.groupby("firm")["w"].sum().gt(0.01).sum()), top=[[k, _r(w / len(ids))] for k, w in top.items()]))

    # ⑤ 성과로 빠진 유명 구루(옛 current20 중 이번 30곳에 없는 곳) — selection/db/holdings로 이번 분기 매수·매도 상위 3
    dropped = []
    try:
        cands = {c["id"]: c for c in json.load(open(os.path.join(sel_dir, "candidates.json")))}
        ranks = json.load(open(os.path.join(sel_dir, "db", "ranks", latest + ".json")))
        rrow = {r["id"]: r for r in ranks["rows"]}
        hp = os.path.join(sel_dir, "db", "holdings")
        H1 = json.load(gzip.open(os.path.join(hp, latest + ".json.gz")))
        H0 = json.load(gzip.open(os.path.join(hp, p0 + ".json.gz"))) if p0 else {}
        cmap = G.get("cmap", {})
        tk = lambda cu: (cmap.get(cu) or {}).get("ticker") or cu  # noqa: E731
        k_of = moved_k(H0, H1, split_k(sel_dir, p0, latest), tk)
        for cid, c in cands.items():
            if not c.get("current20") or cid in ids:
                continue
            fl = trades(*((H.get(cid) or {}).get("rows", {}) for H in (H0, H1)), k_of, tk, name_of)
            fl.sort(key=lambda x: -x[2])
            rr = rrow.get(cid, {})
            dropped.append(dict(id=cid, ko=c.get("ko") or cid, person=c.get("person", ""),
                                r1=rr.get("r1"), r4=rr.get("r4"), r12=rr.get("r12"), r20=rr.get("r20"),
                                rk=rr.get("rank", {}),
                                buys=[[x[0], x[1], _r(x[2], 0), x[3]] for x in fl[:3] if x[2] > 0],
                                sells=[[x[0], x[1], _r(x[2], 0), x[3]] for x in fl[::-1][:3] if x[2] < 0]))
        dropped.sort(key=lambda d: (-(d["r20"] if d["r20"] is not None else -9), d["id"]))
    except Exception as e:  # 기록이 없으면 칸만 비움
        print("빠진 구루 계산 건너뜀:", e)

    # 종목 → TOP100 링크(같은 사이트 /top100/#co-<티커>)
    top100 = []
    if top100_path and os.path.exists(top100_path):
        try:
            d = json.load(open(top100_path))
            rows = d.get("rows") or d.get("companies") or d if isinstance(d, (dict, list)) else []
            if isinstance(rows, dict):
                rows = list(rows.values())
            for r in rows:
                t = r.get("t") or r.get("ticker") if isinstance(r, dict) else None
                if t:
                    top100.append(t)
        except Exception as e:
            print("TOP100 목록 못 읽음:", e)

    keys = set()
    for v in cards.values():
        keys.update(r["k"] for r in v)
    for v in by_q.values():
        keys.update(r["k"] for r in v["inflow"] + v["outflow"])
    if score:
        keys.update(r[0] for r in score["rows"])
    return dict(sec="brief", p=latest, filed=fm, today=today, rule=dict(strong_new=STRONG_NEW, strong_dw=STRONG_DW),
                cards=cards, by_q=by_q, score=score, axes=axes, dropped=dropped, top100=sorted(set(top100))), keys


def norm_tk(cu, tk):
    return re.sub(r"(XXXX|ZZZZ)$", "", tk(cu)) or cu   # FTD의 옛 CUSIP 표기(XOMXXXX → XOM), compute.norm_t와 같음


KS = [1] + [x for k in (2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50) for x in (k, 1 / k)]


def moved_k(H0, H1, k_of, tk):
    """{앞 분기 cusip: 주식 수에 곱할 배수}. 달력의 배수(k_of)를 모든 공시자의 실제 주식 수와 맞춰 본다.

    - 분사는 야후가 배수로 적지만 주식 수는 늘지 않는다(2022년 AT&T 1.324). 주식 수가 그대로면 1로 둔다.
    - 증권 번호가 바뀌면서 주식을 합치거나 쪼갠 회사는 달력에 없다. 주식 수와 가격이 함께 가리키는 배수를 쓰고, 정하지 못하면 None(그 줄을 싣지 않는다. 2026년 2분기 하니웰은 2대1 병합과 분사가 겹쳤다)."""
    G = [{}, {}]
    for i, H in enumerate((H0, H1)):
        for f, rec in H.items():
            for cu, r in rec.get("rows", {}).items():
                x = G[i].setdefault(norm_tk(cu, tk), {"cu": set(), "f": {}})
                x["cu"].add(cu)
                v, s = x["f"].get(f, (0.0, 0.0))
                x["f"][f] = (v + r[0], s + r[1])
    out = {}
    for t, x in G[0].items():
        y = G[1].get(t)
        cal = {cu: k_of[cu] for cu in x["cu"] if cu in k_of}
        if not y or not (cal or not x["cu"] & y["cu"]):
            out.update(cal)
            continue
        pair = [(x["f"][f], y["f"][f]) for f in x["f"] if f in y["f"] and x["f"][f][1] and y["f"][f][1] and x["f"][f][0]]
        sh = [b[1] / a[1] for a, b in pair]
        near = lambda q: sum(abs(v / q - 1) < 0.04 for v in sh)  # noqa: E731
        m = np.median(sh) if sh else None
        if cal:
            for cu, k in cal.items():
                if any(abs(k / q - 1) < 0.001 for q in KS):     # 배수가 딱 떨어지는 분할. 여럿이 함께 팔아도 취소하지 않고, 그대로 든 곳이 더 많을 때만 1로 본다
                    out[cu] = 1.0 if near(1.0) > near(k) else k
                else:
                    out[cu] = k if m is None or len(pair) < 3 or abs(np.log(m / k)) < abs(np.log(m)) else 1.0
            continue
        # 번호가 바뀐 회사: 사고판 곳이 섞여 있으니 가운데 값이 아니라 같은 배수로 모인 곳의 수로 정한다
        votes = {q: near(q) for q in KS}
        k = max(KS, key=lambda q: (votes[q], q == 1))
        if votes[k] < 2:     # 한 곳만 맞는 배수는 그곳이 사고판 결과일 수 있다. 가격이 이어지면 배수 없이, 아니면 싣지 않는다
            k = 1.0
        r = np.median([(b[0] / b[1]) / (a[0] / a[1]) for a, b in pair]) if pair else 0
        odd = k == 1 and len(sh) > 1 and near(m) * 2 > len(sh) and abs(m - 1) >= 0.04     # 여럿의 주식 수가 똑같이 바뀌었는데 딱 떨어지는 배수가 아니면 무슨 일인지 모른다
        good = bool(pair) and not odd and 0.55 < r * k < 1.8
        out.update({cu: float(k) if good else None for cu in x["cu"]})
    return out


def trades(a, b, k_of, tk, name_of):
    """앞·뒤 분기 보유 {cusip: [평가액, 주식 수, 이름]} → [[티커, 이름, 매매 금액, NEW·SOLD·""], …].

    같은 티커의 CUSIP은 한 줄로 합친다 — 지주회사 전환·병합으로 번호만 바뀐 회사가 '신규 매수'로 나오지 않게(12/25: 엑슨모빌).
    분할로 늘거나 준 주식(k_of)은 산 것도 판 것도 아니다(12/25: 국민연금 크라우드스트라이크)."""
    by, skip = {}, set()   # skip = 배수를 정하지 못한 회사. 앞뒤 분기에 다 들고 있으면 싣지 않는다
    for i, rows in enumerate((a, b)):
        for cu, r in rows.items():
            t = norm_tk(cu, tk)
            x = by.setdefault(t, [0.0, 0.0, 0.0, 0.0, ""])
            x[2 * i] += r[0]
            k = 1.0 if i else k_of.get(cu, 1.0)
            if k is None:
                skip.add(t)
            x[2 * i + 1] += r[1] * (k or 1.0)
            x[4] = r[2]
    out = []
    for t, (v0, s0, v1, s1, nm) in by.items():
        px = (v1 / s1) if s1 else ((v0 / s0) if s0 else 0)
        f_ = (s1 - s0) * px
        if (t in skip and s0 and s1) or abs(f_) < 1 or not re.match(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$", t):   # 임시 기호는 뺌
            continue
        out.append([t, name_of.get(t, nm), f_, "NEW" if not s0 else ("SOLD" if not s1 else "")])
    return out


def split_k(sel_dir, p0, p1):
    """{cusip: p0 뒤 p1까지 난 분할 배수} — 분할 달력(selection/db/splits.json)에서 틀린 것으로 확인된 종목은 뺀다."""
    try:
        cal = json.load(open(os.path.join(sel_dir, "db", "splits.json"), encoding="utf-8"))
        okp = os.path.join(sel_dir, "db", "splits_ok.json")
        bad = json.load(open(okp, encoding="utf-8"))["bad"] if os.path.exists(okp) else {}
    except (OSError, ValueError, KeyError) as e:   # 보정 없이 내면 분할이 '산 것'으로 나온다 — 멈추고 고친다
        raise RuntimeError(f"분할 달력(selection/db/splits*.json)을 못 읽어 빠진 구루의 산 것과 판 것을 만들지 않음: {e}") from e
    out = {}
    for c, v in cal.items():
        k = 1.0
        for d, f in v["sp"] + v.get("man", []):
            if p0 and p0 < d <= p1 and c not in bad:
                k *= f
        if k != 1.0:
            out[c] = k
    return out


def sel_rows(sel_dir, latest, ids):
    """info.firms에 붙일 선정 정보: 뽑힌 이유·구간 성과·SPY."""
    try:
        ranks = json.load(open(os.path.join(sel_dir, "db", "ranks", latest + ".json")))
    except Exception:
        return {}
    rr = {r["id"]: r for r in ranks["rows"]}
    out = {}
    for i in ids:
        r = rr.get(i, {})
        out[i] = dict(r1=r.get("r1"), r4=r.get("r4"), r12=r.get("r12"), r20=r.get("r20"),
                      spy1=r.get("spy1"), spy4=r.get("spy4"), spy12=r.get("spy12"), spy20=r.get("spy20"),
                      rk=r.get("rank", {}))
    return out
