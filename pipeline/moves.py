"""첫 화면 자료: 분기·묶음마다 종목별로 주식을 늘린 곳과 줄인 곳의 수, 비중 변화 합계, 세 축 비중.

data/stocks.json(구루별 비중 h, 매매 상태 a)과 stats.json의 묶음만 읽어 stats.json에 sec="moves" 한 줄을 넣는다.
  python3 pipeline/moves.py            # 이 저장소 data/를 다시 씀(compute.py도 마지막에 부름)
- 늘린 곳 = 상태 N·A, 줄인 곳 = R·S (주식 수가 2% 넘게 변한 곳 — quarter.buy10·brief.cards와 같은 기준)
- 비중 변화 합계(%p)는 extras.conviction의 score와 같은 셈. 주가 변화가 섞인다.
- 순서: 움직인 곳(늘린 곳 + 줄인 곳)이 많은 순, 같으면 비중 변화가 큰 순. 화면은 앞 13종목을 순증 순으로 세운다.
"""
import json
import os
import sys

KEEP = 40      # 분기·묶음마다 남길 종목 수(첫 화면 13 + 눌러서 보는 나머지)
MIN_MOVES = 3  # 움직인 곳이 이보다 적은 종목은 뺌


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
            out.append([r["k"], r["n"], up, dn, round(score, 2)])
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
    pens = {"nps", "cppib"}
    groups = {"all": [f["id"] for f in info["firms"] if f["id"] not in pens]}
    groups.update({g: v for g, v in (info.get("groups") or {}).items() if v})
    q = {}
    for i, p in enumerate(info["periods"]):
        if i:
            q[p] = {g: dict(rows=rows_for(stocks, i, ids), axes=axes_for(stocks, i, ids, axes)) for g, ids in groups.items()}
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
