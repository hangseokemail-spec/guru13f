#!/usr/bin/env python3
"""구루 선정용 분할 달력(12/22 다7) — 야후 분할 기록에서 효력일과 배수를 받아 selection/db/splits.json에 덧붙인다.

  python3 selection/splits.py [--latest 2026-09-30]

대상: 어느 분기든 같은 공시자의 주식 수 중앙값이 분할 배수(6% 안)로 바뀌고 가격도 그 반대로 움직인 CUSIP — 후보일 뿐이라 달력과 맞아야만 rank13f가 쓴다.
모양: {"cusip": {"t": 티커, "at": 확인한 날, "sp": [[효력일, 배수], …]}}. sp가 빈 목록이면 '확인했는데 분할 없음'(주식을 더 산 것), 파일에 없으면 '모름'.
"""
import datetime as dt
import io
import json
import os
import statistics as st
import sys
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rank13f as R  # noqa: E402

PATH = os.path.join(R.DB, 'splits.json')
MIN_W = 0.003
TYP = [1.5, 2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50]
TYP += [1 / x for x in TYP]


def candidates(per, Q):
    P = {p: R.prices(Q[p]) for p in per}
    tot = {p: {f: sum(v for v, _, _ in rec['rows'].values()) or 1 for f, rec in Q[p].items()} for p in per}
    out = {}
    for a, b in zip(per, per[1:]):
        for c in P[a]:
            if c not in P[b] or P[a][c] <= 0:
                continue
            if max(rec['rows'][c][0] / tot[a][f] for f, rec in Q[a].items() if c in rec['rows']) < MIN_W:
                continue   # 어느 공시자에게도 0.3% 미만 — 수익률에 거의 안 닿음
            s = [Q[b][f]['rows'][c][1] / Q[a][f]['rows'][c][1] for f in Q[a] if f in Q[b] and c in Q[a][f]['rows'] and c in Q[b][f]['rows'] and Q[a][f]['rows'][c][1]]
            if not s:
                continue
            r, m = P[b][c] / P[a][c], st.median(s)
            k = min(TYP, key=lambda x: abs(m / x - 1))
            if not (0.4 < r < 2.5) or (abs(m / k - 1) < 0.06 and 0.55 < r * k < 1.8 and not 0.8 < r < 1.25):
                out.setdefault(c, []).append(b)
    return out


def tickers(cus, first):
    """CUSIP → 티커. SEC 결제 실패 파일(달마다 첫 묶음, 새것 우선)."""
    y, m = int(first[:4]), int(first[5:7])
    ms, t = [], dt.date.today()
    while (y, m) <= (t.year, t.month):
        ms.append(f'{y}{m:02d}')
        y, m = y + (m == 12), m % 12 + 1

    def one(mo):
        try:
            z = zipfile.ZipFile(io.BytesIO(R.get(f'https://www.sec.gov/files/data/fails-deliver-data/cnsfails{mo}a.zip', tries=2)))
            return {p[1].strip().upper(): p[2].strip() for p in (ln.split('|') for ln in z.read(z.namelist()[0]).decode('latin-1').splitlines()[1:]) if len(p) > 2 and p[1].strip().upper() in cus and p[2].strip()}
        except Exception:  # noqa: BLE001  아직 안 나온 달
            return {}
    out = {}
    with ThreadPoolExecutor(4) as ex:
        for d in ex.map(one, ms):
            out.update(d)
    return out


def yahoo(t):
    for i in range(3):
        try:
            u = f'https://query{1 + i % 2}.finance.yahoo.com/v8/finance/chart/{t}?period1=1577836800&period2={int(time.time())}&interval=3mo&events=split'
            r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20))['chart']['result'][0]
            sp = ((r.get('events') or {}).get('splits') or {}).values()
            return sorted([dt.datetime.fromtimestamp(int(v['date']), dt.timezone.utc).date().isoformat(), v['numerator'] / v['denominator']] for v in sp if v.get('denominator'))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(3 * (i + 1))
        except Exception:  # noqa: BLE001
            time.sleep(2 * (i + 1))
    return None


def main():
    latest = sys.argv[sys.argv.index('--latest') + 1] if '--latest' in sys.argv else '2026-09-30'
    per = R.qends(R.prev_q(latest, max(R.WINDOWS)), latest)
    Q = {p: R.load_q(p) for p in per}
    cand = candidates(per, Q)
    old = json.load(open(PATH, encoding='utf-8')) if os.path.exists(PATH) else {}
    ask = {c for c in cand if c not in old or max(cand[c]) > old[c]['at']}
    tick = {**{c: v['t'] for c, v in old.items()}, **(tickers(ask, per[0]) if ask else {})}
    todo = [c for c in ask if tick.get(c)]
    with ThreadPoolExecutor(4) as ex:
        got = dict(zip(todo, ex.map(lambda c: yahoo(tick[c].replace('/', '-').replace('.', '-').replace(' ', '-')), todo)))
    at = dt.date.today().isoformat()
    for c, sp in got.items():
        if sp is not None:
            old[c] = {**{k: v for k, v in old.get(c, {}).items() if k in ('man', 'src')}, 't': tick[c], 'at': at, 'sp': sp}
    json.dump(dict(sorted(old.items())), open(PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print(f'후보 {len(cand)} · 티커 모름 {sum(c not in tick for c in cand)} · 물음 {len(todo)} · 받음 {sum(v is not None for v in got.values())} · 분할 있음 {sum(bool(v["sp"]) for v in old.values())}')


if __name__ == '__main__':
    main()
