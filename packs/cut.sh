#!/bin/bash
# cut.sh <gün, örn. 261224> <bölge> …   Bölgenin ham verisi iner, yolları ayrılıp sürüme yüklenir, ham veri silinir.
set -euo pipefail
day=$1; shift; have=$(gh release view "cut-$day" --json assets --jq '.assets[].name')
for id in "$@"; do
  if grep -qx "cut-$id.json" <<< "$have"; then echo "$id hazır"; continue; fi
  url=$(python3 -I packs/regions.py url regions.json "$id")-$day.osm.pbf; echo "== $id"
  curl -fsSL --retry 6 --retry-delay 20 --retry-all-errors -A 'map-pack-builder/1.0' -o raw.osm.pbf "$url"
  echo "$(curl -fsSL --retry 6 --retry-delay 20 --retry-all-errors -A 'map-pack-builder/1.0' "$url.md5" | cut -d' ' -f1)  raw.osm.pbf" | md5sum -c -
  python3 packs/roads.py cut raw.osm.pbf "cut-$id.osm.pbf"; rm raw.osm.pbf
  # Ağırlık dosyası en son yüklenir: o varsa bölge tamamdır.
  for f in "cut-$id.osm.pbf" "cut-$id.json"; do for try in 1 2 3 4 5; do gh release upload "cut-$day" "$f" --clobber && break; sleep $((try * 15)); done; done; rm "cut-$id.osm.pbf"
done
