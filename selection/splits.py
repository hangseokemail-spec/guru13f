#!/usr/bin/env python3
"""구루 선정용 분할 달력(12/22 다7) — 야후 분할 기록에서 효력일과 배수를 받아 selection/db/splits.json에 덧붙인다.

  python3 selection/splits.py [--latest 2026-09-30]
  python3 selection/splits.py check [--latest 2026-09-30]   # 달력을 13F 값과 맞춰 봄 → selection/db/splits_ok.json

대상: 어느 분기든 같은 공시자의 주식 수 중앙값이 분할 배수(6% 안)로 바뀌고 가격도 그 반대로 움직인 CUSIP — 후보일 뿐이라 달력과 맞아야만 rank13f가 쓴다.
모양: {"cusip": {"t": 티커, "at": 확인한 날, "sp": [[효력일, 배수], …]}}. sp가 빈 목록이면 '확인했는데 분할 없음'(주식을 더 산 것), 파일에 없으면 '모름'.
"""
import bisect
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
OK = os.path.join(R.DB, 'splits_ok.json')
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


def daily(t):
    """(회사 이름, [[날짜, 분할 반영 종가], …]) — 못 받으면 (None, [])."""
    for i in range(3):
        try:
            u = f'https://query{1 + i % 2}.finance.yahoo.com/v8/finance/chart/{t}?period1=1609459200&period2={int(time.time())}&interval=1d'
            r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20))['chart']['result'][0]
            px = [[dt.datetime.fromtimestamp(d, dt.timezone.utc).date().isoformat(), c] for d, c in zip(r['timestamp'], r['indicators']['quote'][0]['close']) if c]
            return r['meta'].get('longName') or r['meta'].get('shortName'), px
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, []
            time.sleep(3 * (i + 1))
        except Exception:  # noqa: BLE001
            time.sleep(2 * (i + 1))
    return None, []


def implied(px, a, b, raw):
    """13F 분기말 값의 비율(raw)과 야후 분할 반영 종가의 비율로 그 사이 실제 배수를 셈. 종가가 없으면 None."""
    def at(d):
        i = bisect.bisect_right([x[0] for x in px], d) - 1
        return px[i][1] if i >= 0 and (dt.date.fromisoformat(d) - dt.date.fromisoformat(px[i][0])).days <= 8 else None
    x, y = at(a), at(b)
    return y / x / raw if x and y and raw else None


def judge(k, imp, tol=0.04):
    """달력 배수 k와 실제 배수 imp가 맞으면 'ok', 어긋나면 'bad', 종가가 없으면 'hold'. 배수가 1에 가까우면 허용 폭도 좁힌다(1.02배를 4%로 재면 분할이 없어도 맞다고 나온다)."""
    tol = min(tol, abs(k - 1) / 3) if k != 1 else tol
    return 'hold' if imp is None else 'ok' if abs(imp / k - 1) < tol else 'bad'


def check(latest):
    """옛 보정과 달력의 답이 다른 (종목, 분기)마다 달력이 맞는지 본다. 한 분기라도 어긋난 종목은 bad, 종가가 없는 종목은 hold(옛 보정 그대로)."""
    per = R.qends(R.prev_q(latest, max(R.WINDOWS)), latest)
    Q = {p: R.load_q(p) for p in per}
    P = {p: R.prices(Q[p]) for p in per}
    cal = json.load(open(PATH, encoding='utf-8'))
    sp = {c: v['sp'] + v.get('man', []) for c, v in cal.items()}
    diff = {}
    for a, b in zip(per, per[1:]):
        x, y = R.ratios(Q[a], Q[b], P[a], P[b]), R.ratios(Q[a], Q[b], P[a], P[b], sp, (a, b))
        for c in set(x) | set(y):
            if abs(x.get(c, 0) - y.get(c, 0)) > 1e-9:
                diff.setdefault(c, []).append((a, b, x.get(c), y.get(c)))
    with ThreadPoolExecutor(4) as ex:
        D = dict(zip(diff, ex.map(lambda c: daily(cal[c]['t'].replace('/', '-').replace('.', '-').replace(' ', '-')), diff)))
    out = {'at': dt.date.today().isoformat(), 'latest': latest, 'ok': {}, 'bad': {}, 'hold': {}}
    for c, qs in diff.items():
        name, px = D[c]
        seen = []
        for a, b, old, new in qs:
            k = 1.0
            for d, f in sp[c]:
                k *= f if a < d <= b else 1
            imp = implied(px, a, b, P[b][c] / P[a][c])
            seen.append({'q': b, 'k': round(k, 4), 'imp': imp and round(imp, 3), 'old': old and round(old, 3), 'new': new and round(new, 3), 'r': judge(k, imp)})
        rs = {s['r'] for s in seen}
        g = 'bad' if 'bad' in rs else 'hold' if 'hold' in rs else 'ok'
        out[g][c] = {'t': cal[c]['t'], 'name13f': next(q['rows'][c][2] for q in Q[qs[0][0]].values() if c in q['rows']), 'yahoo': name, 'sp': sp[c], 'seen': seen}
    old = json.load(open(OK, encoding='utf-8')) if os.path.exists(OK) else {}
    for g in ('ok', 'bad'):   # 야후를 못 받은 날이 이미 확인한 답을 지우지 않게
        for c, v in old.get(g, {}).items():
            if c in out['hold'] and v['sp'] == out['hold'][c]['sp']:
                del out['hold'][c]
                out[g][c] = v
    json.dump({k: dict(sorted(v.items())) if isinstance(v, dict) else v for k, v in out.items()}, open(OK, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"확인 {len(out['ok'])} · 달력 틀림 {[(v['t'], v['name13f'], v['yahoo']) for v in out['bad'].values()]} · 확인 못 함 {[v['t'] for v in out['hold'].values()]}")


def main():
    latest = sys.argv[sys.argv.index('--latest') + 1] if '--latest' in sys.argv else '2026-09-30'
    if 'check' in sys.argv[1:]:
        return check(latest)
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
