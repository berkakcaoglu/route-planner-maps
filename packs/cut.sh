#!/bin/bash
# cut.sh <gün, örn. 261224> <bölge> …   Bölgenin ham verisi iner, yolları ayrılıp sürüme yüklenir, ham veri silinir.
set -euo pipefail
day=$1; shift; source packs/hub.sh
# Bir bölge olmazsa sıradaki yine yapılır; iş sonunda hatalı sayılır.
if [ $# -gt 1 ]; then bad=(); for id in "$@"; do bash "$0" "$day" "$id" || bad+=("$id"); done; [ ${#bad[@]} = 0 ] || { echo "olmadı: ${bad[*]}"; exit 1; }; exit; fi
for id in "$@"; do
  if has "cut-$day" "cut-$id.json"; then echo "$id hazır"; continue; fi
  echo "== $id"; bash packs/fetch.sh "$day" "$id" raw.osm.pbf
  python3 packs/roads.py cut raw.osm.pbf "cut-$id.osm.pbf"; rm raw.osm.pbf
  # Ağırlık dosyası en son yüklenir: o varsa bölge tamamdır.
  put "cut-$day" "cut-$id.osm.pbf"; put "cut-$day" "cut-$id.json"; rm "cut-$id.osm.pbf"
done
