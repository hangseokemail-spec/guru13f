#!/usr/bin/env python3
"""분할 보정 시험(12/22 다7) — python3 selection/test_splits.py"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rank13f as R  # noqa: E402
import splits as S  # noqa: E402

n = 0


def r(k_sh, px, cal=None, span=('2026-06-30', '2026-09-30'), who='abc'):
    """앞 분기 가격 100·주식 100 → 뒤 분기 가격 px·주식 100×k_sh 인 공시자들."""
    q0 = {f: {'rows': {'C': [10000, 100, 'x']}} for f in who}
    q1 = {f: {'rows': {'C': [px * 100 * k_sh, 100 * k_sh, 'x']}} for f in who}
    return round(R.ratios(q0, q1, {'C': 100}, {'C': px}, cal, span)['C'], 9)


def ok(c, what):
    global n
    assert c, what
    n += 1


ok(r(2, 50) == .5, '옛 방식은 2대1을 −50%로 봄(공식은 1월까지 그대로)')
ok(r(2, 50, {'C': [['2026-09-03', 2]]}) == 1, '2대1')
ok(r(1.5, 70, {'C': [['2026-09-30', 1.5]]}) == 1.05, '3대2 · 분기말 당일 효력')
ok(r(2, 50, {'C': [['2026-06-30', 2]]}) == .5 and r(2, 50, {'C': [['2026-10-01', 2]]}) == .5, '앞 분기말 당일·다음 분기 분할은 이번 분기 것이 아님')
ok(abs(r(.1, 900, {'C': [['2026-08-01', .1]]}) - .9) < 1e-9, '1대10 병합')
ok(r(6, 20, {'C': [['2026-07-10', 2], ['2026-09-10', 3]]}) == 1.2, '한 분기 두 번')
ok(r(2, 50, {'C': []}) == .5, '달력에서 분할 없음을 확인 → 주식을 두 배로 산 것과 진짜 −50%')
ok(r(10, 10, {'C': []}) == .1 and r(10, 10, {}) == 1, '달력에 없는 CUSIP만 옛 방식')
ok(r(4, 27, {'C': []}, who='abcdef') == 1.08, '야후에 빠진 분할도 여섯 곳이 다 4배면 보정')
db = R.DB
with tempfile.TemporaryDirectory() as t:
    R.DB = t
    try:
        R.load_splits()
        ok(False, '달력이 없으면 멈춰야 함')
    except FileNotFoundError:
        ok(True, '달력이 없으면 멈춤')
    json.dump({'A': {'sp': [['2022-11-29', 4]], 'man': [['2022-11-30', 4]]}, 'B': {'sp': [], 'man': [['2022-11-30', 4]]},
               'C': {'sp': [['2022-09-01', 4]], 'man': [['2022-11-30', 4]]}}, open(os.path.join(t, 'splits.json'), 'w'))
    s = R.load_splits()
    ok(len(s['A']) == 1 and len(s['B']) == 1 and len(s['C']) == 2, '야후와 손으로 넣은 같은 분할은 한 번만')
R.DB = db
ok(R.SPLIT_FIX is False, '공식 스위치는 꺼져 있음')

# 12/25: 확인된 종목만 바로잡는 목록(db/splits_ok.json) — 실제 13F 자료로
F = R._ok_file()
OKL, FULL = R.load_ok(), R.load_splits()
ok(S.judge(2, 2.0) == 'ok' and S.judge(2, 1.0) == 'bad' and S.judge(2, None) == 'hold', '맞음·틀림·모름')
ok(S.implied([['2026-06-30', 50], ['2026-09-30', 48]], '2026-06-30', '2026-09-30', .48) == 2, '13F 값이 0.48배인데 분할 반영 종가는 0.96배 → 2대1')
ok(S.implied([['2026-09-30', 48]], '2026-06-30', '2026-09-30', .48) is None, '종가가 없으면 모름')
Q = {}


def real(c, b, cal):
    a = R.prev_q(b, 1)
    for p in (a, b):
        if p not in Q:
            q = R.load_q(p)
            Q[p] = q, R.prices(q)
    (q0, p0), (q1, p1) = Q[a], Q[b]
    return R.ratios(q0, q1, {c: p0[c]}, p1, cal, (a, b))[c], p1[c] / p0[c]


for c, v in F['ok'].items():
    for s in v['seen']:
        got, raw = real(c, s['q'], OKL)
        ok(abs(got / (raw * s['k']) - 1) < 1e-9 and abs(s['imp'] / s['k'] - 1) < .04 and abs(real(c, s['q'], None)[0] - got) > 1e-9, f"{v['t']} {s['q']}: 켜면 배수 {s['k']}만큼 바로잡히고 끄면 옛 답")
GOLD = '067901108'
ok(GOLD in F['bad'] and GOLD not in OKL and FULL[GOLD] == [], '배릭: 티커 GOLD를 물려받은 다른 회사의 2대1은 쓰지 않음')
g, raw = real(GOLD, '2022-06-30', FULL)
ok(abs(g - raw) < 1e-9 and .7 < g < .75, '배릭 2022년 2분기는 −28% 그대로')
ok(not set(F['hold']) & set(OKL), '확인 못 한 종목은 목록에 없음')

# 화면의 '빠진 유명 구루' 매수·매도(pipeline/extras.py)
try:
    sys.path.insert(0, os.path.join(R.HERE, '..', 'pipeline'))
    from extras import moved_k, split_k, trades
except ImportError as e:   # numpy가 없는 자리
    print('건너뜀(extras):', e)
else:
    k = split_k(R.HERE, '2026-06-30', '2026-09-30')
    ok(k['22788C105'] == 4 and k['032095101'] == 2 and GOLD not in split_k(R.HERE, '2022-03-31', '2022-06-30'), '3분기 크라우드스트라이크 4배·암페놀 2배, 틀린 배릭은 뺌')
    a, b = (R.load_q(p)['nps']['rows']['22788C105'][1] for p in ('2026-06-30', '2026-09-30'))
    ok(b / a > 4 and abs(b / (a * k['22788C105']) - 1) < .02, '국민연금 크라우드스트라이크: 4배로 산 것이 아니라 0.9% 늘림')
    tk = {'22788C105': 'CRWD', '30231G102': 'XOMXXXX', '30233Q108': 'XOM'}
    q0, q1 = ({c: v for c, v in R.load_q(p)['nps']['rows'].items() if c in tk} for p in ('2026-06-30', '2026-09-30'))
    t = {x[0]: x for x in trades(q0, q1, k, lambda c: tk[c], {})}
    ok(set(t) == {'CRWD', 'XOM'} and abs(t['CRWD'][2]) < 1e7 and t['XOM'][3] == '' and abs(t['XOM'][2]) < 3e8, '국민연금: 크라우드스트라이크 4억 달러 매수·엑슨모빌 신규 매수가 사라짐')
    ok(trades({}, {'A': [100, 10, 'a']}, {}, lambda c: c, {}) == [['A', 'a', 100.0, 'NEW']] and trades({'A': [100, 10, 'a']}, {}, {'A': 2}, lambda c: c, {})[0][2:] == [-100.0, 'SOLD'], '진짜 새로 산 것·다 판 것은 그대로')
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, 'db'))
        json.dump({'X': {'sp': [['2026-06-30', 2], ['2026-07-01', 3], ['2026-10-01', 5]]}}, open(os.path.join(d, 'db', 'splits.json'), 'w'))
        ok(split_k(d, '2026-06-30', '2026-09-30') == {'X': 3.0}, '그 분기에 난 분할만')
        try:
            split_k(os.path.join(d, '없음'), 'a', 'b')
            ok(False, '달력을 못 읽으면 멈춤')
        except RuntimeError:
            ok(True, '달력을 못 읽으면 멈춤')
    # 분사는 주식 수에 곱하지 않고, 번호가 바뀐 병합은 주식 수와 가격으로 배수를 찾는다(실제 13F 자료)
    def flow(p, who, t, m):
        a = R.prev_q(p, 1)
        A, B = R.load_q(a), R.load_q(p)
        kk = moved_k(A, B, split_k(R.HERE, a, p), lambda c: m.get(c, c))
        r = {x[0]: x for x in trades(A[who]['rows'], B[who]['rows'], kk, lambda c: m.get(c, c), {})}
        return r.get(t)
    hon = flow('2026-06-30', 'nps', 'HON', {'438516106': 'HON', '438516205': 'HON'})
    ok(hon is None, f'국민연금 하니웰: 2대1 병합과 분사가 겹쳐 배수를 정하지 못하니 판 것으로 싣지 않음 {hon}')
    teva = flow('2026-09-30', 'nps', 'TEVA', {'881624209': 'TEVA', 'M8769Q102': 'TEVA'})
    ok(teva is not None and teva[3] == '', f'국민연금 테바: 번호만 바뀐 회사는 그대로 싣고 새로 산 것으로 보지 않음 {teva}')
    att = flow('2022-06-30', 'nps', '00206R102', {})
    ok(att and att[2] > 0, f'국민연금 AT&T 2022년 2분기: 분사를 판 것으로 보지 않음 {att}')
    dell = flow('2021-12-31', 'nps', '24703L202', {})
    ok(dell and dell[2] > 0, f'국민연금 델 2021년 4분기: 분사를 판 것으로 보지 않음 {dell}')
    H = [{f: {'rows': {c: [v, n, 'x']}} for f in 'abc'} for c, v, n in (('O', 1000, 100), ('N', 1000, 61))]
    kk = moved_k(*H, {}, lambda c: 'T')
    ok(kk == {'O': None} and trades(H[0]['a']['rows'], H[1]['a']['rows'], kk, lambda c: 'T', {}) == [], '배수를 정하지 못하면 싣지 않음')
def three(n1, p1, cu, cal):
    X = [{f: {'rows': {'c1': [10000, 100, 'x']}} for f in 'abc'}, {f: {'rows': {cu: [n * p1, n, 'x']}} for f, n in zip('abc', n1)}]
    kk = moved_k(*X, cal, lambda c: 'T')
    return [round(sum(y[2] for y in trades(X[0][f]['rows'], X[1][f]['rows'], kk, lambda c: 'T', {}))) for f in 'abc']
ok(three([100, 120, 200], 50, 'c1', {'c1': 2.0}) == [-5000, -4000, 0], '달력에 있는 2대1 분할은 둘이 함께 팔아도 취소하지 않음')
ok(three([130, 150, 200], 60, 'c2', {}) == [1800, 3000, 6000], '번호가 바뀐 회사의 배수는 한 곳만 맞는 것으로 정하지 않음')
ok(S.judge(1.021, 1.0) == 'bad' and S.judge(1.021, 1.021) == 'ok' and R.SPLIT_LIST is False, '작은 배수도 가르고, 순위 목록은 2월까지 꺼 둠')
print(f'분할 시험 {n}개 통과')
