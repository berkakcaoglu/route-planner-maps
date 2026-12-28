"""Kareleri telefonun aralık aralık okuyacağı büyük dosyalara dizer ve dizinini yazar.

    python3 -I world.py <site klasörü> <veri tarihi> [--base <adres/>] [--seed <app/assets/maps>] <çıktı klasörü> [klasör2 …]
    python3 -I world.py part <site klasörü> <parçanın adı> <çıktı klasörü>              yalnız dosyaları ve <ad>.json'u yazar
    python3 -I world.py known <dosya.json> <çıktı klasörü>                              bölgenin herkesçe bilinen yerlerini tek dosyada toplar
    python3 -I world.py seed <app/assets/maps> <bilinenler.json> …                      uygulamanın içinde duran yerleri yazar
    python3 -I world.py join <site klasörü> <veri tarihi> <kök adres/> <ad>.json …      parçaların dizinini birleştirir

Site: world.json      sürüm: tarih, dizinin adı ve izi, dosyaların adresi. Uygulama önce bunu okur; adresi değişmez.
      index.json.gz   hangi kare hangi dosyanın neresinde: {files: [{name, kind, ids (artışlar), sizes}]}. Dosyada kareler boşluksuz dizilidir, başlangıçları boylarının toplamıdır.
      r0-0.bin …      yol karoları (kind 0, 1, 2: düzeyleri), p-0.bin …: yer kareleri (kind 3; sınırdaki karede bölge başına bir parça, başka dosyada da olabilir)
Yan yana kareler dosyada da yan yana durur (Morton sırası): bir kent birkaç aralıkta iner.
"""
import glob, gzip, hashlib, json, os, sqlite3, sys

MOST = 1_900_000_000  # GitHub sürüm dosyası 2 GiB'den küçük olmalı
COLUMNS = (90, 360, 1440, 1440)
KNOWN = 130_000  # uygulamanın içinde duran yer sayısı


def morton(n, columns):
    y, x = divmod(n, columns); return sum((x >> i & 1) << 2 * i | (y >> i & 1) << 2 * i + 1 for i in range(11))


def pour(site, kind, pieces, part=''):
    """pieces: [(numara, dosya)]; part: ayrı bilgisayarda üretilen parçanın adı. Dosya adının sonunda içeriğinin özeti vardır: yeniden yapılan bölge yeni bir ad alır, eski dizini kullanan telefon eski dosyayı bulmaya devam eder."""
    files, put = [], None; pieces.sort(key=lambda p: (morton(p[0], COLUMNS[kind]), p[1]))
    for n, path in pieces:
        with open(path, 'rb') as f: data = f.read()
        if not put or put.tell() + len(data) > MOST:
            if put: put.close()
            files.append({'name': f"{'r%d' % kind if kind < 3 else 'p'}-{part + '-' if part else ''}{len(files)}.bin", 'kind': kind, 'ids': [], 'sizes': []}); put = open(f"{site}/{files[-1]['name']}", 'wb'); last = 0
        put.write(data); files[-1]['ids'].append(n - last); files[-1]['sizes'].append(len(data)); last = n
    if put: put.close()
    for f in files:
        with open(f"{site}/{f['name']}", 'rb') as data: own = f"{f['name'][:-4]}-{hashlib.file_digest(data, 'sha256').hexdigest()[:8]}.bin"
        os.replace(f"{site}/{f['name']}", f'{site}/{own}'); f['name'] = own
    return files


def seed(folder, target):
    """Uygulamanın içinde duran yerler: bütün kentler, ardından en bilinen yerler. Biçimi yer kareleriyle aynıdır; numarası olmayan bir kare gibi eklenir."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from places import fold, tight
    rows = [r for f in folder for path in ([f] if f.endswith('.json') else glob.glob(f'{f}/known/*.json')) for r in json.load(open(path))]
    kept, seen = [], {}; path = f'{target}/known.db'
    for r in sorted(rows, key=lambda r: (r[0] != 'town', -r[5], len(r[1]))):
        # Aynı kent iki kaynaktan, büyük park ya da nehir birkaç parça halinde gelir; biri yeter.
        reach = .15 if r[0] == 'town' else .03; near = seen.setdefault(fold(r[1]), [])
        if any(abs(a - r[3]) < reach and abs(o - r[4]) < reach * 1.4 for a, o in near): continue
        near.append((r[3], r[4])); kept.append(r)
        if len(kept) == KNOWN: break
    rows = kept
    if os.path.exists(path): os.remove(path)
    db = sqlite3.connect(path); db.executescript('''PRAGMA page_size=1024; PRAGMA journal_mode=OFF; PRAGMA user_version=1;
        CREATE TABLE place(kind TEXT, name TEXT, detail TEXT, y INTEGER, x INTEGER, gate INTEGER, fame INTEGER, also TEXT, tight TEXT, more TEXT); CREATE TABLE house(street INTEGER, number TEXT, y INTEGER, x INTEGER, gate INTEGER); CREATE TABLE word(term TEXT, told INTEGER, own INTEGER); CREATE TABLE about(letters TEXT); INSERT INTO about VALUES(NULL);''')
    db.executemany('INSERT INTO place VALUES(?,?,?,?,?,NULL,?,?,?,?)', ((k, n, d, round(la * 1e5), round(lo * 1e5), f, a, tight([fold(n), *filter(None, (a or '').split('|'))]) or None, *(more or [None])) for k, n, d, la, lo, f, a, *more in sorted(rows, key=lambda r: ((r[2].split('|') + ['', '', '', ''])[3:1:-1], r[1]))))
    db.commit(); db.close()
    with open(path, 'rb') as f, open(f'{target}/known.gz', 'wb') as g: g.write(gzip.compress(f.read(), 9, mtime=0))
    os.remove(path); return len(rows), os.path.getsize(f'{target}/known.gz')


def collect(site, folders, part=''):
    files = []
    for kind in range(3): files += pour(site, kind, [(int(os.path.basename(p)[:-3]), p) for f in folders for p in glob.glob(f'{f}/roads/{kind}/*.gz')], part)
    return files + pour(site, 3, [(int(os.path.basename(p).split('-')[0]), p) for f in folders for p in glob.glob(f'{f}/places/*.gz')], part)


def index(site, date, files, base=None):
    data = gzip.compress(json.dumps({'date': date, 'files': files}, separators=(',', ':')).encode(), 9, mtime=0); open(f'{site}/index.json.gz', 'wb').write(data)
    json.dump({'v': 1, 'date': date, 'index': 'index.json.gz', 'size': len(data), 'mark': hashlib.sha256(data).hexdigest()[:10], **({'base': base} if base else {})}, open(f'{site}/world.json', 'w')); return len(data)


def main():
    if sys.argv[1] == 'part':
        site, name, *folders = sys.argv[2:]; os.makedirs(site, exist_ok=True); files = collect(site, folders, name); json.dump(files, open(f'{site}/{name}.json', 'w'), separators=(',', ':'))
        return print({f['name']: (len(f['ids']), sum(f['sizes'])) for f in files}, flush=True)
    if sys.argv[1] == 'known': return json.dump([r for p in sorted(glob.glob(f'{sys.argv[3]}/known/*.json')) for r in json.load(open(p))], open(sys.argv[2], 'w'), ensure_ascii=False, separators=(',', ':'))
    if sys.argv[1] == 'seed': return print('bilinen', seed(sys.argv[3:], sys.argv[2]))
    if sys.argv[1] == 'join':
        site, date, base, *parts = sys.argv[2:]; os.makedirs(site, exist_ok=True); files = [f for p in sorted(parts) for f in json.load(open(p))]; seen, shared = set(), {}
        for f in files:  # yol karosu tek bir parçadan gelmeli; yer karesi sınırda birkaç parçadan gelir
            n = 0
            for d in f['ids']:
                n += d
                if f['kind'] < 3 and (f['kind'], n) in seen: sys.exit(f"{f['name']}: {n} iki parçada birden var")
                seen.add((f['kind'], n))
                if f['kind'] == 3: shared[n] = shared.get(n, 0) + 1
        most = max(shared.values(), default=0); print('sınırda bölünen yer karesi', sum(v > 1 for v in shared.values()), 'en çok', most, 'parça')
        if most > 8: sys.exit('telefondaki raf bir karede en çok 8 parça tutar')  # app/src/data/shelf.ts içindeki partId
        return print(len(files), 'dosya', len(seen), 'kare', sum(sum(f['sizes']) for f in files) // 1_000_000, 'MB, dizin', index(site, date, files, base))
    site, date, *rest = sys.argv[1:]; base = target = None
    while rest[0].startswith('--'):
        if rest[0] == '--base': base = rest[1]
        else: target = rest[1]
        rest = rest[2:]
    os.makedirs(site, exist_ok=True); files = collect(site, rest); size = index(site, date, files, base)
    print({f['name']: (len(f['ids']), sum(f['sizes'])) for f in files}, 'dizin', size, 'bilinen', seed(rest, target) if target else None)


if __name__ == '__main__': main()
