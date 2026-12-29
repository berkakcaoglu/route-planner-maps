#!/bin/bash
# fetch.sh <gün> <bölge> <çıktı.osm.pbf>   Bölgenin o günkü ham verisi iner ve denetlenir. Geofabrik o bölgeyi o gün yayımlamadıysa üst bölgenin dosyasından bölgenin sınırıyla kesilir.
set -euo pipefail
day=$1; id=$2; out=$3; base=$(python3 -I packs/regions.py url regions.json "$id")
# Geofabrik kalabalık bir adresten gelen bağlantıyı bir süre geri çevirebiliyor: on beş dakika beklenir.
get() { curl -fsSL --connect-timeout 30 --speed-limit 1000 --speed-time 120 --retry 4 --retry-delay 60 --retry-all-errors -A 'map-pack-builder/1.0' "$@"; }
sound() { echo "$(get "$1.md5" | cut -d' ' -f1)  $2" | md5sum -c -; }
# Yalnız "böyle bir dosya yok" yanıtı üst bölgeye götürür; bağlantı sorunu götürmez.
if [ "$(curl -sIL --max-time 60 --retry 4 --retry-delay 60 --retry-all-errors -o /dev/null -w '%{http_code}' -A 'map-pack-builder/1.0' "$base-$day.osm.pbf")" != 404 ]; then
  get -o "$out" "$base-$day.osm.pbf"; sound "$base-$day.osm.pbf" "$out"; exit
fi
# .../north-america/canada/yukon/yukon → .../north-america/canada/canada
up=$(dirname "$(dirname "$base")"); up=$up/$(basename "$up"); echo "$id: $day dosyası yok, $(basename "$up") dosyasından kesiliyor"
command -v osmium > /dev/null || { sudo apt-get update -qq; sudo apt-get install -y -qq osmium-tool > /dev/null; }
get -o whole.osm.pbf "$up-$day.osm.pbf"; sound "$up-$day.osm.pbf" whole.osm.pbf; get -o part.poly "$base.poly"
osmium extract -p part.poly -s smart -S types=any --set-bounds --overwrite -o "$out" whole.osm.pbf; rm -f whole.osm.pbf part.poly; ls -la "$out"
