# hub.sh   Sürüm dosyalarını indirme ve yükleme; öteki betikler içine alır (source).
# İndirme ve "var mı" sorusu dosyanın kendi adresine gider: GitHub API'sinin saatte 1.000 istek sınırına sayılmaz. Yükleme sayılır; sınıra takılınca yenilenmesi beklenir.
HUB=https://github.com/${GITHUB_REPOSITORY:?}/releases/download
# has <sürüm> <dosya>
has() { [ "$(curl -sIL --max-time 60 --retry 6 --retry-delay 20 --retry-all-errors -o /dev/null -w '%{http_code}' "$HUB/$1/$2")" = 200 ]; }
# take <sürüm> <klasör>   Dosya adlarını satır satır okur, sekizer sekizer indirir. Bağlantı koparsa yeniden dener; sürümde olmayan dosya eksik kalır.
take() {
  local names; names=$(cat); mkdir -p "$2"
  for round in 1 2 3 4 5; do
    left=$(while read -r n; do [ -z "$n" ] || [ -s "$2/$n" ] || echo "$n"; done <<< "$names"); [ -n "$left" ] || return 0
    (( round == 1 )) || sleep $((round * 10))
    xargs -P 8 -I{} sh -c 'curl -fsSL --connect-timeout 30 --speed-limit 1000 --speed-time 120 --retry 4 --retry-delay 15 -o "$1/$2.part" "$3/$2" && mv "$1/$2.part" "$1/$2" || rm -f "$1/$2.part"' _ "$2" {} "$HUB/$1" <<< "$left"
  done
  while read -r n; do [ -z "$n" ] || [ -s "$2/$n" ] || echo "inmedi: $1/$n" >&2; done <<< "$names"
}
# put <sürüm> <dosya>   Bir saate yakın dener.
put() { for try in $(seq 1 14); do gh release upload "$1" "$2" --clobber && return; sleep $((try < 4 ? try * 20 : 300)); done; return 1; }
