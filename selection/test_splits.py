#!/usr/bin/env python3
"""분할 보정 시험(12/22 다7) — python3 selection/test_splits.py"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rank13f as R  # noqa: E402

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
print(f'분할 시험 {n}개 통과')
