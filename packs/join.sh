#!/bin/bash
# join.sh <gün>   Bütün parçalar hazırsa birleştirir: karoların sınırları karşılaştırılır, dizin yazılır, sürüm "son sürüm" olur.
set -euo pipefail
day=$1; base=https://github.com/$GITHUB_REPOSITORY/releases/download/maps-$day/; mkdir -p parts cuts site; source packs/hub.sh
regions="$(python3 -I packs/regions.py ids regions.json america) $(python3 -I packs/regions.py ids regions.json europe)"
gh release view "parts-$day" --json assets --jq '.assets[].name' | grep '\.json$' | take "parts-$day" parts; printf 'cut-%s.json\n' $regions | take "cut-$day" cuts
missing=0
for id in $regions; do [ -f "parts/p-$id.json" ] || { echo "yeri eksik bölge: $id"; missing=1; }; [ -f "cuts/cut-$id.json" ] || { echo "yolu kesilmemiş bölge: $id"; missing=1; }; done
for block in ${BLOCKS:-}; do [ -f "parts/$block.json" ] || { echo "eksik yol parçası: $block"; missing=1; }; done
(( missing == 0 )) || [ "${PARTIAL:-}" = yes ] || exit 1
python3 -I packs/roads.py seams parts/seams-*.json
# Uzun vapur hatlarının iki ucu ancak bütün parçalar bir aradayken bağlanabilir.
bash packs/links.sh "$day" parts
files=(); for f in parts/*.json; do case $(basename "$f") in seams-*|known-*|links.json) ;; *) files+=("$f");; esac; done
python3 -I packs/world.py join site "20${day:0:2}-${day:2:2}-${day:4:2}" "$base" "${files[@]}"
# Dizinde adı geçen her dosya gerçekten yüklenmiş ve boyu tutuyor mu?
gh release view "maps-$day" --json assets --jq '.assets[] | "\(.name) \(.size)"' > assets.txt
python3 -I - <<'PY'
import gzip, json, sys
there = dict(l.split() for l in open('assets.txt')); wrong = [f['name'] for f in json.load(gzip.open('site/index.json.gz'))['files'] if int(there.get(f['name'], -1)) != sum(f['sizes'])]
print('yüklenmemiş ya da boyu tutmayan dosya:', wrong or 'yok'); sys.exit(bool(wrong))
PY
put "maps-$day" site/index.json.gz; put "maps-$day" site/world.json
# hold.txt içindeki gün birleştirilir ama yayına geçmez: telefonların yeni tarihe geçişi önce elle sınanır.
if [ -f hold.txt ] && grep -qx "$day" hold.txt; then echo "$day yayına geçirilmedi (hold.txt)"; exit; fi
if [ "${PARTIAL:-}" != yes ]; then gh release edit "maps-$day" --prerelease=false --latest; fi
# Yeni dizinde adı geçmeyen dosyalar iki hafta daha durur: eski dizini kullanan telefonlar onlardan indiriyor olabilir.
[ "${PARTIAL:-}" = yes ] || gh release view "maps-$day" --json assets --jq '.assets[] | select(.name | endswith(".bin")) | "\(.name) \(.updatedAt)"' | python3 -I -c '
import datetime, gzip, json, sys
now = datetime.datetime.now(datetime.timezone.utc); used = {f["name"] for f in json.load(gzip.open("site/index.json.gz"))["files"]}
for name, at in map(str.split, sys.stdin):
    if name not in used and (now - datetime.datetime.fromisoformat(at)).days >= 14: print(name)' | while read -r old; do gh release delete-asset "maps-$day" "$old" --yes; echo "eskidi: $old"; done
