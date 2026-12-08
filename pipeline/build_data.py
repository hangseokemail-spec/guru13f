#!/usr/bin/env python3
"""구루 13F 화면 자료(data/)를 저장소 안 코드로 다시 짓는다 — O-guru13f-1(2026-12-08 30곳 판).

순서(분기 갱신 예약도 이대로 — doc/분기갱신_절차.md):
  0. selection/rank13f.py fetch·rank --latest <분기말>  (따로 — 30곳 명단과 뽑힌 이유가 db/history.jsonl에)
  1. collect_13f.py   SEC 13F 원본(30곳 × 21분기, 옵션·채권 포함)          → WORK/holdings_raw.csv.gz
  2. map_prices.py    CUSIP→티커(SEC FTD·OpenFIGI)·업종(Nasdaq)·수정주가(야후, 공동 시세 풀과 같은 받는 법)
  3. compute.py       화면 자료(stats·firms·stocks·prices) + 새 칸 brief(extras.py — 확신·장단기·시차·세 축·채점·빠진 구루)
  4. map_prices.py WORK companies SITE   기업 정보(Finviz 공개 쪽, 새 종목만)
  5. 이 파일 마무리: copy/<분기말>.json(결론 한 문장·카드 뜻 줄 — 분기 1회 judge가 쓴 것)을 info.summary·brief.lines에,
     새 구루 소개(new_profiles_*.py)·종목 한글 이름을 profiles.json·names_ko.json에 더하고(있는 줄은 그대로),
     화면에서 빠지는 구루의 data/firms/<id>.json을 selection/db/retired/<분기말>/로 옮긴 뒤 SITE/data → 저장소 data/.

  python3 pipeline/build_data.py [--work /tmp/13f_work] [--site /tmp/13f_site] [--from 1|2|3|4|5] [--to 5]
계약 칸(stats.quarter의 buy10·sell10·consensus, firms/<id>.trades)은 이름·위치를 바꾸지 않는다(허브 core/STATUS.md 계약).
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def run(cmd, env=None):
    print('▶', ' '.join(cmd), flush=True)
    subprocess.run(cmd, cwd=HERE, check=True, env={**os.environ, **(env or {})})


def write_records(path, recs):
    with open(path, 'w') as fh:
        fh.write('[\n' + ',\n'.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in recs) + '\n]\n')


def finish(site):
    d = os.path.join(site, 'data')
    stats = json.load(open(os.path.join(d, 'stats.json')))
    info = stats[0]
    p = info['latest']
    cp = os.path.join(HERE, 'copy', p + '.json')
    copy = json.load(open(cp)) if os.path.exists(cp) else {}
    if copy.get('summary'):
        info['summary'] = copy['summary']
    else:
        print('경고: copy/%s.json 결론 한 문장이 없음 — 가판대 카드가 빈다(card-check가 되물음)' % p)
    for r in stats:
        if r.get('sec') == 'brief':
            r['lines'] = copy.get('lines', {})
    write_records(os.path.join(d, 'stats.json'), stats)
    ids = [f['id'] for f in info['firms']]
    # 소개: 저장소 profiles.json에 없는 id만 더함
    prof = json.load(open(os.path.join(REPO, 'data', 'profiles.json')))
    have = {x['id'] for x in prof}
    sys.path.insert(0, HERE)
    for f in sorted(glob.glob(os.path.join(HERE, 'new_profiles_*.py'))):
        mod = {}
        exec(open(f).read(), mod)
        for x in mod.get('PROFILES', []):
            if x['id'] not in have:
                prof.append(x)
                have.add(x['id'])
    miss = [i for i in ids if i not in have]
    if miss:
        print('경고: 소개 없는 구루', miss)
    json.dump(prof, open(os.path.join(d, 'profiles.json'), 'w'), ensure_ascii=False, indent=2)
    # 종목 한글 이름
    nk = json.load(open(os.path.join(REPO, 'data', 'names_ko.json')))
    nh = {x['k'] for x in nk}
    for k, (ko, what) in (copy.get('names_ko') or {}).items():
        if k not in nh:
            nk.append({'k': k, 'ko': ko, 'what': what})
    nk.sort(key=lambda x: x['k'])
    json.dump(nk, open(os.path.join(d, 'names_ko.json'), 'w'), ensure_ascii=False, indent=0)
    # 빠진 구루 화면 자료 → selection/db/retired/<분기말>/
    ret = os.path.join(REPO, 'selection', 'db', 'retired', p)
    for f in glob.glob(os.path.join(REPO, 'data', 'firms', '*.json')):
        i = os.path.basename(f)[:-5]
        if i not in ids:
            os.makedirs(ret, exist_ok=True)
            shutil.move(f, os.path.join(ret, i + '.json'))
            print('옮김(빠진 구루):', i)
    # SITE/data → 저장소 data/
    for f in glob.glob(os.path.join(d, '*.json')):
        shutil.copy(f, os.path.join(REPO, 'data', os.path.basename(f)))
    for f in glob.glob(os.path.join(d, 'firms', '*.json')):
        shutil.copy(f, os.path.join(REPO, 'data', 'firms', os.path.basename(f)))
    print('저장소 data/ 갱신 —', p, len(ids), '곳')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', default='/tmp/13f_work')
    ap.add_argument('--site', default='/tmp/13f_site')
    ap.add_argument('--from', dest='frm', type=int, default=1)
    ap.add_argument('--to', type=int, default=5)
    ap.add_argument('--top100', default=os.environ.get('TOP100_JSON', ''))
    a = ap.parse_args()
    os.makedirs(os.path.join(a.site, 'data', 'firms'), exist_ok=True)
    steps = {
        1: lambda: run([sys.executable, 'collect_13f.py', a.work]),
        2: lambda: (shutil.copy(os.path.join(HERE, 'figi_map.json'), os.path.join(a.work, 'figi_map.json'))
                    if not os.path.exists(os.path.join(a.work, 'figi_map.json')) else None,
                    run([sys.executable, 'map_prices.py', a.work])),
        3: lambda: run([sys.executable, 'compute.py', a.work, a.site], env={'TOP100_JSON': a.top100}),
        4: lambda: (shutil.copy(os.path.join(HERE, 'company_cache.json'), os.path.join(a.work, 'company_cache.json'))
                    if not os.path.exists(os.path.join(a.work, 'company_cache.json')) else None,
                    run([sys.executable, 'map_prices.py', a.work, 'companies', a.site]),
                    shutil.copy(os.path.join(a.work, 'company_cache.json'), os.path.join(HERE, 'company_cache.json'))),
        5: lambda: finish(a.site),
    }
    for i in range(a.frm, a.to + 1):
        steps[i]()


if __name__ == '__main__':
    main()
