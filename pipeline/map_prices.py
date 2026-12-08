"""CUSIP→티커 매핑(SEC FTD 파일 + OpenFIGI), 섹터(Nasdaq), 일별 수정주가(Yahoo) 수집."""
import datetime as dt, io, json, os, sys, time, zipfile, urllib.request
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from config import UA, DISPLAY_QUARTERS, PRN_AS_SH_MIN_SHARE, PRN_AS_SH_MIN_ROWS

OUT = sys.argv[1] if len(sys.argv) > 1 else "work"
BROWSER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)", "Accept": "application/json"}


def get(url, headers=UA, data=None, timeout=60, tries=4):
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers=headers, data=data)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (404, 400):
                return None
            time.sleep(3 * (a + 1) if e.code != 429 else 30)
        except Exception:
            time.sleep(3 * (a + 1))
    return None


def load_holdings():
    h = pd.read_csv(os.path.join(OUT, "holdings_raw.csv.gz"), dtype={"cusip": str, "putcall": str, "shtype": str})
    h["putcall"] = h["putcall"].fillna("")
    h["shtype"] = h["shtype"].fillna("SH")
    # PRN 오기 보정 (compute.py와 같은 규칙): 공시 전체가 PRN이면 주식으로 취급
    x = h[h["putcall"] == ""].assign(_prn=lambda d: d["shtype"].eq("PRN"))
    g = x.groupby(["firm", "period"])["_prn"].agg(["size", "sum"])
    bad = set(g[(g["size"] >= PRN_AS_SH_MIN_ROWS) & (g["sum"] >= PRN_AS_SH_MIN_SHARE * g["size"])].index)
    if bad:
        m = pd.Series(list(zip(h["firm"], h["period"])), index=h.index).isin(bad) & (h["putcall"] == "") & h["shtype"].eq("PRN")
        h.loc[m, "shtype"] = "SH"
    return h


def ftd_map(start):
    """SEC fails-to-deliver 파일에서 CUSIP→심볼 (최신 우선)."""
    cache = os.path.join(OUT, "ftd_map.json")
    if os.path.exists(cache):
        return json.load(open(cache))
    m = {}
    d = dt.date(start.year, start.month, 1)
    today = dt.date.today()
    months = []
    while d <= today:
        months.append(d)
        d = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    for mo in months:
        for half in "ab":
            url = f"https://www.sec.gov/files/data/fails-deliver-data/cnsfails{mo:%Y%m}{half}.zip"
            raw = get(url)
            time.sleep(0.15)
            if not raw:
                continue
            try:
                z = zipfile.ZipFile(io.BytesIO(raw))
                txt = z.read(z.namelist()[0]).decode("latin-1")
            except Exception:
                continue
            for line in txt.splitlines()[1:]:
                p = line.split("|")
                if len(p) >= 5 and p[1] and p[2]:
                    m[p[1].strip().upper()] = [p[2].strip(), p[4].strip()]
    json.dump(m, open(cache, "w"))
    return m


def openfigi(cusips):
    cache = os.path.join(OUT, "figi_map.json")
    m = json.load(open(cache)) if os.path.exists(cache) else {}
    todo = [c for c in cusips if c not in m]
    print("openfigi todo", len(todo), flush=True)
    for i in range(0, len(todo), 10):
        batch = todo[i:i + 10]
        body = json.dumps([{"idType": "ID_CUSIP", "idValue": c} for c in batch]).encode()
        raw = get("https://api.openfigi.com/v3/mapping", headers={"Content-Type": "application/json"}, data=body)
        time.sleep(2.6)
        if not raw:
            continue
        for c, res in zip(batch, json.loads(raw)):
            data = res.get("data") or []
            us = [x for x in data if x.get("exchCode") == "US"] or data
            if us:
                x = us[0]
                m[c] = [x.get("ticker"), x.get("name"), x.get("securityType2") or x.get("securityType")]
            else:
                m[c] = None
        if i % 200 == 0:
            json.dump(m, open(cache, "w"))
    json.dump(m, open(cache, "w"))
    return m


def nasdaq_meta():
    cache = os.path.join(OUT, "nasdaq_meta.json")
    if os.path.exists(cache):
        return json.load(open(cache))
    meta = {}
    raw = get("https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&offset=0&download=true", headers=BROWSER)
    for r in json.loads(raw)["data"]["rows"]:
        try:
            mcap = float(r.get("marketCap") or 0)
        except ValueError:
            mcap = 0.0
        meta[r["symbol"].replace("/", "-").replace("^", "-P").strip()] = dict(
            name=r["name"], sector=r.get("sector") or "", industry=r.get("industry") or "", mcap=mcap)
    raw = get("https://api.nasdaq.com/api/screener/etf?tableonly=true&limit=10000&download=true", headers=BROWSER)
    if raw:
        for r in json.loads(raw)["data"]["data"]["rows"]:
            meta.setdefault(r["symbol"].strip(), dict(name=r.get("companyName", ""), sector="ETF", industry="ETF", mcap=0))
    json.dump(meta, open(cache, "w"))
    return meta


def yahoo_sym(t):
    return t.replace(".", "-").replace("/", "-").replace(" ", "-")


def yahoo_daily(ticker, p1, p2):
    # 공동 시세 풀과 같은 받는 법(core/data/PRICES.md 2절): query2 → query1, UA는 짧게 'Mozilla/5.0'(긴 UA는 429)
    raw = None
    for host in ("query2", "query1"):
        url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/{yahoo_sym(ticker)}"
               f"?period1={p1}&period2={p2}&interval=1d&events=div,split&includeAdjustedClose=true")
        raw = get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30, tries=2)
        if raw:
            break
    if not raw:
        return None
    try:
        r = json.loads(raw)["chart"]["result"][0]
        ts = r["timestamp"]
        adj = r["indicators"]["adjclose"][0]["adjclose"]
        close = r["indicators"]["quote"][0]["close"]
        s = pd.DataFrame({"date": pd.to_datetime(ts, unit="s").normalize(), "adj": adj, "close": close}).dropna()
        sp = r.get("events", {}).get("splits", {}) or {}
        splits = [[pd.to_datetime(int(v["date"]), unit="s").strftime("%Y-%m-%d"), v["numerator"] / v["denominator"]]
                  for v in sp.values() if v.get("denominator")]
        return s.drop_duplicates("date", keep="last"), splits
    except Exception:
        return None


def main():
    h = load_holdings()
    periods = sorted(h["period"].unique())
    disp = periods[-DISPLAY_QUARTERS:]
    start = dt.date.fromisoformat(disp[0]) - dt.timedelta(days=120)

    # 1) 매핑 대상: 표시기간의 모든 CUSIP
    hd = h[h["period"].isin(disp)].copy()
    cus = sorted(h["cusip"].unique())
    ftd = ftd_map(dt.date.fromisoformat(periods[0]) - dt.timedelta(days=60))
    print("ftd entries", len(ftd), "cusips", len(cus), "ftd hit", sum(c in ftd for c in cus), flush=True)

    # 2) 의미있는 종목(비중 상위)을 정의: 각 운용사-분기 주식 포지션 중 누적 95% 또는 상위 250
    eq = hd[(hd["putcall"] == "") & (hd["shtype"] != "PRN")]
    g = eq.groupby(["firm", "period", "cusip"], as_index=False)["value"].sum()
    g["w"] = g["value"] / g.groupby(["firm", "period"])["value"].transform("sum")
    g = g.sort_values(["firm", "period", "w"], ascending=[True, True, False])
    g["cum"] = g.groupby(["firm", "period"])["w"].cumsum()
    g["rank"] = g.groupby(["firm", "period"]).cumcount() + 1
    sig = g[((g["cum"] - g["w"]) < 0.95) & (g["rank"] <= 250)]
    sig_c = set(sig["cusip"]) | set(hd.loc[hd["putcall"] != "", "cusip"])
    print("significant cusips", len(sig_c), flush=True)

    # 3) FTD에 없는 의미있는 CUSIP은 OpenFIGI로
    figi = openfigi(sorted(c for c in sig_c if c not in ftd))
    cmap = {}
    for c in cus:
        if c in figi and figi[c] and figi[c][0]:
            cmap[c] = dict(ticker=figi[c][0], src="figi", sectype=figi[c][2] or "")
        elif c in ftd:
            cmap[c] = dict(ticker=ftd[c][0], src="ftd", sectype="")
    meta = nasdaq_meta()
    print("nasdaq meta", len(meta), flush=True)
    # FTD는 클래스주를 붙여 씀 (BRKB → BRK-B)
    for c, v in cmap.items():
        t = v["ticker"]
        if t not in meta and len(t) >= 3 and f"{t[:-1]}-{t[-1]}" in meta:
            v["ticker"] = f"{t[:-1]}-{t[-1]}"
    json.dump(cmap, open(os.path.join(OUT, "cusip_ticker.json"), "w"))

    # 4) 주가: 의미있는 종목 + 기준 지수 ETF (SPY=S&P500, QQQ=나스닥100) — 항상 받음
    tickers = sorted({cmap[c]["ticker"] for c in sig_c if c in cmap} | {"SPY", "QQQ"})
    p1 = int(dt.datetime.combine(start, dt.time()).timestamp())
    p2 = int(time.time())
    pdir = os.path.join(OUT, "prices")
    os.makedirs(pdir, exist_ok=True)
    todo = [t for t in tickers if not os.path.exists(os.path.join(pdir, yahoo_sym(t) + ".csv"))]
    print("price tickers", len(tickers), "todo", len(todo), flush=True)

    def job(t):
        res = yahoo_daily(t, p1, p2)
        path = os.path.join(pdir, yahoo_sym(t) + ".csv")
        if res is not None and len(res[0]):
            res[0].to_csv(path, index=False)
            if res[1]:
                json.dump(res[1], open(path[:-4] + ".splits.json", "w"))
        else:
            open(path, "w").write("date,adj,close\n")
        time.sleep(0.25)
    with ThreadPoolExecutor(4) as ex:
        for i, _ in enumerate(ex.map(job, todo)):
            if i % 200 == 0:
                print("prices", i, flush=True)
    ok = sum(1 for t in tickers if os.path.getsize(os.path.join(pdir, yahoo_sym(t) + ".csv")) > 20)
    print("prices ok", ok, "/", len(tickers))



# ---------------------------------------------------------------- 기업 정보 (Finviz)
# usage: python3 map_prices.py WORK companies SITE_DIR
#   WORK/company_cache.json 을 캐시로 쓰고(없으면 새로), 새 종목·최근 분기 관련 종목만 다시 받아
#   SITE_DIR/data/company.json 을 만든다. 한글 요약(ko, ind_ko)은 캐시에 있으면 그대로 유지.
FV_FIELDS = {"Market Cap": "mcap", "Sales": "sales", "Income": "income", "EPS (ttm)": "eps",
             "P/E": "pe", "Forward P/E": "fpe", "Dividend TTM": "div", "Profit Margin": "pm", "ROE": "roe",
             "Sales Y/Y TTM": "sales_yoy", "EPS Y/Y TTM": "eps_yoy", "Employees": "employees",
             "Earnings": "earnings", "Index": "index"}
FV_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
         "Accept-Language": "en-US,en;q=0.9"}


def finviz_quote(t):
    import html as _h, re as _re
    raw = get(f"https://finviz.com/quote.ashx?t={t}&p=d", headers=FV_UA, timeout=40, tries=3)
    if not raw:
        return None
    s = raw.decode("utf-8", "ignore")
    if "snapshot-td" not in s:
        return None
    cl = lambda x: _h.unescape(_re.sub("<[^>]+>", "", x)).strip()
    rec = {"k": t}
    m = _re.search(r'quote-header_ticker-wrapper_company[^>]*>\s*(?:<a[^>]*>)?([^<]+)<', s)
    rec["name"] = cl(m.group(1)) if m else ""
    for key, pat in (("sector", r'f=sec_[a-z]+"[^>]*>([^<]+)<'), ("industry", r'f=industry_[a-z]+"[^>]*title="([^"]+)"'),
                     ("country", r'f=geo_[a-z]+"[^>]*>([^<]+)<')):
        m = _re.search(pat, s)
        rec[key] = _h.unescape(m.group(1)).strip() if m else ""
    rec["etf"] = 'data-isetf="true"' in s
    m = _re.search(r'quote_profile-bio[^>]*>(.*?)</div>', s, _re.S)
    desc = cl(m.group(1)) if m else ""
    rec["desc_en"] = desc[:600]
    pairs = _re.findall(r'<td[^>]*snapshot-td[^>]*>(.*?)</td>\s*<td[^>]*snapshot-td[^>]*>(.*?)</td>', s, _re.S)
    seen = set()
    for a, b in pairs:
        a = cl(a)
        if a in FV_FIELDS and a not in seen:
            seen.add(a)
            rec[FV_FIELDS[a]] = cl(b)
        elif a == "EPS next Y" and "eps_next_y" not in rec:
            rec["eps_next_y"] = cl(b)  # 첫 번째 'EPS next Y' = 다음 해 EPS 추정치(달러)
    return rec


def companies(work, site):
    import re as _re
    cache_p = os.path.join(work, "company_cache.json")
    cache = {r["k"]: r for r in json.load(open(cache_p))} if os.path.exists(cache_p) else {}
    stocks = json.load(open(os.path.join(site, "data", "stocks.json")))
    is_t = lambda k: not _re.fullmatch(r"[0-9A-Z]{9}", k) or _re.fullmatch(r"[A-Z]{1,5}(-[A-Z])?", k)
    keys = [r["k"] for r in stocks if is_t(r["k"])]
    pri = {r["k"] for r in stocks if is_t(r["k"]) and (any((v[-1] or 0) >= 0.5 for v in r["h"].values())
           or any(a[-1:] in ("N", "S") for a in r["a"].values()))}
    today = dt.date.today()
    def stale(k):
        c = cache.get(k)
        if not c:
            return True
        if c.get("status") == "notfound":
            return (today - dt.date.fromisoformat(c["fetched"])).days > 180
        return k in pri and (today - dt.date.fromisoformat(c["fetched"])).days > 60
    todo = sorted([k for k in keys if stale(k)], key=lambda k: (k not in pri, k))
    print("company todo", len(todo), "of", len(keys), "(priority", len(pri), ")", flush=True)
    for i, k in enumerate(todo):
        rec = finviz_quote(k)
        old = cache.get(k, {})
        if rec:
            for keep in ("ko", "ind_ko"):
                if old.get(keep):
                    rec[keep] = old[keep]
            rec.update(status="ok", fetched=today.isoformat())
            cache[k] = rec
        elif not old or old.get("status") == "notfound":
            cache[k] = {"k": k, "status": "notfound", "fetched": today.isoformat()}
        time.sleep(1.2)
        if i % 50 == 0:
            print("companies", i, flush=True)
            _write_records(cache_p, sorted(cache.values(), key=lambda r: r["k"]))
    _write_records(cache_p, sorted(cache.values(), key=lambda r: r["k"]))
    ko_p = os.path.join(work, "company_ko.json")  # 한글 요약을 따로 받은 경우 합치기
    if os.path.exists(ko_p):
        for r in json.load(open(ko_p)):
            if r.get("k") in cache and cache[r["k"]].get("status") == "ok":
                cache[r["k"]].update({x: r[x] for x in ("ko", "ind_ko") if r.get(x)})
        _write_records(cache_p, sorted(cache.values(), key=lambda r: r["k"]))
    write_company_app(cache, keys, site)
    _write_company_csv(cache, os.path.join(work, "13f_company_info.csv"))  # 구글 드라이브 저장용 표


def _app_company(c, cut=300):
    """앱용 레코드 (DESIGN §5-3): 캐시 전용 칸(status·fetched) 빼고 asof 추가.
    한글 요약(ko)이 있으면 desc_en을 빼고, 없으면 desc_en을 cut자(기본 300)로 자른다. 캐시는 그대로."""
    r = {}
    for x, v in c.items():
        if x in ("status", "fetched"):
            continue
        if x == "desc_en":
            if c.get("ko") or not v:
                continue
            v = v if len(v) <= cut else v[:cut - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        r[x] = v
    r["asof"] = c["fetched"]
    return r


def write_company_app(cache, keys, site, limit=1_000_000):
    """앱용 company.json. 1MB를 넘으면 한글 요약 없는 종목의 영문 소개를 200 → 120자로 더 줄인다."""
    path = os.path.join(site, "data", "company.json")
    for cut in (300, 200, 120):
        out = [_app_company(cache[k], cut) for k in keys if k in cache and cache[k].get("status") == "ok"]
        _write_records(path, out)
        if os.path.getsize(path) <= limit:
            break
    print("company.json", len(out), "records,", os.path.getsize(path) // 1024, "KB; missing ko",
          sum(1 for r in out if not r.get("ko")))


def _write_company_csv(cache, path):
    """구글 드라이브에 올릴 표(한글 머리글)."""
    import csv
    cols = [("k", "티커"), ("name", "회사명"), ("ind_ko", "업종(한글)"), ("ko", "무엇을 하는 회사(한글 요약)"), ("sector", "섹터"),
            ("industry", "업종(영문)"), ("country", "국가"), ("etf", "ETF"), ("mcap", "시가총액"), ("sales", "매출(최근 1년)"),
            ("income", "순이익(최근 1년)"), ("eps", "EPS(최근 1년)"), ("eps_next_y", "EPS 내년 예상"), ("pe", "PER"), ("fpe", "선행 PER"),
            ("div", "배당(1년)"), ("pm", "순이익률"), ("roe", "ROE"), ("sales_yoy", "매출 증가율(1년)"), ("eps_yoy", "EPS 증가율(1년)"),
            ("employees", "직원 수"), ("earnings", "다음 실적 발표"), ("fetched", "기준일")]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([h for _, h in cols] + ["Finviz 링크"])
        for k in sorted(cache):
            r = cache[k]
            if r.get("status") != "ok":
                continue
            w.writerow([("예" if r.get(c) else "") if c == "etf" else r.get(c, "") for c, _ in cols]
                       + [f"https://finviz.com/quote.ashx?t={k}"])


def _write_records(path, recs):
    with open(path, "w") as fh:
        fh.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in recs) + "\n]\n")

if __name__ == "__main__":
    if len(sys.argv) > 3 and sys.argv[2] == "companies":
        companies(sys.argv[1], sys.argv[3])
    else:
        main()
