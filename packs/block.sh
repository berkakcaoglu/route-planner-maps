#!/bin/bash
# block.sh <gün> <parça adı> <kutu> <kesik> …   Parçanın yol karoları kurulur, dosyaları ve düğüm izleri sürüme yüklenir.
set -euo pipefail
day=$1 name=$2 box=$3; shift 3
source packs/hub.sh; if has "parts-$day" "$name.json"; then echo "$name hazır"; exit; fi
sudo rm -rf /usr/share/dotnet /usr/local/lib/android /opt/ghc /usr/local/.ghcup /opt/hostedtoolcache/CodeQL /usr/share/swift || true
room() { df --output=avail -k "$1" 2>/dev/null | tail -1 || echo 0; }
sudo mkdir -p /mnt/work && sudo chown "$(id -un)" /mnt/work; export WORK=$PWD/work; mkdir -p "$WORK"; if (( $(room /mnt/work) > $(room "$WORK") )); then WORK=/mnt/work; fi
echo "çalışma yeri $WORK, boş $(( $(room "$WORK") / 1048576 )) GB, bellek $(free -g | awk '/Mem/{print $2}') GB, çekirdek $(nproc)"
( while sleep 120; do echo "  disk $(du -sm "$WORK" 2>/dev/null | cut -f1) MB, boş $(( $(room "$WORK") / 1024 )) MB, bellek $(free -m | awk '/Mem/{print $3}') MB"; done ) & watch=$!
printf '%s.osm.pbf\n' "$@" | take "cut-$day" "$WORK/in"; du -sm "$WORK/in"
for c in "$@"; do [ -s "$WORK/in/$c.osm.pbf" ] || { echo "kesik inmedi: $c"; exit 1; }; done
python3 packs/roads.py build "$WORK/out" "$box" borders.osm.pbf "$WORK"/in/*.osm.pbf
python3 packs/world.py part "$WORK/site" "$name" "$WORK/out"; mv "$WORK/out/seams.json" "$WORK/site/seams-$name.json"; kill $watch
# Dizin parçası en son yüklenir: o varsa parça tamamdır.
for f in "$WORK"/site/*.bin; do put "maps-$day" "$f"; done; put "parts-$day" "$WORK/site/seams-$name.json"; put "parts-$day" "$WORK/site/$name.json"
