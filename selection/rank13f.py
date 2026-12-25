#!/usr/bin/env python3
"""구루 선정 — 성과 순위 (선생님 기준 2026-11-28, selection/RULES.md).

후보(selection/candidates.json)마다 SEC 13F-HR 보유 종목을 모아
'분기 초 보유 비중 그대로 한 분기 들고 있었다면' 수익률을 분기마다 계산하고,
직전 1·4·12·20개 분기 성과 상위 10곳씩 뽑아 30곳을 고른다(2026-12-08 석스님 "20개 아니라 30개 보자" — 옛 5곳씩 20곳).

가격은 따로 받지 않는다. 13F의 '분기 말 평가액 ÷ 주식 수'가 그 분기 말 가격이므로,
같은 CUSIP을 가진 모든 후보 공시의 중앙값을 그 분기 말 가격으로 쓴다(한 곳의 단위 실수에 흔들리지 않게).

쓰기:
  python3 selection/rank13f.py fetch            # SEC에서 받아 selection/db/holdings/<분기>.json.gz 저장(있는 분기는 건너뜀)
  python3 selection/splits.py [--latest 2026-09-30]          # 분할 달력(야후) → selection/db/splits.json
  python3 selection/splits.py check [--latest 2026-09-30]    # 달력을 13F 값과 맞춰 봄 → selection/db/splits_ok.json(순위가 쓰는 목록)
  python3 selection/rank13f.py rank --shadow                  # 분할 달력으로 고친 순위를 db/shadow/에만
  python3 selection/rank13f.py rank [--latest 2026-09-30]   # 순위·선정 → selection/db/ranks/<분기>.json, history.jsonl에 한 줄 더함
기록은 지우지 않는다(db/ 아래는 덧붙이기만).
"""
import gzip, json, os, re, sys, time, threading, statistics as stt
import urllib.request, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'db')
UA = 'PersonalResearch sp500-filings contact@example.com'
WINDOWS = [1, 4, 12, 20]
PICK = 10   # 2026-12-08 석스님 30곳 — 7곳씩이면 30곳 중 16곳이 채움이라 성과로 뽑힌 곳이 적어 10곳씩(옛 5)
TOTAL = 30  # 옛 20

# ---------- 분기 ----------
def qends(first, last):
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while True:
        d = {3: '03-31', 6: '06-30', 9: '09-30', 12: '12-31'}[m]
        p = f'{y}-{d}'
        out.append(p)
        if p == last: return out
        m += 3
        if m > 12: m, y = 3, y + 1

def prev_q(p, n):
    y, m = int(p[:4]), int(p[5:7])
    for _ in range(n):
        m -= 3
        if m < 3: m, y = 12, y - 1
    return f'{y}-{ {3:"03-31",6:"06-30",9:"09-30",12:"12-31"}[m] }'

# ---------- SEC 받기 ----------
_lock = threading.Lock(); _last = [0.0]
def get(url, tries=4):
    for k in range(tries):
        with _lock:
            w = 0.13 - (time.time() - _last[0])
            if w > 0: time.sleep(w)
            _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read()
                if r.headers.get('Content-Encoding') == 'gzip': b = gzip.decompress(b)
                return b
        except Exception as e:
            if k == tries - 1: raise
            time.sleep(2 * (k + 1))

def filings_13f(cik):
    """{분기말: (접수번호, 제출일)} — 분기마다 원본 13F-HR 중 가장 늦게 낸 것(같은 분기 재제출 대비)."""
    d = json.loads(get(f'https://data.sec.gov/submissions/CIK{cik:010d}.json'))
    blocks = [d['filings']['recent']]
    for f in d['filings'].get('files', []):
        blocks.append(json.loads(get('https://data.sec.gov/submissions/' + f['name'])))
    out = {}
    for r in blocks:
        for i, form in enumerate(r['form']):
            if form != '13F-HR': continue
            p, fd, acc = r['reportDate'][i], r['filingDate'][i], r['accessionNumber'][i]
            if p not in out or fd > out[p][1]: out[p] = (acc, fd)
    return out

def info_table(cik, acc):
    base = f'https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace("-", "")}/'
    idx = json.loads(get(base + 'index.json'))
    xmls = [it['name'] for it in idx['directory']['item'] if it['name'].lower().endswith('.xml')]
    cand = [x for x in xmls if x.lower() != 'primary_doc.xml'] or xmls
    best = None
    for x in cand:
        b = get(base + x)
        if b'infoTable' in b[:20000] or b'informationTable' in b[:20000]:
            best = b; break
    if best is None: return None
    root = ET.fromstring(best)
    rows = {}
    items = [it for it in root.iter() if it.tag.endswith('infoTable')]
    def _typ(it):
        t = next((c for c in it.iter() if c.tag.endswith('sshPrnamtType')), None)
        return (t.text or '').strip().upper() if t is not None else 'SH'
    # 대부분이 PRN이면 공시자의 표기 실수로 보고 주식으로 센다(Man Group 2023-03-31 사례)
    all_prn = len(items) > 5 and sum(_typ(it) == 'PRN' for it in items) > 0.8 * len(items)
    for it in items:
        g = lambda name: next((c for c in it.iter() if c.tag.endswith(name)), None)
        cus = (g('cusip').text or '').strip().upper() if g('cusip') is not None else ''
        pc = g('putCall')
        if pc is not None and (pc.text or '').strip(): continue      # 옵션은 뺀다
        st = g('sshPrnamtType')
        if not all_prn and st is not None and (st.text or '').strip().upper() != 'SH': continue  # 채권(PRN) 뺌
        try:
            val = float(g('value').text); sh = float(g('sshPrnamt').text)
        except Exception:
            continue
        if not cus or sh <= 0 or val <= 0: continue
        nm = (g('nameOfIssuer').text or '').strip() if g('nameOfIssuer') is not None else ''
        a = rows.setdefault(cus, [0.0, 0.0, nm])
        a[0] += val; a[1] += sh
    return rows

def fetch(first, last):
    cands = json.load(open(os.path.join(HERE, 'candidates.json'), encoding='utf-8'))
    periods = qends(first, last)
    os.makedirs(os.path.join(DB, 'holdings'), exist_ok=True)
    have = {p: load_q(p) for p in periods}
    jobs = []
    meta = {}
    def plan(c):
        fl = {}
        for cik in c['ciks']:
            try:
                for p, v in filings_13f(cik).items():
                    if p not in fl or v[1] > fl[p][1]: fl[p] = (v[0], v[1], cik)
            except Exception as e:
                print('목록 실패', c['id'], cik, e)
        return c['id'], fl
    with ThreadPoolExecutor(6) as ex:
        for cid, fl in ex.map(plan, cands):
            meta[cid] = fl
            for p in periods:
                if p in fl and cid not in have[p]:
                    jobs.append((p, cid, fl[p]))
    print('받을 공시', len(jobs))
    def one(j):
        p, cid, (acc, fd, cik) = j
        try:
            rows = info_table(cik, acc)
        except Exception as e:
            return p, cid, None, str(e)
        if rows is None: return p, cid, None, '정보표 없음'
        # 2023-01-03 전 제출은 천 달러 단위
        mult = 1000.0 if fd < '2023-01-03' else 1.0
        return p, cid, {'filed': fd, 'acc': acc, 'cik': cik,
                        'rows': {k: [round(v[0] * mult, 2), v[1], v[2][:40]] for k, v in rows.items()}}, None
    n = 0
    with ThreadPoolExecutor(6) as ex:
        for p, cid, rec, err in ex.map(one, jobs):
            n += 1
            if err: print('실패', p, cid, err); continue
            have[p][cid] = rec
            if n % 50 == 0:
                print(n, '/', len(jobs)); save_all(have)
    save_all(have)
    json.dump({k: {p: list(v) for p, v in fl.items()} for k, fl in meta.items()},
              open(os.path.join(DB, 'filings.json'), 'w'), ensure_ascii=False)

def qpath(p): return os.path.join(DB, 'holdings', f'{p}.json.gz')
def load_q(p):
    try:
        with gzip.open(qpath(p), 'rt', encoding='utf-8') as f: return json.load(f)
    except FileNotFoundError:
        return {}
def save_all(have):
    for p, d in have.items():
        if not d: continue
        with gzip.open(qpath(p) + '.tmp', 'wt', encoding='utf-8') as f: json.dump(d, f, ensure_ascii=False)
        os.replace(qpath(p) + '.tmp', qpath(p))

# ---------- 가격·수익률 ----------
SPLIT_FIX = False   # 공식 순위는 옛 보정 그대로. 2027-02-18 분기 갱신 때 True로(명단·글을 함께 바꿈). 새 순위는 `rank --shadow`가 db/shadow/<분기>.json에만 적는다(12/22 다7)

SPLIT_LIST = False  # 2027-02-18 갱신 때 켠다. 켜 두면 누가 `rank`를 돌리는 순간 공개한 30곳이 바뀐다.
#    달력 전체(SPLIT_FIX)를 켜기 전까지 쓰는 목록 방식(12/25): 13F 값과 야후 주가가 같은 배수를 가리킨 종목만 db/splits_ok.json대로 바로잡고, 나머지는 옛 보정. 이미 낸 명단은 `rank`를 다시 돌리기 전까지 그대로다

def _ok_file():
    try:
        with open(os.path.join(DB, 'splits_ok.json'), encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {'ok': {}, 'bad': {}}

def load_ok():
    """selection/splits.py check가 확인한 종목만 {cusip: [[효력일, 배수], …]} — 빈 목록은 '분할이 아님을 확인'."""
    return {c: v['sp'] for c, v in _ok_file()['ok'].items()}

def same_split(a, b):
    """같은 기업행사인가 — 효력일 7일 안, 배수 3% 안."""
    return abs((date.fromisoformat(a[0]) - date.fromisoformat(b[0])).days) <= 7 and abs(a[1] / b[1] - 1) < 0.03

def load_splits():
    """selection/splits.py가 받은 분할 달력 {cusip: [[효력일, 배수], …]} — 빈 목록은 '분할 없음을 확인', 없는 CUSIP은 '모름'. man = 야후에 빠져 공시로 확인해 손으로 넣은 것(src에 주소).
    야후가 나중에 같은 건을 넣으면 man은 버린다(두 번 곱하지 않게). 파일이 없으면 멈춘다 — 옛 방식으로 조용히 돌아가지 않게.
    야후 배수에는 분사 보정(1.973·1.324 등)도 섞여 있다. 곱하면 '분사 몫을 모회사에 다시 넣은' 수익률이고, 받은 주식을 그대로 들고 있던 수익률과는 다르다 — 2027-02-18 전환 때 따로 검증."""
    with open(os.path.join(DB, 'splits.json'), encoding='utf-8') as f:
        bad = _ok_file()['bad']   # 달력이 틀린 종목(다른 회사가 물려받은 티커의 분할) — '분할 없음'으로 본다
        return {c: [] if c in bad else v['sp'] + [m for m in v.get('man', []) if not any(same_split(m, x) for x in v['sp'])] for c, v in json.load(f).items()}

SPLITS = [2, 3, 4, 5, 6, 8, 10, 15, 20, 25, 30, 40, 50, 1/2, 1/3, 1/4, 1/5, 1/8, 1/10, 1/15, 1/20, 1/25, 1/30, 1/40, 1/50]

def prices(q):
    """CUSIP → 분기 말 가격(후보 공시들의 평가액÷주식 수 중앙값). 단위가 1000배 어긋난 공시는 바로잡는다."""
    by = {}
    for cid, rec in q.items():
        for cus, (v, s, _) in rec['rows'].items():
            by.setdefault(cus, []).append(v / s)
    med = {c: stt.median(v) for c, v in by.items()}
    # 공시별 단위 점검: 그 공시 가격이 중앙값의 ~1000배/~1/1000배면 그 공시 전체를 고친다
    for cid, rec in q.items():
        rs = [ (v / s) / med[c] for c, (v, s, _) in rec['rows'].items() if med.get(c) ]
        if len(rs) >= 3:
            m = stt.median(rs)
            if 300 < m < 3000 or 1/3000 < m < 1/300:
                k = 1000.0 if m < 1 else 1/1000.0
                rec['rows'] = {c: [v * k, s, n] for c, (v, s, n) in rec['rows'].items()}
                rec['unit_fix'] = k
    by = {}
    for cid, rec in q.items():
        for cus, (v, s, _) in rec['rows'].items():
            by.setdefault(cus, []).append(v / s)
    return {c: stt.median(v) for c, v in by.items()}

def ratios(q0, q1, p0, p1, cal=None, span=None):
    """CUSIP별 한 분기 가격 비율. 분할은 같은 공시자의 주식 수 비율로 찾아 바로잡는다.
    cal·span(앞 분기말, 뒤 분기말)을 주면 그 사이 효력 난 분할을 배수 크기와 상관없이 모두 곱한다(2대1·3대2·한 분기 두 번). 달력에 그 분기 분할이 없으면 옛 방식."""
    out = {}
    for c in p0:
        if c not in p1 or p0[c] <= 0: continue
        r = p1[c] / p0[c]
        hit = [k for d, k in (cal or {}).get(c, []) if span[0] < d <= span[1]]
        if hit:
            for k in hit: r *= k
            if 0.05 < r < 10: out[c] = r
            continue
        shr = [q1[f]['rows'][c][1] / q0[f]['rows'][c][1] for f in q0 if f in q1 and c in q0[f]['rows'] and c in q1[f]['rows']]
        if not (0.4 < r < 2.5) and shr:
            s = stt.median(shr)
            k = min(SPLITS, key=lambda x: abs(s / x - 1))
            # 달력에 '분할 없음'인데 주식 수가 배수로 뛴 것 — 공시자 다섯 곳 이상의 절반이 같은 배수일 때만 분할로 본다(야후에 빠진 분할: 바이오테크네 2022-11 4대1). 둘셋이 산 것은 아님
            sure = cal is None or c not in cal or (len(shr) >= 5 and sum(abs(x / k - 1) < 0.03 for x in shr) * 2 >= len(shr))
            if sure and abs(s / k - 1) < 0.03 and 0.4 < r * k < 2.5:
                r = r * k
        if 0.05 < r < 10: out[c] = r
    return out

def firm_returns(periods, Q, cal=None):
    """{id: {분기말: (수익률, 덮인 비중)}} — 분기 말 t 보유를 t+1까지 들고 있었을 때, 키는 t+1."""
    res = {}
    P = {p: prices(Q[p]) for p in periods}
    for a, b in zip(periods, periods[1:]):
        R = ratios(Q[a], Q[b], P[a], P[b], cal, (a, b))
        for cid, rec in Q[a].items():
            tot = sum(v for v, s, n in rec['rows'].values())
            if tot <= 0: continue
            cov = 0.0; acc = 0.0
            for c, (v, s, n) in rec['rows'].items():
                if c in R:
                    w = v / tot; cov += w; acc += w * (R[c] - 1)
            if cov >= 0.7:
                res.setdefault(cid, {})[b] = (acc / cov, round(cov, 3))
    return res

def compound(rs):
    x = 1.0
    for r in rs: x *= 1 + r
    return x - 1

# ---------- 선정 ----------
def select(windows_rank, r20=None):
    """선생님 기준: 1·4·12·20개 분기 상위 10곳씩 → 겹쳐서 30곳이 안 되면 4개 분기 다음 순위, 직전 분기 다음 순위 순서로 한 곳씩.
    거름(선생님 결정 2026-11-28 11:22): 20개 분기 수익률이 마이너스인 곳은 직전 분기 순위로는 뽑지 않는다
    (뽑기·채움 둘 다. 20개 분기 기록이 없는 곳은 거르지 않음). 다른 구간 순위로는 뽑힐 수 있다."""
    r20 = r20 or {}
    blocked = {cid for cid, v in r20.items() if v is not None and v < 0}
    windows_rank = dict(windows_rank)
    windows_rank[1] = [x for x in windows_rank[1] if x[0] not in blocked]
    chosen, why = [], {}
    for w in WINDOWS:
        for cid, _ in windows_rank[w][:PICK]:
            why.setdefault(cid, []).append(f'{w}분기 {[c for c, _ in windows_rank[w]].index(cid) + 1}위')
            if cid not in chosen: chosen.append(cid)
    ptr = {4: PICK, 1: PICK}
    turn = [4, 1]; t = 0
    while len(chosen) < TOTAL:
        w = turn[t % 2]; t += 1
        lst = windows_rank[w]
        while ptr[w] < len(lst) and lst[ptr[w]][0] in chosen: ptr[w] += 1
        if ptr[w] >= len(lst):
            if all(ptr[x] >= len(windows_rank[x]) for x in turn): break
            continue
        cid = lst[ptr[w]][0]; ptr[w] += 1
        chosen.append(cid); why.setdefault(cid, []).append(f'채움: {w}분기 {ptr[w]}위')
    return chosen, why

def rank(latest, shadow=False):
    """shadow=True면 분할 달력으로 다시 계산해 db/shadow/에만 쓴다 — 공개 명단은 history.jsonl 마지막 줄이라 공식 기록은 건드리지 않는다."""
    cands = json.load(open(os.path.join(HERE, 'candidates.json'), encoding='utf-8'))
    first = prev_q(latest, max(WINDOWS))
    periods = qends(first, latest)
    Q = {p: load_q(p) for p in periods}
    miss = [p for p in periods if not Q[p]]
    if miss: sys.exit(f'모자란 분기: {miss} — 먼저 fetch')
    if (shadow or SPLIT_FIX or SPLIT_LIST) and _ok_file().get('latest') != latest:
        sys.exit(f'분할 확인이 {latest} 것이 아님 — 먼저 `python3 selection/splits.py --latest {latest}`와 `splits.py check --latest {latest}`')
    fr = firm_returns(periods, Q, load_splits() if (shadow or SPLIT_FIX) else load_ok() if SPLIT_LIST else None)
    # 비교 기준: 모든 후보 보유를 합친 것이 아니라 SPY 분기 수익(같은 방식, SPY CUSIP 78462F103)
    spy = {}
    for a, b in zip(periods, periods[1:]):
        P0, P1 = prices(Q[a]), prices(Q[b])
        if '78462F103' in P0 and '78462F103' in P1: spy[b] = P1['78462F103'] / P0['78462F103'] - 1
    rows = []
    wr = {w: [] for w in WINDOWS}
    for c in cands:
        q = fr.get(c['id'], {})
        e = {'id': c['id'], 'person': c['person'], 'style': c['style'], 'name': c.get('name') or c.get('filer'),
             'ko': c.get('ko'), 'current20': c['current20'],
             'aum': round(sum(v for v, s, n in Q[latest][c['id']]['rows'].values())) if c['id'] in Q[latest] else None,
             'n': len(Q[latest][c['id']]['rows']) if c['id'] in Q[latest] else None}
        for w in WINDOWS:
            ps = periods[-w:]
            if latest in q and all(p in q for p in ps):
                e[f'r{w}'] = round(compound([q[p][0] for p in ps]), 4)
                e[f'cov{w}'] = round(min(q[p][1] for p in ps), 3)
                e[f'spy{w}'] = round(compound([spy[p] for p in ps]), 4) if all(p in spy for p in ps) else None
                wr[w].append((c['id'], e[f'r{w}']))
            else:
                e[f'r{w}'] = None
        e['quarterly'] = {p: round(v[0], 4) for p, v in sorted(q.items())}
        rows.append(e)
    for w in WINDOWS: wr[w].sort(key=lambda x: -x[1])
    chosen, why = select(wr, {e['id']: e.get('r20') for e in rows})
    for e in rows:
        e['rank'] = {w: next((i + 1 for i, (cid, _) in enumerate(wr[w]) if cid == e['id']), None) for w in WINDOWS}
        e['picked'] = e['id'] in chosen
        e['why'] = why.get(e['id'], [])
        e['filter1'] = e.get('r20') is not None and e['r20'] < 0   # 직전 분기 순위로 뽑지 않음
    out = {'latest': latest, 'built': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
           'rule': 'selection/RULES.md', 'windows': WINDOWS, 'candidates': len(cands),
           'eligible': {w: len(wr[w]) for w in WINDOWS}, 'spy': {p: round(v, 4) for p, v in spy.items()},
           'chosen': chosen, 'rows': rows}
    if shadow:
        out['rule'] += ' + 분할 달력(그림자)'
        os.makedirs(os.path.join(DB, 'shadow'), exist_ok=True)
        json.dump(out, open(os.path.join(DB, 'shadow', f'{latest}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        return out
    os.makedirs(os.path.join(DB, 'ranks'), exist_ok=True)
    path = os.path.join(DB, 'ranks', f'{latest}.json')
    if os.path.exists(path):   # 지우지 않는다 — 같은 분기를 다시 돌리면 옛 판은 시각을 붙여 남긴다
        old = json.load(open(path, encoding='utf-8'))
        os.replace(path, path.replace('.json', '.' + old['built'].replace(' ', '_').replace(':', '') + '.json'))
    json.dump(out, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    with open(os.path.join(DB, 'history.jsonl'), 'a', encoding='utf-8') as f:
        f.write(json.dumps({'latest': latest, 'built': out['built'], 'chosen': chosen,
                            'why': {c: why[c] for c in chosen}}, ensure_ascii=False) + '\n')
    return out

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'rank'
    latest = sys.argv[sys.argv.index('--latest') + 1] if '--latest' in sys.argv else '2026-09-30'
    if cmd == 'fetch':
        fetch(prev_q(latest, max(WINDOWS)), latest)
    else:
        o = rank(latest, '--shadow' in sys.argv)
        for i, c in enumerate(o['chosen'], 1):
            e = next(r for r in o['rows'] if r['id'] == c)
            print(i, c, e['why'], {w: e[f'r{w}'] for w in WINDOWS})
