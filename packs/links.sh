#!/bin/bash
# links.sh <gün> <parçalar>   Yol parçalarından biri yenilendiyse uzun vapur hatlarının iki ucu yeniden bağlanır (bkz. links.py); değişen dosyalar sürüme yüklenir.
set -euo pipefail
day=$1 parts=$2; source packs/hub.sh; if ! python3 -I packs/links.py stale "$parts"; then echo "vapur hatları bağlı"; exit; fi
python3 -I packs/links.py scan "$parts" "$HUB/maps-$day/" long.json; python3 -I packs/links.py fix "$parts" "$HUB/maps-$day/" long.json linked; echo "karşısı olmayan: $(cat linked/lone.json)"; mv linked/lone.json lone.json
for f in linked/*.bin; do [ ! -e "$f" ] || put "maps-$day" "$f"; done
for f in linked/*.json; do [ -e "$f" ] || continue; put "parts-$day" "$f"; cp "$f" "$parts/"; done
python3 -I packs/links.py mark "$parts"; put "parts-$day" "$parts/links.json"
