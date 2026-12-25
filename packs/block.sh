#!/bin/bash
# block.sh <gün> <parça adı> <kutu> <kesik> …   Parçanın yol karoları kurulur, dosyaları ve düğüm izleri sürüme yüklenir.
set -euo pipefail
day=$1 name=$2 box=$3; shift 3
if gh release view "parts-$day" --json assets --jq '.assets[].name' | grep -qx "$name.json"; then echo "$name hazır"; exit; fi
sudo rm -rf /usr/share/dotnet /usr/local/lib/android /opt/ghc /usr/local/.ghcup /opt/hostedtoolcache/CodeQL /usr/share/swift || true
room() { df --output=avail -k "$1" 2>/dev/null | tail -1 || echo 0; }
sudo mkdir -p /mnt/work && sudo chown "$(id -un)" /mnt/work; export WORK=$PWD/work; mkdir -p "$WORK"; if (( $(room /mnt/work) > $(room "$WORK") )); then WORK=/mnt/work; fi
echo "çalışma yeri $WORK, boş $(( $(room "$WORK") / 1048576 )) GB, bellek $(free -g | awk '/Mem/{print $2}') GB, çekirdek $(nproc)"
( while sleep 120; do echo "  disk $(du -sm "$WORK" 2>/dev/null | cut -f1) MB, boş $(( $(room "$WORK") / 1024 )) MB, bellek $(free -m | awk '/Mem/{print $3}') MB"; done ) & watch=$!
mkdir -p "$WORK/in"; for c in "$@"; do for try in 1 2 3 4 5; do gh release download "cut-$day" --pattern "$c.osm.pbf" --dir "$WORK/in" --clobber && break; sleep $((try * 15)); done; done; du -sm "$WORK/in"
python3 packs/roads.py build "$WORK/out" "$box" borders.osm.pbf "$WORK"/in/*.osm.pbf
python3 packs/world.py part "$WORK/site" "$name" "$WORK/out"; mv "$WORK/out/seams.json" "$WORK/site/seams-$name.json"; kill $watch
put() { for try in 1 2 3 4 5; do gh release upload "$1" "$2" --clobber && return; sleep $((try * 15)); done; return 1; }
# Dizin parçası en son yüklenir: o varsa parça tamamdır.
for f in "$WORK"/site/*.bin; do put "maps-$day" "$f"; done; put "parts-$day" "$WORK/site/seams-$name.json"; put "parts-$day" "$WORK/site/$name.json"
