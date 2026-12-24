"""첫 화면 자료: 분기·묶음마다 종목별로 주식을 늘린 곳과 줄인 곳의 수, 비중 변화 합계, 세 축 비중.

data/stocks.json(구루별 비중 h, 매매 상태 a)과 stats.json의 묶음만 읽어 stats.json에 sec="moves" 한 줄을 넣는다.
  python3 pipeline/moves.py            # 이 저장소 data/를 다시 씀(compute.py도 마지막에 부름)
- 늘린 곳 = 상태 N·A, 줄인 곳 = R·S (주식 수가 2% 넘게 변한 곳 — quarter.buy10·brief.cards와 같은 기준)
- 비중 변화 합계(%p)는 extras.conviction의 score와 같은 셈. 주가 변화가 섞인다.
- 순서: 움직인 곳(늘린 곳 + 줄인 곳)이 많은 순, 같으면 비중 변화가 큰 순. 화면은 앞 13종목을 순증 순으로 세운다.
"""
import gzip
import json
import os
import sys

KEEP = 40      # 분기·묶음마다 남길 종목 수(첫 화면 13 + 눌러서 보는 나머지)
MIN_MOVES = 3  # 움직인 곳이 이보다 적은 종목은 뺌
# 한 회사로 합쳐 세는 주식 종류: 남길 티커 → (합칠 티커, 두 종류의 CUSIP). 같은 구루는 한 번만 센다(석스님 화면, 12/24)
PAIRS = {"GOOGL": ("GOOG", ("02079K305", "02079K107"))}


def status(a, b):
    """주식 수 a → b의 상태. 2% 넘게 변해야 늘림·줄임"""
    if not a and not b:
        return "."
    if not a:
        return "N"
    if not b:
        return "S"
    return "A" if b / a > 1.02 else "R" if b / a < 0.98 else "="


def merge_pairs(stocks, periods, hold_dir):
    """PAIRS의 두 종류를 한 줄로. 한 종류만 가진 분기는 그 상태를, 둘 다 가진 분기는 주식 수를 더해 다시 판정한다."""
    by = {r["k"]: r for r in stocks}
    cache = {}

    def shares(p, f, cusips):
        if p not in cache:
            with gzip.open(os.path.join(hold_dir, p + ".json.gz"), "rt", encoding="utf-8") as fp:
                cache[p] = json.load(fp)
        rows = (cache[p].get(f) or {}).get("rows", {})
        return sum((rows.get(c) or [0, 0])[1] for c in cusips)

    for k, (k2, cusips) in PAIRS.items():
        if k not in by or k2 not in by:
            continue
        x, y = by[k], by[k2]
        n = len(periods)
        h, a = {}, {}
        for f in set(x["h"]) | set(y["h"]):
            h[f] = [(u or 0) + (v or 0) for u, v in zip(x["h"].get(f) or [0] * n, y["h"].get(f) or [0] * n)]
        for f in set(x["a"]) | set(y["a"]):
            s = ""
            for i in range(n):
                c, d = (r["a"].get(f, "." * n)[i] for r in (x, y))
                if c == "." or d == "." or i == 0:
                    s += d if c == "." else c
                else:
                    s += status(shares(periods[i - 1], f, cusips), shares(periods[i], f, cusips))
            a[f] = s
        stocks = [r for r in stocks if r["k"] not in (k, k2)] + [dict(x, h=h, a=a, pair=k2)]
    return stocks


def rows_for(stocks, i, ids):
    ids = set(ids)
    out = []
    for r in stocks:
        if r["s"] == "ETF":
            continue
        up = dn = 0
        score = 0.0
        for f in ids & (set(r["h"]) | set(r["a"])):
            h = r["h"].get(f)
            w0, w1 = ((h[i - 1] or 0), (h[i] or 0)) if h else (0, 0)
            st = r["a"][f][i] if f in r["a"] else "."
            up += st in "NA"
            dn += st in "RS"
            if abs(w1 - w0) < 0.1 and w0 > 0 and w1 > 0:
                continue
            score += w1 - w0
        if up + dn >= MIN_MOVES:
            out.append([r["k"], r["n"], up, dn, round(score, 2)] + ([r["pair"]] if r.get("pair") else []))
    out.sort(key=lambda x: (-(x[2] + x[3]), -abs(x[4]), x[0]))
    return out[:KEEP]


def axes_for(stocks, i, ids, axes):
    out = []
    for key, (label, tks) in axes.items():
        t = [0.0, 0.0]
        for r in stocks:
            if r["k"] in tks:
                for f in ids:
                    h = r["h"].get(f)
                    if h:
                        t[0] += h[i - 1] or 0
                        t[1] += h[i] or 0
        a, b = t[0] / len(ids) / 100, t[1] / len(ids) / 100
        out.append([key, label, round(b, 4), round(b - a, 4)])
    return out


def add(data_dir, axes):
    stocks = json.load(open(os.path.join(data_dir, "stocks.json"), encoding="utf-8"))
    path = os.path.join(data_dir, "stats.json")
    stats = [r for r in json.load(open(path, encoding="utf-8")) if r.get("sec") != "moves"]
    info = next(r for r in stats if r["sec"] == "info")
    merged = merge_pairs(stocks, info["periods"], os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "selection", "db", "holdings"))
    pens = {"nps", "cppib"}
    groups = {"all": [f["id"] for f in info["firms"] if f["id"] not in pens]}
    groups.update({g: v for g, v in (info.get("groups") or {}).items() if v})
    q = {}
    for i, p in enumerate(info["periods"]):
        if i:
            q[p] = {g: dict(rows=rows_for(merged, i, ids), axes=axes_for(stocks, i, ids, axes)) for g, ids in groups.items()}
    stats.append(dict(sec="moves", q=q))
    with open(path, "w", encoding="utf-8") as fp:
        fp.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in stats) + "\n]\n")
    return q


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    from extras import AXES
    res = add(os.path.join(here, "..", "data"), AXES)
    last = max(res)
    print(last, [(r[0], r[2], r[3], r[4]) for r in res[last]["all"]["rows"][:13]], res[last]["all"]["axes"])
