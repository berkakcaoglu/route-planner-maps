"""Yolların hızı: levhadaki sınır değil, gerçekte gidilen ortalama.

Valhalla kendi başına levhadaki hızı kullanır; uzun yolda süre %10-25 kısa çıkar (Türkiye'de 432 km'ye 3 sa 33 dk). Hazır hız tablosu (`default_speeds_config`) ise levhayı ve yolun
yüzeyini hiç dikkate almaz: 30 km/s'lik geçitle açık yolu, toprak yolla asfaltı bir tutar. Burada ikisi birleştirilir: ülkenin o tür yoldaki ortalaması ile bu yolun levhasından beklenen
hızın geometrik ortalaması, yüzeye göre azaltılmış. Süresi iyi bilinen 44 yolculukta ortalama hata %14'ten %6'ya indi (Aralık 2026). Işıklı kavşakta biten yola bekleme payı eklenir: kıyı yolu gibi
ışıklarla dolu bölünmüş yollarda levha hızına hiç ulaşılmaz.

Tablo: OpenStreetMapSpeeds/schema (MIT), GPS izlerinden ülke ülke çıkarılmış ortalamalar. Az veriyle hesaplanmış değerler Avrupa ortancasına yaklaştırılır.

    python3 -I speeds.py table <default_speeds.json> <karo klasörü> <speeds.json>   ülke tablosunu kurar; levha ortalamaları verilen karolardan sayılır
    python3 -I speeds.py show <karo.gph[.gz]>                                        bir karonun özeti
`roads.py build`, yol düzeyleri ayrıldıktan sonra ve otoyol kısayolları kurulmadan önce `write` çağırır: kenarların yoğunluğu ancak o aşamada yazılıdır, kısayollar da yeni hızlardan hesaplanır.
"""
import glob, gzip, json, os, statistics, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
AREAS, KINDS = ('rural', 'suburban', 'urban'), {'way': 7, 'link_exiting': 5, 'link_turning': 5, 'roundabout': 7}
EUROPE = 'AL AD AT BY BE BA BG HR CY CZ DK EE FI FR GE DE GR HU IS IE IT XK LV LT LU MT MD ME NL MK NO PL PT RO RS SK SI ES SE CH TR UA GB'.split()
SMALL = {'AX': 'FI', 'FO': 'DK', 'GG': 'GB', 'JE': 'GB', 'IM': 'GB', 'GI': 'ES', 'LI': 'CH', 'MC': 'FR', 'SM': 'IT', 'VA': 'IT', 'PR': 'US', 'VI': 'US', 'PM': 'CA'}
LANDS = EUROPE + ['US', 'CA']
# Levhanın ne kadarına ulaşılır; sütunlar otoyoldan mahalle arasına. ABD ve Kanada'da otoyolda levhaya daha yakın gidilir.
REACH = np.array([[.88, .88, .80, .75, .70, .60, .45], [.86, .75, .62, .60, .58, .52, .46], [.75, .60, .47, .46, .46, .43, .42]])
WEST = {'US': (.94, .92, .85), 'CA': (.94, .92, .85)}
RAISE = np.array([[1.05, 1.03, 1.05, 1.05, 1.05, 1.05, 1.05], [1.05, 1, 1, 1, 1, 1, 1], [1.05, 1, 1, 1, 1, 1, 1]])
SURFACE = np.array([1, 1, .85, .8, .65, .65, .5, .5])
ROAD, RAMP, TURN, ALLEY, CULDESAC, LIVING, SERVICE = 0, 1, 2, 5, 9, 10, 11
# Işıkta ortalama bekleme (saniye). Kentteki ortalama hız beklemeyi zaten içerir, orada az eklenir.
WAIT = np.array([12, 10, 4])
VEHICLE = 1 | 8 | 32 | 64 | 128 | 512 | 1024  # kVehicularAccess: araba, kamyon, taksi, otobüs, toplu yolculuk, moped, motosiklet


def read(tile):
    """Karonun kenarları (baldr/directededge.h, nodeinfo.h, admin.h, graphtileheader.h; Valhalla 3.9)."""
    u = lambda at, n=8: int.from_bytes(tile[at:at + n], 'little')
    nodes, count = u(40) & 0x1FFFFF, u(40) >> 21 & 0x1FFFFF
    assert not u(56) and not u(64) & 0xFFFFFF, 'karo beklenen biçimde değil: toplu taşıma kaydı var'
    at = 272 + nodes * 32 + (u(48, 4) & 0x3FFFFF) * 8; signs, turns, limits, lands = u(64) >> 24 & 0xFFFFFF, u(52, 4) & 0x1FFFFF, u(72) & 0xFFFFFF, u(72) >> 24 & 0xFFFF
    where = at + count * 48 + limits * 16 + (signs + turns) * 8
    codes = [bytes(tile[where + i * 16 + 8:where + i * 16 + 10]).decode('latin1').strip('\0') for i in range(lands)]
    assert all(not c or (c.isalpha() and c.isupper()) for c in codes), 'karo beklenen biçimde değil: ülke kodları okunamadı'
    N = np.frombuffer(tile, '<u8', nodes * 4, 272).reshape(-1, 4); D = np.frombuffer(tile, '<u8', count * 6, at).reshape(-1, 6)
    field = lambda a, word, bit, size: (a[:, word] >> np.uint64(bit) & np.uint64((1 << size) - 1)).astype(np.int64)
    many = field(N, 1, 21, 7); assert many.sum() == count, 'karo beklenen biçimde değil: kenar sayısı tutmuyor'
    e = {n: field(D, *p) for n, p in dict(speed=(2, 0, 8), use=(2, 40, 6), density=(2, 50, 4), rank=(2, 54, 3), surface=(2, 57, 3), circle=(2, 61, 1), ahead=(3, 0, 12), back=(3, 12, 12), light=(3, 51, 1), inner=(3, 48, 1), sign=(3, 47, 1), length=(4, 32, 24), short=(5, 60, 1), guess=(5, 61, 1), link=(5, 63, 1)).items()}
    return at, codes, {**e, 'land': np.repeat(field(N, 1, 28, 12), many), 'left': np.repeat(field(N, 1, 61, 1), many), 'area': (e['density'] > 5).astype(np.int64) + (e['density'] > 10), 'drive': ((e['ahead'] | e['back']) & VEHICLE) > 0}


def load(path=os.path.join(HERE, 'speeds.json')):
    """Ülke kodu → (yol, çıkış, bağlantı, göbek, levha) dizileri; bilinmeyen ülke Avrupa ortancasıdır."""
    data = json.load(open(path)); return {c: {k: np.array(v, float) for k, v in t.items()} for c, t in data['lands'].items()}


def speeds(e, codes, table):
    """Her kenarın yeni hızı. Vapur, avlu yolu, otopark, tarla yolu ve taşıta kapalı yol olduğu gibi kalır."""
    old = e['speed'].astype(float); new = old.copy(); known = [table.get(SMALL.get(c, c)) or table[''] for c in codes] or [table['']]
    pick = {k: np.stack([t[k] for t in known]) for k in known[0]}; land = np.minimum(e['land'], len(known) - 1); area, rank, factor = e['area'], e['rank'], SURFACE[e['surface']]
    plain = e['drive'] & (e['short'] == 0) & (old > 0); posted = e['guess'] == 0
    m = plain & np.isin(e['use'], (ROAD, CULDESAC)) & (rank < 7) & (e['circle'] == 0) & (e['link'] == 0); a, r, c = area[m], rank[m], land[m]
    mean, usual = pick['way'][c, a, r], pick['limit'][c, a, r]; limit = np.where(posted[m], old[m], usual)
    v = np.sqrt(mean * np.sqrt(limit / usual) * limit * pick['reach'][c, a, r]) * factor[m]; new[m] = np.where(posted[m], np.minimum(v, limit * .97), v)
    m = plain & (e['link'] > 0) & (rank < 5) & np.isin(e['use'], (ROAD, RAMP, TURN)); kind = np.where(e['sign'][m] > 0, pick['link_exiting'][land[m], area[m], rank[m]], pick['link_turning'][land[m], area[m], rank[m]]); new[m] = np.sqrt(kind * old[m])
    m = plain & (e['circle'] > 0) & (rank < 7) & (e['link'] == 0); new[m] = np.sqrt(pick['roundabout'][land[m], area[m], rank[m]] * old[m])
    m = plain & np.isin(e['use'], (ALLEY, LIVING, SERVICE)); new[m] = np.maximum(old[m] * .65, np.minimum(old[m], 10))
    # Sonunda ışık olan kenar bekleme kadar yavaşlar. Büyük bir kavşağın içindeki ikinci ışık aynı bekleyiştir.
    m = plain & (e['light'] > 0) & (e['inner'] == 0) & ~((e['left'] > 0) & (e['length'] < 80)); metre = np.maximum(e['length'][m], 1) * 3.6; new[m] = metre / (metre / np.maximum(new[m], 1) + WAIT[area[m]])
    return np.clip(np.rint(new), np.minimum(old, 5), 140).astype(np.int64)


def patch(job):
    path, table = job
    with open(path, 'rb') as f: tile = bytearray(f.read())
    at, codes, e = read(bytes(tile)); new = speeds(e, codes, table); old = e['speed']
    raw = np.frombuffer(tile, np.uint8); raw[at + 16 + 48 * np.arange(len(new))] = new.astype(np.uint8)  # hız, üçüncü sözcüğün ilk baytıdır
    with open(path, 'wb') as f: f.write(tile)
    return len(new), int((new != old).sum()), int((e['length'] * (e['drive'] & (e['short'] == 0))).sum()), float((e['length'] / np.maximum(old, 1) * e['drive']).sum()), float((e['length'] / np.maximum(new, 1) * e['drive']).sum())


def write(folder, cores):
    """Klasördeki bütün karoların hızını yerinde değiştirir."""
    table = load(); files = glob.glob(f'{folder}/**/*.gph', recursive=True)
    with ProcessPoolExecutor(cores) as pool: done = list(pool.map(patch, ((f, table) for f in files), chunksize=8))
    total = [sum(d[i] for d in done) for i in range(5)]; return f'{len(files)} karoda {total[0]} kenardan {total[1]} tanesinin hızı yazıldı; süre {total[4] / max(total[3], 1):.2f} katı'


def tally(path):
    """Karodaki levhalı yolların uzunluğu ve ortalama levhası: {(ülke, çevre, sınıf): [metre, metre × km/s]}."""
    with (gzip.open if path.endswith('.gz') else open)(path, 'rb') as f: _, codes, e = read(f.read())
    m = e['drive'] & (e['short'] == 0) & (e['guess'] == 0) & (e['use'] == ROAD) & (e['link'] == 0) & (e['circle'] == 0) & (e['rank'] < 7); key, out = e['land'] * 100 + e['area'] * 10 + e['rank'], {}
    for k in np.unique(key[m]): x = m & (key == k); out[codes[k // 100], int(k // 10 % 10), int(k % 10)] = (int(e['length'][x].sum()), int((e['length'] * e['speed'])[x].sum()))
    return out


def build(source, tiles, out):
    rows = {r['iso3166-1']: r for r in json.load(open(source)) if r.get('iso3166-1') in LANDS and not r.get('iso3166-2')}; signs = {}
    with ProcessPoolExecutor() as pool:
        for part in pool.map(tally, glob.glob(f'{tiles}/**/*.gph*', recursive=True), chunksize=16):
            for (c, a, r), (length, total) in part.items():
                for who in (SMALL.get(c, c), 'US' if SMALL.get(c, c) in WEST else ''): x = signs.setdefault((who, a, r), [0, 0]); x[0] += length; x[1] += total
    middle = {(a, k, i): statistics.median([v for c in EUROPE if (v := rows[c][AREAS[a]][k][i])]) for a in range(3) for k, n in KINDS.items() for i in range(n)}
    def value(c, a, k, i):
        m, v = middle[a, k, i], (rows.get(c) or {}).get(AREAS[a], {}).get(k, [0] * 8)[i] or 0
        if c in WEST: return v or rows['US'][AREAS[a]][k][i] or m
        return min(max(v, .8 * m), 1.25 * m) if v else m
    def limit(c, a, i):
        g = signs.get(('US' if c in WEST else '', a, i), [1, 50]); x = signs.get((c, a, i), [0, 0]); return (x[1] + 3e5 * g[1] / g[0]) / (x[0] + 3e5)
    lands = {}
    for c in ['', *LANDS]:
        reach = REACH.copy(); reach[:, 0] = WEST.get(c, reach[:, 0])
        lands[c] = {k: [[round(value(c, a, k, i) * (RAISE[a][i] if k == 'way' else 1), 1) for i in range(n)] for a in range(3)] for k, n in KINDS.items()} | {'limit': [[round(limit(c, a, i), 1) for i in range(7)] for a in range(3)], 'reach': [[round(x, 3) for x in r] for r in reach.tolist()]}
    json.dump({'about': 'Average driving speeds per country, surroundings (rural, suburban, urban) and road class. Speeds from github.com/OpenStreetMapSpeeds/schema (MIT License, Copyright (c) 2021 OpenStreetMapSpeeds), outliers limited; average posted limits counted from OpenStreetMap (ODbL).', 'lands': lands}, open(out, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(len(lands), 'ülke', os.path.getsize(out), 'bayt')


if __name__ == '__main__':
    if sys.argv[1] == 'table': build(*sys.argv[2:])
    elif sys.argv[1] == 'show':
        with (gzip.open if sys.argv[2].endswith('.gz') else open)(sys.argv[2], 'rb') as f: _, codes, e = read(f.read())
        new = speeds(e, codes, load()); print(codes, len(new), 'kenar')
        for r in range(8):
            for a in range(3):
                m = (e['rank'] == r) & (e['area'] == a) & (e['use'] == ROAD) & e['drive']; L = e['length'][m].sum()
                if L > 2000: print(AREAS[a], 'sınıf', r, f'{L / 1000:.0f} km', 'eski', round(float((e['length'] * e['speed'])[m].sum() / L)), 'yeni', round(float((e['length'] * new)[m].sum() / L)))
