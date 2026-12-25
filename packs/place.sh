#!/bin/bash
# place.sh <gün> <bölge> …   Bölgenin yerleri: OSM, Overture ve Foursquare iner, kareler kurulur, sürüme yüklenir.
set -euo pipefail
day=$1; shift; have=$(gh release view "parts-$day" --json assets --jq '.assets[].name')
put() { for try in 1 2 3 4 5; do gh release upload "$1" "$2" --clobber && return; sleep $((try * 15)); done; return 1; }
for id in "$@"; do
  if grep -qx "p-$id.json" <<< "$have"; then echo "$id hazır"; continue; fi
  echo "== $id"; rm -rf raw* out site; country=$(python3 -I packs/regions.py country regions.json "$id"); url=$(python3 -I packs/regions.py url regions.json "$id")-$day.osm.pbf; area=areas.json.gz:$id
  curl -fsSL --retry 6 --retry-delay 20 --retry-all-errors -A 'map-pack-builder/1.0' -o raw.osm.pbf "$url"
  echo "$(curl -fsSL --retry 6 --retry-delay 20 --retry-all-errors -A 'map-pack-builder/1.0' "$url.md5" | cut -d' ' -f1)  raw.osm.pbf" | md5sum -c -
  python3 -I packs/overture.py raw.overture.parquet "$area"; python3 -I packs/foursquare.py raw.foursquare.parquet "$country" "$area"
  if [ -d "lists/$country" ]; then mkdir raw.lists; cp "lists/$country"/*.jsonl raw.lists/ 2>/dev/null || true; python3 -I packs/listed.py raw.lists "$country"; fi
  /usr/bin/time -f '%M KB bellek, %E' python3 -I packs/places.py "$country" raw.osm.pbf out "$area"; rm -f raw.osm.pbf
  python3 -I packs/world.py part site "$id" out; mv "site/$id.json" "site/p-$id.json"; python3 -I packs/world.py known "site/known-$id.json" out
  # Dizin parçası en son yüklenir: o varsa bölge tamamdır.
  for f in site/*.bin; do put "maps-$day" "$f"; done; put "parts-$day" "site/known-$id.json"; put "parts-$day" "site/p-$id.json"
done
