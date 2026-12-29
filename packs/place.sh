#!/bin/bash
# place.sh <gün> <bölge> …   Bölgenin yerleri: OSM, Overture ve Foursquare iner, kareler kurulur, sürüme yüklenir.
set -euo pipefail
day=$1; shift; source packs/hub.sh
# Bir bölge olmazsa sıradaki yine yapılır; iş sonunda hatalı sayılır.
if [ $# -gt 1 ]; then bad=(); for id in "$@"; do bash "$0" "$day" "$id" || bad+=("$id"); done; [ ${#bad[@]} = 0 ] || { echo "olmadı: ${bad[*]}"; exit 1; }; exit; fi
for id in "$@"; do
  if has "parts-$day" "p-$id.json"; then echo "$id hazır"; continue; fi
  echo "== $id"; rm -rf raw* out site; country=$(python3 -I packs/regions.py country regions.json "$id"); area=areas.json.gz:$id
  bash packs/fetch.sh "$day" "$id" raw.osm.pbf
  python3 -I packs/overture.py raw.overture.parquet "$area"; python3 -I packs/foursquare.py raw.foursquare.parquet "$country" "$area"
  if [ -d "lists/$country" ]; then mkdir raw.lists; cp "lists/$country"/*.jsonl raw.lists/ 2>/dev/null || true; python3 -I packs/listed.py raw.lists "$country"; fi
  # Devletlerin ve zincirlerin ülke çapındaki listeleri (bkz. official.py, lists.yml); komşu küçük ülkelerinki de gerekebilir (Monako, Cebelitarık).
  lands=$(python3 -I packs/regions.py lands regions.json "$id"); mkdir raw.official; curl -fsSL --retry 6 --retry-delay 20 --retry-all-errors "$HUB/lists/lists.txt" | { grep -E "^(${lands// /|})-" || true; } | take lists raw.official
  # Tek tek doğrulanan yerler (açık veri kaydı olup elenmiş olanlar).
  for c in $lands; do [ ! -f "lists/seen/$c.jsonl" ] || gzip -c "lists/seen/$c.jsonl" > "raw.official/$c-seen.jsonl.gz"; done
  /usr/bin/time -f '%M KB bellek, %E' python3 -I packs/places.py "$country" raw.osm.pbf out "$area"; rm -f raw.osm.pbf
  python3 -I packs/world.py part site "$id" out; mv "site/$id.json" "site/p-$id.json"; python3 -I packs/world.py known "site/known-$id.json" out
  # Dizin parçası en son yüklenir: o varsa bölge tamamdır.
  for f in site/*.bin; do put "maps-$day" "$f"; done; put "parts-$day" "site/known-$id.json"; put "parts-$day" "site/p-$id.json"
done
