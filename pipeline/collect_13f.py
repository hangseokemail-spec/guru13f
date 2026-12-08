"""SEC EDGAR에서 20개 운용사의 13F 보유내역을 받아 holdings_raw.csv.gz로 저장."""
import csv, datetime as dt, gzip, json, os, re, sys, time, urllib.request
import xml.etree.ElementTree as ET
from config import FIRMS, UA, HISTORY_QUARTERS

OUT = sys.argv[1] if len(sys.argv) > 1 else "work"
CACHE = os.path.join(OUT, "cache")
os.makedirs(CACHE, exist_ok=True)
_last = [0.0]


def fetch(url, cache=True):
    key = os.path.join(CACHE, re.sub(r"[^A-Za-z0-9._-]", "_", url.split("://", 1)[1])[-180:])
    if cache and os.path.exists(key):
        return open(key, "rb").read()
    for attempt in range(5):
        wait = 0.12 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                data = r.read()
            if cache:
                open(key, "wb").write(data)
            return data
        except Exception as e:
            if attempt == 4:
                raise
            time.sleep(2 * (attempt + 1))


def quarter_ends(today=None, n=HISTORY_QUARTERS):
    """마감(분기말+45일)이 지난 최근 n개 분기말 날짜."""
    today = today or dt.date.today()
    y, q = today.year, (today.month - 1) // 3  # q: 직전 분기 번호(0이면 작년 4분기)
    res = []
    while len(res) < n:
        if q == 0:
            y, q = y - 1, 4
        mm = q * 3
        d = dt.date(y, mm, {3: 31, 6: 30, 9: 30, 12: 31}[mm])
        q -= 1
        if d + dt.timedelta(days=45) <= today:
            res.append(d)
    return sorted(x.isoformat() for x in res)


def list_13f(cik):
    d = json.loads(fetch(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", cache=False))
    tables = [d["filings"]["recent"]]
    for f in d["filings"].get("files", []):
        tables.append(json.loads(fetch("https://data.sec.gov/submissions/" + f["name"])))
    out = []
    for t in tables:
        for form, fd, rd, acc in zip(t["form"], t["filingDate"], t["reportDate"], t["accessionNumber"]):
            if form in ("13F-HR", "13F-HR/A"):
                out.append(dict(form=form, filed=fd, period=rd, acc=acc))
    return out


def strip_ns(root):
    for el in root.iter():
        if "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def filing_docs(cik, acc):
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/"
    idx = json.loads(fetch(base + "index.json"))
    items = idx["directory"]["item"]
    xmls = [i for i in items if i["name"].lower().endswith(".xml")]
    primary = next((i for i in xmls if i["name"].lower() == "primary_doc.xml"), None)
    others = [i for i in xmls if i is not primary]
    info = max(others, key=lambda i: int(i.get("size") or 0)) if others else None
    p = strip_ns(ET.fromstring(fetch(base + primary["name"]))) if primary else None
    it = strip_ns(ET.fromstring(fetch(base + info["name"]))) if info else None
    return p, it


def amendment_type(primary):
    if primary is None:
        return None
    el = primary.find(".//amendmentType")
    return el.text.strip().upper() if el is not None and el.text else None


def other_manager_seq(primary, needle):
    seqs = set()
    for om in primary.iter("otherManager2"):
        seq = om.findtext("sequenceNumber")
        name = om.findtext(".//name") or ""
        if needle.upper() in name.upper() and seq:
            seqs.add(seq.strip())
    return seqs


def rows_from(info, filed, keep_seq=None):
    mult = 1000 if filed < "2023-01-03" else 1
    rows = []
    for t in info.iter("infoTable"):
        om = (t.findtext("otherManager") or "").replace(" ", ",")
        if keep_seq is not None:
            if not (set(x for x in om.split(",") if x) & keep_seq):
                continue
        rows.append(dict(
            cusip=(t.findtext("cusip") or "").strip().upper(),
            issuer=(t.findtext("nameOfIssuer") or "").strip(),
            cls=(t.findtext("titleOfClass") or "").strip(),
            value=float(t.findtext("value") or 0) * mult,
            shares=float(t.findtext(".//sshPrnamt") or 0),
            shtype=(t.findtext(".//sshPrnamtType") or "").strip(),
            putcall=(t.findtext("putCall") or "").strip().upper(),
        ))
    return rows


def collect():
    periods = quarter_ends()
    pset = set(periods)
    log = []
    all_rows = []
    for f in FIRMS:
        got = {}
        for cik, start, end in f["ciks"]:
            filings = list_13f(cik)
            for per in sorted({x["period"] for x in filings}):
                if per not in pset or (start and per < start) or (end and per > end):
                    continue
                fs = sorted([x for x in filings if x["period"] == per], key=lambda x: (x["filed"], x["acc"]))
                origs = [x for x in fs if x["form"] == "13F-HR"]
                base = origs[-1] if origs else None
                adds = []
                for a in [x for x in fs if x["form"] == "13F-HR/A"]:
                    p, _ = filing_docs(cik, a["acc"])
                    at = amendment_type(p)
                    if at and "RESTATEMENT" in at and (base is None or a["filed"] >= base["filed"]):
                        base, adds = a, []
                    elif at and "NEW" in at:
                        adds.append(a)
                if base is None:
                    continue
                rows = []
                for x in [base] + adds:
                    p, info = filing_docs(cik, x["acc"])
                    keep = None
                    if f.get("via_other_manager") and cik == f["ciks"][-1][0] and len(f["ciks"]) > 1:
                        keep = other_manager_seq(p, f["via_other_manager"])
                        if not keep:
                            log.append(f"{f['id']} {per}: other manager not found")
                            continue
                    if info is None:
                        continue
                    rows += rows_from(info, x["filed"], keep)
                got[per] = dict(rows=rows, filed=base["filed"], acc=base["acc"], cik=cik)
        for per, g in sorted(got.items()):
            for r in g["rows"]:
                r.update(firm=f["id"], period=per, filed=g["filed"])
                all_rows.append(r)
        missing = [p for p in periods if p not in got]
        log.append(f"{f['id']}: {len(got)}/{len(periods)} quarters; missing={missing}")
        print(log[-1], flush=True)
    cols = ["firm", "period", "filed", "cusip", "issuer", "cls", "value", "shares", "shtype", "putcall"]
    with gzip.open(os.path.join(OUT, "holdings_raw.csv.gz"), "wt", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in all_rows:
            w.writerow({k: r[k] for k in cols})
    json.dump(dict(periods=periods, log=log, built=dt.datetime.now(dt.timezone.utc).isoformat()),
              open(os.path.join(OUT, "collect_meta.json"), "w"), ensure_ascii=False, indent=1)
    print("rows", len(all_rows))


if __name__ == "__main__":
    collect()
