#!/bin/bash
# 13F 구루 트래커 전체 갱신: SEC 수집 → 티커·주가 → 통계 JSON
# usage: bash run_update.sh WORK_DIR SITE_DIR
set -euo pipefail
cd "$(dirname "$0")"
W=${1:-/tmp/13f_work}
S=${2:-/tmp/13f_site}
mkdir -p "$W" "$S/data/firms"
# OpenFIGI 캐시가 있으면 재사용
[ -f figi_map.json ] && cp figi_map.json "$W/figi_map.json" || true
python3 collect_13f.py "$W"
python3 map_prices.py "$W"
python3 compute.py "$W" "$S"
cp "$W/figi_map.json" "$S/figi_map.json" 2>/dev/null || true
python3 - "$W" <<'EOF'
import json, sys
m = json.load(open(sys.argv[1] + "/collect_meta.json"))
print("LATEST_PERIOD", m["periods"][-1])
bad = [l for l in m["log"] if "missing=[]" not in l]
print("ISSUES", json.dumps(bad, ensure_ascii=False))
EOF
