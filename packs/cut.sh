#!/bin/bash
# cut.sh <gün, örn. 261224> <bölge> …   Bölgenin ham verisi iner, yolları ayrılıp sürüme yüklenir, ham veri silinir.
set -euo pipefail
day=$1; shift; have=$(gh release view "cut-$day" --json assets --jq '.assets[].name')
for id in "$@"; do
  if grep -qx "cut-$id.json" <<< "$have"; then echo "$id hazır"; continue; fi
  echo "== $id"; bash packs/fetch.sh "$day" "$id" raw.osm.pbf
  python3 packs/roads.py cut raw.osm.pbf "cut-$id.osm.pbf"; rm raw.osm.pbf
  # Ağırlık dosyası en son yüklenir: o varsa bölge tamamdır.
  for f in "cut-$id.osm.pbf" "cut-$id.json"; do for try in 1 2 3 4 5; do gh release upload "cut-$day" "$f" --clobber && break; sleep $((try * 15)); done; done; rm "cut-$id.osm.pbf"
done
