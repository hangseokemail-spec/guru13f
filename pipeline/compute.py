"""수집한 13F + 주가로 웹앱용 통계 JSON 생성.  usage: compute.py WORK_DIR SITE_DIR"""
import datetime as dt, glob, json, math, os, re, sys
import numpy as np
import pandas as pd
from config import FIRMS, STYLE_ORDER, DISPLAY_QUARTERS, PRN_AS_SH_MIN_SHARE, PRN_AS_SH_MIN_ROWS

W, S = sys.argv[1], sys.argv[2]
DATA = os.path.join(S, "data")
os.makedirs(os.path.join(DATA, "firms"), exist_ok=True)
FIRM = {f["id"]: f for f in FIRMS}
GURUS = [f["id"] for f in FIRMS if f["style"] != "연기금"]
PENSIONS = [f["id"] for f in FIRMS if f["style"] == "연기금"]
SECTOR_KO = {"Technology": "기술", "Health Care": "헬스케어", "Finance": "금융", "Consumer Discretionary": "경기소비재",
             "Consumer Staples": "필수소비재", "Industrials": "산업재", "Energy": "에너지", "Utilities": "유틸리티",
             "Real Estate": "부동산", "Telecommunications": "통신", "Basic Materials": "소재", "Miscellaneous": "기타",
             "ETF": "ETF"}
MANUAL_SECTOR = {"BRK-B": "금융", "BRK-A": "금융"}


def r4(x, n=4):
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), n)


def write_records(path, records):
    """한 줄에 레코드 하나인 JSON 배열."""
    with open(path, "w") as fh:
        fh.write("[\n")
        fh.write(",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in records))
        fh.write("\n]\n")


# ---------------------------------------------------------------- load
h = pd.read_csv(os.path.join(W, "holdings_raw.csv.gz"), dtype={"cusip": str, "putcall": str, "shtype": str})
h["putcall"] = h["putcall"].fillna("").astype(str).replace("nan", "")
h["shtype"] = h["shtype"].fillna("SH")
for _f in FIRMS:
    for _iss in _f.get("exclude_issuers", []):
        h = h[~((h["firm"] == _f["id"]) & h["issuer"].str.upper().str.contains(_iss, regex=False))]
# PRN 오기 보정: 한 공시의 옵션 아닌 행이 거의 전부 PRN이면 채권 원금이 아니라 공시 실수 → 주식(SH)으로 본다.
# 정상 공시의 PRN 행(전환사채 등)은 지금처럼 주식에서 제외. 단위 보정보다 먼저 해야 그 공시도 단위 판별이 됨.
_x = h[h["putcall"] == ""].assign(_prn=lambda d: d["shtype"].eq("PRN"))
_g = _x.groupby(["firm", "period"])["_prn"].agg(["size", "sum"])
_prnbad = set(_g[(_g["size"] >= PRN_AS_SH_MIN_ROWS) & (_g["sum"] >= PRN_AS_SH_MIN_SHARE * _g["size"])].index)
if _prnbad:
    _m = pd.Series(list(zip(h["firm"], h["period"])), index=h.index).isin(_prnbad) & (h["putcall"] == "") & h["shtype"].eq("PRN")
    h.loc[_m, "shtype"] = "SH"
    print("PRN→주식 보정:", sorted(_prnbad))
# 단위 보정: 2023년 이후에도 천 달러 단위로 보고하는 곳이 있어 공시별로 판별
_eqm = (h["putcall"] == "") & (h["shtype"] == "SH") & (h["shares"] > 0)
_med = (h[_eqm]["value"] / h[_eqm]["shares"]).groupby([h[_eqm]["firm"], h[_eqm]["period"]]).median()
_thou = set(_med[_med < 2].index)
if _thou:
    _m = pd.Series(list(zip(h["firm"], h["period"])), index=h.index).isin(_thou)
    h.loc[_m, "value"] = h.loc[_m, "value"] * 1000
    print("천 달러 단위 보정:", len(_thou), "개 공시")
cmap = json.load(open(os.path.join(W, "cusip_ticker.json")))
meta = json.load(open(os.path.join(W, "nasdaq_meta.json")))
cmeta = json.load(open(os.path.join(W, "collect_meta.json")))
periods = sorted(h["period"].unique())
disp = periods[-DISPLAY_QUARTERS:]
pidx = {p: i for i, p in enumerate(periods)}


def norm_t(t):
    if not isinstance(t, str):
        return t
    t = re.sub(r"(XXXX|ZZZZ)$", "", t) or t  # FTD의 옛 CUSIP 표기 (예: XOMXXXX → XOM)
    return t.replace(".", "-").replace("/", "-").replace(" ", "-")


h["ticker"] = h["cusip"].map(lambda c: norm_t(cmap[c]["ticker"]) if c in cmap and cmap[c].get("ticker") else None)
h["key"] = h["ticker"].fillna(h["cusip"])


def clean_name(n):
    for s in [" Common Stock", " Class A Ordinary Shares", " Ordinary Shares", " American Depositary Shares",
              " Class A", " Class B", " Class C", " Common Shares", " Depositary Shares", " Inc.", ","]:
        n = n.replace(s, "" if s != " Inc." else " Inc")
    return n.strip()


# 표시 이름 / 섹터
name_of, sector_of = {}, {}
last_issuer = h.sort_values("period").groupby("key")["issuer"].last()
for k, iss in last_issuer.items():
    m = meta.get(k)
    name_of[k] = clean_name(m["name"])[:40] if m and m.get("name") else str(iss).title()[:40]
    sec = MANUAL_SECTOR.get(k) or (SECTOR_KO.get(m["sector"], "기타") if m and m.get("sector") else "미분류")
    sector_of[k] = sec

# ---------------------------------------------------------------- aggregates
eqrows = h[(h["putcall"] == "") & (h["shtype"] != "PRN")]
eq = eqrows.groupby(["firm", "period", "key"], as_index=False).agg(value=("value", "sum"), shares=("shares", "sum"))
opt = h[h["putcall"] != ""].groupby(["firm", "period", "key", "putcall"], as_index=False)["value"].sum()
tot = h.groupby(["firm", "period"])["value"].sum()
eqtot = eq.groupby(["firm", "period"])["value"].sum()
filed = h.groupby(["firm", "period"])["filed"].max()
eq["w"] = eq["value"] / eq.set_index(["firm", "period"]).index.map(eqtot).values
eq = eq.sort_values(["firm", "period", "value"], ascending=[True, True, False])
eq["rank"] = eq.groupby(["firm", "period"]).cumcount() + 1

# ---------------------------------------------------------------- prices
spy = pd.read_csv(os.path.join(W, "prices", "SPY.csv"), parse_dates=["date"]).set_index("date")["adj"]
T = spy.index
cols, mats, splits = [], [], {}
for path in glob.glob(os.path.join(W, "prices", "*.csv")):
    t = os.path.basename(path)[:-4]
    try:
        d = pd.read_csv(path, parse_dates=["date"])
    except Exception:
        continue
    if len(d) < 5:
        continue
    s = d.set_index("date")["adj"]
    s = s[~s.index.duplicated()].reindex(T.union(s.index)).ffill().reindex(T)
    cols.append(t)
    mats.append(s.values)
    sp = path[:-4] + ".splits.json"
    if os.path.exists(sp):
        splits[t] = json.load(open(sp))
P = np.column_stack(mats) if mats else np.zeros((len(T), 0))
col = {t: i for i, t in enumerate(cols)}
Tn = T.values.astype("datetime64[D]")
TODAY = T[-1]


def load_bench(t):
    """기준 지수 ETF 수정주가를 SPY 거래일 T에 맞춰 ffill. 파일이 없거나 비면 전부 NaN (값은 null로 나감)."""
    try:
        d = pd.read_csv(os.path.join(W, "prices", t + ".csv"), parse_dates=["date"]).set_index("date")["adj"]
        d = d[~d.index.duplicated()].dropna()
        if len(d) < 5:
            raise ValueError("empty")
        return d.reindex(T.union(d.index)).ffill().reindex(T).values.astype(float)
    except Exception:
        print("기준 지수 주가 없음:", t)
        return np.full(len(T), np.nan)


qqqv = load_bench("QQQ")  # 나스닥100


def tix(d):
    """d 이전(포함) 마지막 거래일 인덱스."""
    return max(0, int(np.searchsorted(Tn, np.datetime64(d, "D"), side="right")) - 1)


def price(t, i):
    j = col.get(t)
    if j is None:
        return np.nan
    return P[i, j]


def split_factor(t, d0, d1):
    k = 1.0
    for d, f in splits.get(t, []):
        if d0 < d <= d1:
            k *= f
    return k


TYPICAL = [1.5, 2, 3, 4, 5, 6, 8, 10, 15, 20, 25, 30, 40, 50]


def heuristic_split(s0, s1, v0, v1):
    if min(s0, s1, v0, v1) <= 0:
        return 1.0
    rs, rp = s1 / s0, (v1 / s1) / (v0 / s0)
    if not (0.55 <= rs * rp <= 1.8):
        return 1.0
    for k in TYPICAL:
        if rs >= 1.4 and rp <= 0.75 and abs(rs - k) / k < 0.06:
            return k
        if rs <= 0.7 and rp >= 1.35 and abs(1 / rs - k) / k < 0.06:
            return 1 / k
    return 1.0


# ---------------------------------------------------------------- changes between quarters
chg_rows = []
for f in FIRM:
    ef = eq[eq["firm"] == f]
    by_p = {p: g.set_index("key") for p, g in ef.groupby("period")}
    for i in range(1, len(periods)):
        p0, p1 = periods[i - 1], periods[i]
        if p0 not in by_p or p1 not in by_p:
            continue
        a, b = by_p[p0], by_p[p1]
        keys = a.index.union(b.index)
        V1 = b["value"].sum()
        i0, i1 = tix(p0), tix(p1)
        for k in keys:
            s0 = a["shares"].get(k, 0.0)
            v0 = a["value"].get(k, 0.0)
            s1 = b["shares"].get(k, 0.0)
            v1 = b["value"].get(k, 0.0)
            if k in col:
                kf = split_factor(k, p0, p1)
            else:
                kf = heuristic_split(s0, s1, v0, v1)
            s0a = s0 * kf
            if s1 > 0:
                pnow = v1 / s1
            elif s0 > 0:
                pr = price(k, i1) / price(k, i0) if k in col else np.nan
                pnow = (v0 / s0 / kf) * (pr if pr == pr and pr > 0 else 1.0)
            else:
                pnow = 0
            if s0 == 0 and s1 > 0:
                st, c = "NEW", None
            elif s0 > 0 and s1 == 0:
                st, c = "SOLD", -1.0
            else:
                c = s1 / s0a - 1 if s0a > 0 else 0
                st = "ADD" if c > 0.02 else ("REDUCE" if c < -0.02 else "SAME")
            ok = True  # 주식 수·평가액 정합성 (아래에서 False 행은 제외)
            if s0 > 0 and s1 > 0:
                rp = (v1 / s1) / (v0 / s0a) if v0 > 0 and s0a > 0 else 0.0
                if not (1 / 3 <= rp <= 3):
                    pr = price(k, i1) / price(k, i0) if k in col else np.nan
                    ok = bool(pr == pr and pr > 0 and 0.5 <= rp / pr <= 2)
            chg_rows.append((f, p1, k, st, c, (s1 - s0a) * pnow, s0a * pnow, v0, v1, s1, ok))
chg = pd.DataFrame(chg_rows, columns=["firm", "period", "key", "status", "chg", "flow", "drift", "v0", "v1", "shares", "ok"])
# ok=False: 두 분기 사이 1주당 평가액이 3배 넘게 변했는데 실제 주가로 설명되지 않는 행
# (공시 주식 수 오기, 누락된 액면분할·병합 등). 매매 금액·상태를 믿을 수 없으므로 모든 출력에서 뺀다
# (netbuy/netsell, 보유 표의 상태, 회전율, 확신 신호, trades, buy10/sell10 등). 그 종목·분기의 상태는 빈칸.
print("정합성 안 맞는 변화 행 제외:", int((~chg["ok"]).sum()), "/", len(chg))
chg = chg[chg["ok"]].reset_index(drop=True)

# 한 공시를 두 번 더했는지 확인: 보유 종목 대부분의 주식 수가 한 분기에 똑같이 두 배(또는 절반)가 되는 일은 실제 매매가 아니다.
_ck = chg[chg["status"].isin(["ADD", "REDUCE", "SAME"]) & chg["period"].isin(disp)].groupby(["firm", "period"])["chg"]
_dbl = [(f_, p_, round(float(x.median()), 3)) for (f_, p_), x in _ck
        if len(x) >= 5 and (((x - 1).abs() < 0.12).mean() >= 0.5 or ((x + 0.5).abs() < 0.06).mean() >= 0.5)]
if _dbl:
    raise SystemExit(f"주식 수가 통째로 두 배·절반이 된 공시가 있음(같은 공시를 두 번 더했는지 볼 것): {_dbl}")

# 보유 연속 분기 (streak)
present = eq[["firm", "period", "key"]].copy()
present["pi"] = present["period"].map(pidx)
present = present.sort_values(["firm", "key", "pi"])
present["brk"] = (present.groupby(["firm", "key"])["pi"].diff() != 1).cumsum()
present["streak"] = present.groupby(["firm", "key", "brk"]).cumcount() + 1
present["since_start"] = present.groupby(["firm", "key", "brk"])["pi"].transform("min") == 0
streak = present.set_index(["firm", "period", "key"])[["streak", "since_start"]]
eq = eq.join(streak, on=["firm", "period", "key"])
eq = eq.merge(chg[["firm", "period", "key", "status", "chg"]], on=["firm", "period", "key"], how="left")


def streak_label(n, since):
    return f"{n}+" if since else str(n)


# ---------------------------------------------------------------- performance
qe_idx = [tix(p) for p in disp]
END = len(T) - 1


def weights_at(f, p):
    g = eq[(eq["firm"] == f) & (eq["period"] == p)]
    i = tix(p)
    keep = [(k, v) for k, v in zip(g["key"], g["value"]) if k in col and not np.isnan(P[i, col[k]])]
    tv = g["value"].sum()
    pv = sum(v for _, v in keep)
    if pv <= 0:
        return {}, 0.0
    return {k: v / pv for k, v in keep}, pv / tv if tv else 0.0


def path(wts, a, b):
    """a→b 구간 buy&hold 가치 경로(a에서 1)."""
    if not wts:
        return np.ones(b - a + 1)
    ks = list(wts)
    j = [col[k] for k in ks]
    w = np.array([wts[k] for k in ks])
    seg = P[a:b + 1, j] / P[a, j]
    seg = np.where(np.isnan(seg), 1.0, seg)
    return seg @ w


def drift(wts, a, b):
    if not wts:
        return {}
    out = {}
    for k, w in wts.items():
        r = P[b, col[k]] / P[a, col[k]]
        out[k] = w * (r if r == r else 1.0)
    s = sum(out.values())
    return {k: v / s for k, v in out.items()}


def series_stats(level, bench, idx, bench2=None):
    """level/bench: T 길이 배열(NaN 이전). idx: 사용 구간 인덱스. bench2: 두 번째 기준(QQQ) → qqq_total/qqq_cagr."""
    lv, bv = level[idx], bench[idx]
    days = (T[idx[-1]] - T[idx[0]]).days
    yrs = max(days / 365.25, 0.01)
    tr, br = lv[-1] / lv[0] - 1, bv[-1] / bv[0] - 1
    qr = bench2[idx[-1]] / bench2[idx[0]] - 1 if bench2 is not None else np.nan
    s = pd.Series(lv, index=T[idx]).resample("W-FRI").last().pct_change().dropna()
    b = pd.Series(bv, index=T[idx]).resample("W-FRI").last().pct_change().dropna()
    s, b = s.align(b, join="inner")
    beta = float(np.cov(s, b)[0, 1] / np.var(b, ddof=1)) if len(b) > 5 else None
    corr = float(np.corrcoef(s, b)[0, 1]) if len(b) > 5 else None
    vol = float(s.std() * math.sqrt(52)) if len(s) > 5 else None
    alpha = float((s.mean() - beta * b.mean()) * 52) if beta is not None else None
    peak = np.maximum.accumulate(lv)
    mdd = float((lv / peak - 1).min())
    return dict(total=r4(tr), cagr=r4((1 + tr) ** (1 / yrs) - 1), spy_total=r4(br), spy_cagr=r4((1 + br) ** (1 / yrs) - 1),
                beta=r4(beta, 2), corr=r4(corr, 2), vol=r4(vol), alpha=r4(alpha), mdd=r4(mdd), years=r4(yrs, 2),
                qqq_total=r4(qr), qqq_cagr=r4((1 + qr) ** (1 / yrs) - 1))


spyv = spy.values
weekly_dates = pd.Series(np.arange(len(T)), index=T).resample("W-FRI").last()
week_i = [int(x) for x in weekly_dates.values if not np.isnan(x)]
if week_i[-1] != END:
    week_i.append(END)
week_i = [i for i in week_i if i >= qe_idx[0]]
weekly_clone_returns = {}
perf = {}
for f in FIRM:
    clone = np.full(len(T), np.nan)
    level, prev_w, quarterly = 1.0, None, []
    covs = []
    for j, p in enumerate(disp):
        a = qe_idx[j]
        b = qe_idx[j + 1] if j + 1 < len(disp) else END
        if b <= a:
            continue
        w, cov = weights_at(f, p)
        covs.append(cov)
        pa = path(w, a, b)
        clone[a:b + 1] = level * pa
        r = pa[-1] - 1
        spr = spyv[b] / spyv[a] - 1
        qqr = qqqv[b] / qqqv[a] - 1
        nt = None
        if prev_w is not None:
            dw = drift(prev_w[0], prev_w[1], a)
            nt = path(dw, a, b)[-1] - 1
        quarterly.append(dict(p=p, ret=r4(r), spy=r4(spr), notrade=r4(nt), effect=r4(r - nt) if nt is not None else None,
                              cov=r4(cov, 3), partial=j + 1 == len(disp), qqq=r4(qqr)))
        level *= pa[-1]
        prev_w = (w, a)
    # 공시일 따라사기
    follow = np.full(len(T), np.nan)
    lvl = 1.0
    fidx = [tix(filed.get((f, p), p)) for p in disp]
    start_f = fidx[0]
    for j, p in enumerate(disp):
        a = fidx[j]
        b = fidx[j + 1] if j + 1 < len(disp) else END
        if b <= a:
            continue
        w, _ = weights_at(f, p)
        w = {k: v for k, v in w.items() if not np.isnan(P[a, col[k]])}
        s_ = sum(w.values()) or 1
        w = {k: v / s_ for k, v in w.items()}
        pa = path(w, a, b)
        follow[a:b + 1] = lvl * pa
        lvl *= pa[-1]
    ci = np.arange(qe_idx[0], END + 1)
    fi = np.arange(start_f, END + 1)
    m = series_stats(clone, spyv, ci, qqqv)
    mf = series_stats(follow, spyv, fi, qqqv)
    effs = [q["effect"] for q in quarterly if q["effect"] is not None]
    rets = [(1 + q["ret"]) for q in quarterly if q["notrade"] is not None]
    nts = [(1 + q["notrade"]) for q in quarterly if q["notrade"] is not None]
    cum_eff = (np.prod(rets) / np.prod(nts) - 1) if rets else None
    m.update(follow_total=mf["total"], follow_cagr=mf["cagr"], follow_spy_cagr=mf["spy_cagr"], follow_qqq_cagr=mf["qqq_cagr"],
             trade_effect=r4(cum_eff), trade_win=r4(sum(e > 0 for e in effs) / len(effs)) if effs else None,
             coverage=r4(float(np.mean(covs)), 3) if covs else None)
    perf[f] = dict(metrics=m, quarterly=quarterly,
                   weekly=[[T[i].strftime("%Y-%m-%d"), r4(clone[i] / clone[qe_idx[0]]), r4(spyv[i] / spyv[qe_idx[0]]),
                            r4(follow[i] / follow[start_f]) if i >= start_f else None,
                            r4(spyv[i] / spyv[start_f]) if i >= start_f else None,
                            r4(qqqv[i] / qqqv[qe_idx[0]]),
                            r4(qqqv[i] / qqqv[start_f]) if i >= start_f else None] for i in week_i])
    wk = pd.Series(clone, index=T).iloc[qe_idx[0]:].resample("W-FRI").last().pct_change().dropna()
    weekly_clone_returns[f] = wk

# ---------------------------------------------------------------- pick quality (분기말 기준, 이후 1년)
def fwd_excess(k, p):
    a = tix(p)
    b = tix(pd.Timestamp(p) + pd.Timedelta(days=365))
    if (T[b] - T[a]).days < 60 or k not in col:
        return None, None
    pa, pb = P[a, col[k]], P[b, col[k]]
    if np.isnan(pa) or np.isnan(pb):
        return None, None
    r = pb / pa - 1
    return r - (spyv[b] / spyv[a] - 1), (T[b] - T[a]).days


picks = {}
for f in FIRM:
    c = chg[(chg["firm"] == f) & (chg["period"].isin(disp))]
    e = eq[(eq["firm"] == f)][["period", "key", "w", "rank"]]
    prevw = e.copy()
    prevw["period"] = prevw["period"].map(lambda p: periods[pidx[p] + 1] if pidx[p] + 1 < len(periods) else None)
    buys = c[c["status"] == "NEW"].merge(e, on=["period", "key"])
    buys = buys[(buys["w"] >= 0.005) | (buys["rank"] <= 30)]
    sells = c[c["status"] == "SOLD"].merge(prevw, on=["period", "key"])
    sells = sells[(sells["w"] >= 0.005) | (sells["rank"] <= 30)]
    out = {}
    for name, df, good in (("buys", buys, 1), ("sells", sells, -1)):
        res = []
        for _, r in df.iterrows():
            ex, days = fwd_excess(r["key"], r["period"])
            if ex is not None:
                res.append(dict(k=r["key"], p=r["period"], w=r4(r["w"]), ex=r4(ex), days=days))
        res.sort(key=lambda x: x["ex"], reverse=True)
        n = len(res)
        hit = sum(1 for x in res if x["ex"] * good > 0) / n if n else None
        out[name] = dict(n=n, hit=r4(hit, 3), avg=r4(float(np.mean([x["ex"] for x in res]))) if n else None,
                         best=res[:6] if good > 0 else res[::-1][:6], worst=res[::-1][:6] if good > 0 else res[:6])
    picks[f] = out

# ---------------------------------------------------------------- 산 뒤/판 뒤 수익률 (PLAN §3-0)
_ret_cache = {}


def ret_since(k, p):
    """(r_avg, r_qe, ex_qe). r_avg: 그 분기(직전 분기말 다음 거래일~분기말) 평균가 → 현재,
    r_qe: 분기말 → 현재, ex_qe: r_qe − 같은 구간 SPY. 주가 없음/유효 5일 미만 → None."""
    ck = (k, p)
    if ck in _ret_cache:
        return _ret_cache[ck]
    out = (None, None, None)
    j = col.get(k)
    if j is not None:
        i1 = tix(p)
        i0 = tix(periods[pidx[p] - 1]) if pidx.get(p, 0) > 0 else max(-1, i1 - 63)
        seg = P[i0 + 1:i1 + 1, j]
        nv = int(np.count_nonzero(~np.isnan(seg)))
        pe = P[END, j]
        with np.errstate(all="ignore"):
            r_avg = pe / np.nanmean(seg) - 1 if nv >= 5 else np.nan
            r_qe = pe / P[i1, j] - 1
            ex = r_qe - (spyv[END] / spyv[i1] - 1)
        out = (r4(r_avg), r4(r_qe), r4(ex))
    _ret_cache[ck] = out
    return out


def is_etf(k):
    return sector_of.get(k) == "ETF"


def chg_out(st, c):
    """주식 수 변화율: NEW → None, SOLD → -1.0, 축소는 반올림해도 -1이 되지 않게."""
    if st == "NEW":
        return None
    if st == "SOLD":
        return -1.0
    v = r4(c)
    return max(v, -0.9999) if v is not None and st == "REDUCE" else v


def trade_row(x, V1, V0, buy):
    """firm trades 행 (PLAN §3-3): x = chg itertuples 행."""
    k = x.key
    base = V1 if buy else V0
    ra, rq, ex = ret_since(k, x.period)
    return [k, name_of.get(k, k), x.status, r4(x.flow, 0),
            chg_out(x.status, x.chg),
            r4(x.v1 / V1, 5) if V1 else None, r4(x.v0 / V0, 5) if V0 else None,
            r4(abs(x.flow) / base, 5) if base else None, ra, rq, ex, k in col, is_etf(k)]


def firm_tags(top10, hold, turn, beta, top_sector):
    """수치 특징 태그 (PLAN §3-2 b, 판정 순서 고정, 최대 4개)."""
    t = []
    if top10 is not None:
        if top10 >= 0.60:
            t.append("소수 집중")
        elif top10 <= 0.30:
            t.append("넓게 분산")
    if hold is not None:
        if hold >= 14:
            t.append("장기 보유")
        elif hold <= 7:
            t.append("빠른 교체")
    if turn is not None and turn == turn:
        if turn >= 0.25:
            t.append("매매 잦음")
        elif turn <= 0.07:
            t.append("거의 안 바꿈")
    if beta is not None:
        if beta >= 1.20:
            t.append("시장보다 크게 출렁")
        elif beta <= 0.80:
            t.append("시장보다 덜 출렁")
    if top_sector and top_sector[1] is not None and top_sector[1] >= 0.40:
        t.append(f"{top_sector[0]} 쏠림")
    return t[:4]


# 3년 복제 연평균 순위 (DESIGN §5-2 b): 20곳 전체, cagr 내림차순, 같으면 id 오름차순, null은 맨 뒤
_rk = sorted(FIRM, key=lambda f: (perf[f]["metrics"]["cagr"] is None, -(perf[f]["metrics"]["cagr"] or 0), f))
RANK = {f: i + 1 for i, f in enumerate(_rk)}

# ---------------------------------------------------------------- firm files
stock_keys = set()
compare = []
latest = disp[-1]
for f in FIRM:
    info = FIRM[f]
    recs = [dict(sec="info", id=f, name=info["name"], ko=info["ko"], person=info["person"], style=info["style"],
                 ciks=[c[0] for c in info["ciks"]], latest_filed=str(filed.get((f, latest), "")))]
    qrows = []
    trades = {}
    for p in disp:
        g = eq[(eq["firm"] == f) & (eq["period"] == p)]
        c = chg[(chg["firm"] == f) & (chg["period"] == p)]
        o = opt[(opt["firm"] == f) & (opt["period"] == p)]
        D = c["drift"].sum()
        V1 = g["value"].sum()
        tm = c.assign(a=c["v1"] / V1 if V1 else 0, b=c["drift"] / D if D else 0)
        turnover = 0.5 * float((tm["a"] - tm["b"]).abs().sum()) if D and V1 else None
        sec = g.assign(s=g["key"].map(sector_of)).groupby("s")["w"].sum().sort_values(ascending=False)
        qrows.append(dict(p=p, filed=str(filed.get((f, p), "")), total=r4(tot.get((f, p), 0), 0), eq=r4(V1, 0),
                          n=int(len(g)), top1=r4(g["w"].head(1).sum()), top10=r4(g["w"].head(10).sum()),
                          new=int((c["status"] == "NEW").sum()), sold=int((c["status"] == "SOLD").sum()),
                          add=int((c["status"] == "ADD").sum()), reduce=int((c["status"] == "REDUCE").sum()),
                          turnover=r4(turnover), put=r4(o.loc[o["putcall"] == "PUT", "value"].sum() / tot.get((f, p), 1)),
                          call=r4(o.loc[o["putcall"] == "CALL", "value"].sum() / tot.get((f, p), 1)),
                          sectors={k: r4(v) for k, v in sec.head(8).items()},
                          wavg_hold=r4(float((g["w"] * g["streak"]).sum()), 1)))
        top = g.head(40)
        stock_keys.update(top["key"])
        recs.append(dict(sec="holdings", p=p, rows=[
            [k, name_of.get(k, k), sector_of.get(k, "미분류"), r4(v, 0), r4(w, 5), r4(sh, 0), st if isinstance(st, str) else "",
             r4(cg, 3) if cg == cg else None, int(sk), bool(ss), int(rk), k in col]
            for k, v, w, sh, st, cg, sk, ss, rk in zip(top["key"], top["value"], top["w"], top["shares"], top["status"],
                                                     top["chg"], top["streak"], top["since_start"], top["rank"])]))
        sold = c[c["status"] == "SOLD"].sort_values("v0", ascending=False).head(15)
        prevV = eqtot.get((f, periods[pidx[p] - 1]), 0) if pidx[p] > 0 else 0
        stock_keys.update(sold["key"])
        recs.append(dict(sec="sold", p=p, rows=[[k, name_of.get(k, k), r4(v0 / prevV if prevV else None, 5), r4(v0, 0), k in col]
                                               for k, v0 in zip(sold["key"], sold["v0"])]))
        oo = o.sort_values("value", ascending=False).head(12)
        recs.append(dict(sec="options", p=p, rows=[[k, name_of.get(k, k), pc, r4(v, 0), r4(v / tot.get((f, p), 1), 4)]
                                                  for k, pc, v in zip(oo["key"], oo["putcall"], oo["value"])]))
        # 이번 분기 매매: 매수 행(NEW/ADD, flow>0) · 매도 행(SOLD/REDUCE, flow<0), ETF 포함 (PLAN §3-3)
        bt = c[c["status"].isin(["NEW", "ADD"]) & (c["flow"] > 0) & c["ok"]].sort_values("flow", ascending=False)
        stt = c[c["status"].isin(["SOLD", "REDUCE"]) & (c["flow"] < 0) & c["ok"]].sort_values("flow")
        trades[p] = (bt, stt, V1, prevV)
        stock_keys.update(bt["key"].head(10))
        stock_keys.update(stt["key"].head(10))
        recs.append(dict(sec="trades", p=p, buy_usd=r4(float(bt["flow"].sum()), 0), sell_usd=r4(abs(float(stt["flow"].sum())), 0),
                         buys=[trade_row(x, V1, prevV, True) for x in bt.head(10).itertuples()],
                         sells=[trade_row(x, V1, prevV, False) for x in stt.head(10).itertuples()]))
    recs.insert(1, dict(sec="quarters", rows=qrows))
    # 보유기간 분포 (최신 분기)
    g = eq[(eq["firm"] == f) & (eq["period"] == latest)]
    buckets = [("1분기 (신규)", 1, 1), ("2–4분기", 2, 4), ("5–8분기", 5, 8), ("9–12분기", 9, 12), ("13–20분기", 13, 20), ("5년 이상", 21, 999)]
    hb = []
    for lab, lo, hi in buckets:
        m_ = (g["streak"] >= lo) & (g["streak"] <= hi)
        hb.append([lab, int(m_.sum()), r4(g.loc[m_, "w"].sum())])
    longest = g.sort_values(["streak", "w"], ascending=[False, False]).head(10)
    recs.append(dict(sec="holding", buckets=hb, wavg=r4(float((g["w"] * g["streak"]).sum()), 1),
                     longest=[[k, name_of.get(k, k), int(s), bool(ss), r4(w, 5)] for k, s, ss, w in
                              zip(longest["key"], longest["streak"], longest["since_start"], longest["w"])]))
    recs.append(dict(sec="perf", **perf[f]))
    pk = picks[f]
    for side in ("buys", "sells"):
        for lst in ("best", "worst"):
            for x in pk[side][lst]:
                x["n"] = name_of.get(x["k"], x["k"])
                stock_keys.add(x["k"])
    recs.append(dict(sec="picks", **pk))
    m = perf[f]["metrics"]
    turn = r4(np.nanmean([q["turnover"] for q in qrows[1:] if q["turnover"] is not None]))
    # 최신 분기 1위 종목 · 최대 업종 · 특징 태그 (PLAN §3-2 b)
    top1 = [g["key"].iloc[0], name_of.get(g["key"].iloc[0], g["key"].iloc[0]), r4(g["w"].iloc[0])] if len(g) else None
    secw = g.assign(s=g["key"].map(lambda k: sector_of.get(k, "미분류"))).groupby("s")["w"].sum().sort_values(ascending=False)
    secw = secw[~secw.index.isin(["미분류", "기타"])]
    top_sector = [secw.index[0], r4(secw.iloc[0])] if len(secw) else None
    tags = firm_tags(qrows[-1]["top10"], qrows[-1]["wavg_hold"], turn, m.get("beta"), top_sector)
    recs[0].update(short=info.get("short", info["ko"]), tags=tags, top1=top1, top_sector=top_sector, rank=RANK[f])
    write_records(os.path.join(DATA, "firms", f + ".json"), recs)
    if top1:
        stock_keys.add(top1[0])
    bt, stt, V1l, _ = trades.get(latest, (chg.iloc[:0], chg.iloc[:0], 0, 0))
    buy_usd, sell_usd = float(bt["flow"].sum()), abs(float(stt["flow"].sum()))
    t3 = lambda d: [[x.key, name_of.get(x.key, x.key), x.status, r4(x.flow, 0), chg_out(x.status, x.chg)]
                    for x in d.head(3).itertuples()]
    compare.append(dict(id=f, ko=info["ko"], name=info["name"], person=info["person"], style=info["style"],
                        aum=qrows[-1]["total"], n=qrows[-1]["n"], top10=qrows[-1]["top10"],
                        turnover=turn,
                        hold=qrows[-1]["wavg_hold"], buy_hit=pk["buys"]["hit"], buy_n=pk["buys"]["n"],
                        sell_hit=pk["sells"]["hit"], **m,
                        short=info.get("short", info["ko"]),
                        ex_spy=r4(m["cagr"] - m["spy_cagr"]) if m["cagr"] is not None and m["spy_cagr"] is not None else None,
                        ex_qqq=r4(m["cagr"] - m["qqq_cagr"]) if m["cagr"] is not None and m["qqq_cagr"] is not None else None,
                        top1=top1, top_sector=top_sector, tags=tags,
                        new=qrows[-1]["new"], sold=qrows[-1]["sold"],
                        buy_usd=r4(buy_usd, 0), sell_usd=r4(sell_usd, 0),
                        net_ratio=r4((buy_usd - sell_usd) / V1l) if V1l else None,
                        buys3=t3(bt), sells3=t3(stt), rank=RANK[f]))

# ---------------------------------------------------------------- cross-firm stats
# 기준 지수: 복제 수익률과 같은 구간 (qe_idx[0] → END)
_a = qe_idx[0]
_yrs = max((T[END] - T[_a]).days / 365.25, 0.01)


def bench_stat(name, v):
    tr = v[END] / v[_a] - 1
    return dict(name=name, total=r4(tr), cagr=r4((1 + tr) ** (1 / _yrs) - 1))


BENCH = dict(spy=bench_stat("S&P500", spyv), qqq=bench_stat("나스닥100", qqqv),
             start=T[_a].strftime("%Y-%m-%d"), end=T[END].strftime("%Y-%m-%d"), years=r4(_yrs, 2))
# 이긴 구루 묶음 (DESIGN §5-1): 연기금 제외, 3년 복제 연평균(compare.cagr) > 지수 연평균, cagr 내림차순(같으면 id)


def beat_group(bc):
    if bc is None:
        return []
    m = [f for f in GURUS if perf[f]["metrics"]["cagr"] is not None and perf[f]["metrics"]["cagr"] > bc]
    return sorted(m, key=lambda f: (-perf[f]["metrics"]["cagr"], f))


G = dict(spy=beat_group(BENCH["spy"]["cagr"]), qqq=beat_group(BENCH["qqq"]["cagr"]))
stats = [dict(sec="info", periods=disp, latest=latest, built=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
              price_asof=TODAY.strftime("%Y-%m-%d"),
              firms=[dict(id=f["id"], ko=f["ko"], name=f["name"], person=f["person"], style=f["style"],
                          short=f.get("short", f["ko"]), rank=RANK[f["id"]]) for f in FIRMS],
              styles=STYLE_ORDER, gurus_n=len(GURUS),
              bench=BENCH, groups=G)]
stats.append(dict(sec="compare", rows=compare))

MEANING = 0.01  # 비중 1% 이상만 '의미있는 보유'
# 직전 분기 비중을 다음 분기 키로 옮긴 표 (전량 매도 직전 비중용, 한 번만 계산)
_eq_next = eq[["firm", "period", "key", "w"]].assign(period=lambda d: d["period"].map(
    lambda x: periods[pidx[x] + 1] if pidx[x] + 1 < len(periods) else None))
GROUP_KEYS = ("buy10", "sell10", "buy10n", "sell10n", "consensus", "newbuys", "soldouts")


def group_lists(p, prev, ids, n_cons=25, n_nb=15):
    """운용사 집합 ids의 분기 p 집계 (DESIGN §5-2 c). ids=GURUS면 기존 키와 같은 값.
    consensus·newbuys·soldouts = 기존 식, buy10·sell10·buy10n·sell10n = PLAN §3-2 c (ETF·정합성 오류 행 제외).
    두 번째 반환값 c(비중 붙인 chg, ETF 포함)는 netbuy/netsell용."""
    g = eq[(eq["period"] == p) & (eq["firm"].isin(ids))]
    sig = g[g["w"] >= MEANING]
    gp = eq[(eq["period"] == prev) & (eq["firm"].isin(ids)) & (eq["w"] >= MEANING)]
    cnt = sig.groupby("key")["firm"].apply(list)
    pcnt = gp.groupby("key")["firm"].nunique()
    cons = sorted(cnt.items(), key=lambda kv: (-len(kv[1]), -sig[sig["key"] == kv[0]]["value"].sum()))[:n_cons]
    c = chg[(chg["period"] == p) & (chg["firm"].isin(ids))]
    c = c.merge(eq[["firm", "period", "key", "w"]], on=["firm", "period", "key"], how="left")
    newb = c[(c["status"] == "NEW") & (c["w"] >= 0.005)].groupby("key")["firm"].apply(list)
    newb = sorted(newb.items(), key=lambda kv: -len(kv[1]))[:n_nb]
    c0 = c[c["status"] == "SOLD"].merge(_eq_next, on=["firm", "period", "key"], how="left", suffixes=("", "_prev"))
    solds = c0[c0["w_prev"] >= 0.005].groupby("key")["firm"].apply(list)
    solds = sorted(solds.items(), key=lambda kv: -len(kv[1]))[:n_nb]
    # Top 10 매수·매도 (ETF 제외) — PLAN §3-2 c
    cq = chg[(chg["period"] == p) & (chg["firm"].isin(ids))]
    cq = cq[~cq["key"].map(is_etf) & cq["ok"]]
    isb = cq["status"].isin(["NEW", "ADD"]) & (cq["flow"] > 0)
    iss = cq["status"].isin(["SOLD", "REDUCE"]) & (cq["flow"] < 0)
    netq = cq.groupby("key")["flow"].sum()
    Bq, Sq = cq[isb], cq[iss]
    nb_all, ns_all = Bq.groupby("key").size(), Sq.groupby("key").size()
    MBq = Bq[Bq["flow"] >= 0.0025 * Bq["firm"].map(lambda x: eqtot.get((x, p), 0))]
    MSq = Sq[-Sq["flow"] >= 0.0025 * Sq["firm"].map(lambda x: eqtot.get((x, prev), 0))]

    def flow_rows(keys, side, n_side, n_opp, new_st, buy, side_sum=False):
        """side_sum=True(buy10n/sell10n): idx3 = 센 운용사들의 flow 합 (PLAN §3 [A 변경])."""
        sub = side[side["key"].isin(keys)].sort_values("flow", ascending=not buy)
        by = {k: d for k, d in sub.groupby("key")}
        out = []
        for k in keys:
            d = by.get(k, sub.iloc[:0])
            ra, rq, ex = ret_since(k, p)
            amt = float(d["flow"].sum()) if side_sum else float(netq.get(k, 0.0))
            out.append([k, name_of.get(k, k), sector_of.get(k, "미분류"), r4(amt, 0),
                        int(n_side.get(k, 0)), int(n_opp.get(k, 0)), list(d["firm"].head(8)),
                        int((d["status"] == new_st).sum()), ra, rq, ex])
        return out

    _nd = netq.sort_values(ascending=False)
    k_buy = list(_nd[_nd > 0].index[:10])
    _na = netq.sort_values()
    k_sell = list(_na[_na < 0].index[:10])
    mb = MBq.groupby("key").agg(n=("firm", "size"), fs=("flow", "sum")).reset_index()
    k_buyn = list(mb.sort_values(["n", "fs", "key"], ascending=[False, False, True])["key"].head(10))
    ms = MSq.groupby("key").agg(n=("firm", "size"), fs=("flow", "sum")).reset_index()
    k_selln = list(ms.sort_values(["n", "fs", "key"], ascending=[False, True, True])["key"].head(10))
    out = dict(
        buy10=flow_rows(k_buy, Bq, nb_all, ns_all, "NEW", True),
        sell10=flow_rows(k_sell, Sq, ns_all, nb_all, "SOLD", False),
        buy10n=flow_rows(k_buyn, MBq, MBq.groupby("key").size(), ns_all, "NEW", True, side_sum=True),
        sell10n=flow_rows(k_selln, MSq, MSq.groupby("key").size(), nb_all, "SOLD", False, side_sum=True),
        consensus=[[k, name_of.get(k, k), sector_of.get(k, ""), len(v), sorted(v), int(pcnt.get(k, 0)),
                    r4(float(sig.loc[sig["key"] == k, "w"].mean()), 4)] for k, v in cons],
        newbuys=[[k, name_of.get(k, k), len(v), sorted(v)] for k, v in newb],
        soldouts=[[k, name_of.get(k, k), len(v), sorted(v)] for k, v in solds])
    for kk in GROUP_KEYS:
        stock_keys.update(r[0] for r in out[kk])
    return out, c


for p in disp:
    prev = periods[pidx[p] - 1]
    base, c = group_lists(p, prev, GURUS)
    fl = c.groupby("key").agg(flow=("flow", "sum"))
    buyers = c[c["flow"] > 0].groupby("key")["firm"].apply(list)
    sellers = c[c["flow"] < 0].groupby("key")["firm"].apply(list)
    fl = fl.sort_values("flow")
    tb = fl.tail(15).iloc[::-1]
    ts = fl.head(15)
    stock_keys.update(tb.index)
    stock_keys.update(ts.index)
    # Top3 (옵션 포함, 엑셀 형식)
    allp = h[h["period"] == p].groupby(["firm", "key", "putcall"], as_index=False)["value"].sum()
    allp["w"] = allp["value"] / allp.set_index(["firm"]).index.map(lambda x: tot.get((x, p), 1)).values
    top3 = {}
    for f2, gg in allp.sort_values("value", ascending=False).groupby("firm"):
        top3[f2] = [[k, pc, r4(w)] for k, pc, w in zip(gg["key"].head(5), gg["putcall"].head(5), gg["w"].head(5))]
        stock_keys.update(gg["key"].head(5))
    # 이긴 구루 묶음별 같은 집계 (DESIGN §5-2 c): consensus 12, newbuys/soldouts 8
    groups = {}
    for gk in ("spy", "qqq"):
        if G[gk]:
            gl, _ = group_lists(p, prev, G[gk], n_cons=12, n_nb=8)
            groups[gk] = dict(n=len(G[gk]), **gl)
        else:
            groups[gk] = dict(n=0, **{kk: [] for kk in GROUP_KEYS})
    # 운용사별 Top 10 (주식 rank 1~10) + 순위 변화, 빠진 종목 — PLAN §3-2 c
    ep, epv = eq[eq["period"] == p], eq[eq["period"] == prev]
    prv_rank = {f2: dict(zip(d["key"], d["rank"])) for f2, d in epv.groupby("firm")}
    cur_rank = {f2: dict(zip(d["key"], d["rank"])) for f2, d in ep.groupby("firm")}
    cur10 = {f2: d for f2, d in ep[ep["rank"] <= 10].groupby("firm")}
    top10, top10_out = {}, {}
    for f2 in FIRM:
        if f2 not in cur10:
            continue
        d = cur10[f2].sort_values("rank")
        pr_ = prv_rank.get(f2)
        rows = []
        for k, w, rk in zip(d["key"], d["w"], d["rank"]):
            pr = pr_.get(k) if pr_ is not None else None
            if pr_ is None:
                mv = ""
            elif pr is None:
                mv = "NEW"
            elif pr >= 11:
                mv = "IN"
            else:
                mv = "UP" if pr > rk else ("DOWN" if pr < rk else "SAME")
            rows.append([k, r4(w), int(pr) if pr is not None else None, mv])
        top10[f2] = rows
        stock_keys.update(d["key"])
        if pr_ is not None:
            now10 = set(d["key"])
            outs = sorted((r, k) for k, r in pr_.items() if r <= 10 and k not in now10)
            top10_out[f2] = [[k, int(r), int(cur_rank[f2][k]) if k in cur_rank[f2] else None] for r, k in outs]
            stock_keys.update(k for _, k in outs)
    stats.append(dict(sec="quarter", p=p,
                      consensus=base["consensus"], newbuys=base["newbuys"], soldouts=base["soldouts"],
                      netbuy=[[k, name_of.get(k, k), r4(fv, 0), sorted(buyers.get(k, []))] for k, fv in zip(tb.index, tb["flow"])],
                      netsell=[[k, name_of.get(k, k), r4(fv, 0), sorted(sellers.get(k, []))] for k, fv in zip(ts.index, ts["flow"])],
                      top3=top3, buy10=base["buy10"], sell10=base["sell10"], buy10n=base["buy10n"], sell10n=base["sell10n"],
                      top10=top10, top10_out=top10_out, groups=groups))

# 스타일별 섹터 비중 (운용사 동일가중)
ss = []
for st in STYLE_ORDER:
    ids = [f["id"] for f in FIRMS if f["style"] == st]
    rows = []
    for p in disp:
        g = eq[(eq["period"] == p) & (eq["firm"].isin(ids))].assign(s=lambda d: d["key"].map(sector_of))
        sw = g.groupby(["firm", "s"])["w"].sum().groupby("s").sum() / max(len(ids), 1)
        rows.append({k: r4(v) for k, v in sw.items()})
    ss.append(dict(style=st, firms=ids, rows=rows))
stats.append(dict(sec="style_sector", rows=ss))

if PENSIONS:  # 2026-12-08 30곳 판부터 연기금 없음 — 칸을 만들지 않는다(화면도 숨김)
    # 연기금 대비 초과 비중 (최신 분기, 구루 동일가중 평균 - 연기금 평균)
    g = eq[eq["period"] == latest]
    gw = g[g["firm"].isin(GURUS)].pivot_table(index="key", columns="firm", values="w", aggfunc="sum").reindex(columns=GURUS).fillna(0)
    pw = g[g["firm"].isin(PENSIONS)].pivot_table(index="key", columns="firm", values="w", aggfunc="sum").reindex(columns=PENSIONS).fillna(0)
    act = pd.DataFrame({"guru": gw.mean(axis=1)}).join(pd.DataFrame({"pen": pw.mean(axis=1)}), how="outer").fillna(0)
    act["diff"] = act["guru"] - act["pen"]
    act["n"] = (gw >= MEANING).sum(axis=1).reindex(act.index).fillna(0)
    over = act.sort_values("diff", ascending=False).head(15)
    under = act.sort_values("diff").head(10)
    stock_keys.update(over.index)
    stock_keys.update(under.index)
    stats.append(dict(sec="active", over=[[k, name_of.get(k, k), r4(r.guru), r4(r.pen), r4(r["diff"]), int(r.n)] for k, r in over.iterrows()],
                      under=[[k, name_of.get(k, k), r4(r.guru), r4(r.pen), r4(r["diff"]), int(r.n)] for k, r in under.iterrows()]))

# 상관계수 행렬 (주간 수익률), 포트폴리오 겹침
ids = [f["id"] for f in FIRMS]
R = pd.DataFrame(weekly_clone_returns)[ids]
R["SPY"] = pd.Series(spyv, index=T).iloc[qe_idx[0]:].resample("W-FRI").last().pct_change()
R["QQQ"] = pd.Series(qqqv, index=T).iloc[qe_idx[0]:].resample("W-FRI").last().pct_change()
cm = R.corr()
cids = ids + ["SPY", "QQQ"]
stats.append(dict(sec="corr", ids=cids, m=[[r4(cm.loc[a, b], 2) for b in cids] for a in cids]))
wl = g.pivot_table(index="key", columns="firm", values="w", aggfunc="sum").reindex(columns=ids).fillna(0)
ov = [[r4(float(np.minimum(wl[a], wl[b]).sum()), 3) for b in ids] for a in ids]
stats.append(dict(sec="overlap", ids=ids, m=ov))

# 확신 신호
sig_rows = []
for f in GURUS:
    cf = chg[chg["firm"] == f].pivot_table(index="key", columns="period", values="status", aggfunc="first")
    cf = cf.reindex(columns=periods)
    gl = eq[(eq["firm"] == f) & (eq["period"] == latest)].set_index("key")
    for k, row in cf.iterrows():
        if k not in gl.index or gl.loc[k, "w"] < MEANING:
            continue
        n = 0
        for p in reversed(periods):
            if row.get(p) in ("ADD", "NEW"):
                n += 1
                if row.get(p) == "NEW":
                    break
            else:
                break
        if n >= 3:
            sig_rows.append([f, k, name_of.get(k, k), n, r4(gl.loc[k, "w"]), int(gl.loc[k, "rank"])])
sig_rows.sort(key=lambda x: (-x[3], -x[4]))
newtop = eq[(eq["period"] == latest) & (eq["firm"].isin(GURUS)) & (eq["status"] == "NEW") & (eq["rank"] <= 10)]
stock_keys.update(r[1] for r in sig_rows[:30])
stock_keys.update(newtop["key"])
# 집중형 확신 신호: 최신 분기 보유 종목 500개 이하 운용사 + (비중 2% 이상 또는 10위 이내). 형식·정렬은 streak과 같음
_nlat = eq[eq["period"] == latest].groupby("firm").size()
streak_focus = [r for r in sig_rows if _nlat.get(r[0], 0) <= 500 and (r[4] >= 0.02 or r[5] <= 10)][:20]
stock_keys.update(r[1] for r in streak_focus)
newtop_rows = [[f, k, name_of.get(k, k), int(rk), r4(w)] for f, k, rk, w in
               zip(newtop["firm"], newtop["key"], newtop["rank"], newtop["w"])]
# 묶음별 (DESIGN §5-2 d): 같은 규칙·형식, 대상만 묶음 구루, 각 최대 10
_sf_all = [r for r in sig_rows if _nlat.get(r[0], 0) <= 500 and (r[4] >= 0.02 or r[5] <= 10)]
sig_groups = {gk: dict(streak_focus=[r for r in _sf_all if r[0] in G[gk]][:10],
                       newtop=[r for r in newtop_rows if r[0] in G[gk]][:10]) for gk in ("spy", "qqq")}
for _v in sig_groups.values():
    stock_keys.update(r[1] for r in _v["streak_focus"] + _v["newtop"])
stats.append(dict(sec="signals", streak=sig_rows[:30], streak_focus=streak_focus,
                  newtop=newtop_rows, groups=sig_groups))
# 옵션 (최신)
o = opt[opt["period"] == latest].copy()
o["pct"] = o["value"] / o["firm"].map(lambda x: tot.get((x, latest), 1))
o = o.sort_values("value", ascending=False).head(25)
stats.append(dict(sec="options", rows=[[f, k, name_of.get(k, k), pc, r4(v, 0), r4(pc_, 4)] for f, k, pc, v, pc_ in
                                       zip(o["firm"], o["key"], o["putcall"], o["value"], o["pct"])]))
# ---------------------------------------------------------------- 전달 방식 개편 새 칸 (O-guru13f-1, 2026-12-08)
import extras as _ex
_SEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "selection")
_G = dict(globals())
_brief, _bkeys = _ex.build(_G, _SEL, os.environ.get("TOP100_JSON"))
stock_keys.update(_bkeys)
stats.append(_brief)
_sel = _ex.sel_rows(_SEL, latest, [f["id"] for f in FIRMS])
for _f in stats[0]["firms"]:
    _f["why"] = FIRM[_f["id"]].get("why", [])
    _f["sel"] = _sel.get(_f["id"])
_info_sum = os.environ.get("GURU_SUMMARY")
if _info_sum:
    stats[0]["summary"] = _info_sum
write_records(os.path.join(DATA, "stats.json"), stats)

# ---------------------------------------------------------------- stocks + prices
stock_keys = {k for k in stock_keys if isinstance(k, str)}
ed = eq[eq["period"].isin(disp) & eq["key"].isin(stock_keys)]
cd = chg[chg["period"].isin(disp) & chg["key"].isin(stock_keys)]
st_code = {"NEW": "N", "ADD": "A", "REDUCE": "R", "SOLD": "S", "SAME": "="}
srecs = []
dpos = {p: i for i, p in enumerate(disp)}
for k in sorted(stock_keys):
    e = ed[ed["key"] == k]
    c = cd[cd["key"] == k]
    hold = {}
    for f2, gg in e.groupby("firm"):
        arr = [0] * len(disp)
        for p, w in zip(gg["period"], gg["w"]):
            arr[dpos[p]] = r4(w * 100, 3)
        hold[f2] = arr
    acts = {}
    for f2, gg in c.groupby("firm"):
        arr = [""] * len(disp)
        for p, s_ in zip(gg["period"], gg["status"]):
            arr[dpos[p]] = st_code.get(s_, "")
        acts[f2] = "".join(x or "." for x in arr)
    srecs.append(dict(k=k, n=name_of.get(k, k), s=sector_of.get(k, "미분류"), px=k in col, h=hold, a=acts))
write_records(os.path.join(DATA, "stocks.json"), srecs)
import moves
from extras import AXES
moves.add(DATA, AXES)   # 첫 화면 자료(sec="moves")

wk_idx = [i for i in pd.Series(np.arange(len(T)), index=T).resample("W-FRI").last().dropna().astype(int)]
wk_idx = [i for i in wk_idx if i >= tix(pd.Timestamp(disp[0]) - pd.Timedelta(days=60))]
if wk_idx[-1] != END:
    wk_idx.append(END)
prec = [dict(dates=[T[i].strftime("%Y-%m-%d") for i in wk_idx])]
for k in sorted(stock_keys | {"SPY", "QQQ"}):
    if k == "SPY":
        vals = spyv[wk_idx]
    elif k == "QQQ":
        vals = qqqv[wk_idx]
    elif k in col:
        vals = P[wk_idx, col[k]]
    else:
        continue
    prec.append(dict(t=k, p=[None if np.isnan(v) else float(f"{v:.4g}") for v in vals]))
write_records(os.path.join(DATA, "prices.json"), prec)
print("firms", len(FIRM), "stocks", len(srecs), "prices", len(prec) - 1, "price cols", len(cols))
