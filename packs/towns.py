"""İki kıtanın kent ve kasabaları: uygulamanın içinde durur, haritası inmemiş yerin adı çevrimdışıyken de aranabilsin diye.

    python3 -I towns.py <dosya.parquet> <çıktı klasörü>      dosya yoksa Overture'ın "divisions" verisinden indirir (ODbL; kaynağı OpenStreetMap ve geoBoundaries)

Çıktı: <klasör>/known/00.json; world.py ünlü yerlerle birleştirir.

Gerekenler: pip install duckdb
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from overture import RELEASE
from places import fold

# İki kıta: Avrupa (Türkiye, Kıbrıs ve Gürcistan dahil, Rusya hariç) ve Amerika (ABD, Kanada, Porto Riko, Virjin Adaları)
COUNTRIES = 'AL AD AT AX BY BE BA BG HR CY CZ DK EE FO FI FR DE GE GR GG JE HU IS IE IM IT XK LV LI LT LU MK MT MD MC ME NL NO PL PT RO SM RS SJ SK SI ES SE CH TR UA GB GI VA US CA PR VI'.split()
TONGUES = ('en', 'tr', 'de', 'fr', 'es', 'it')


def download(path):
    import duckdb
    db = duckdb.connect(); db.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET memory_limit='4GB'; SET http_retries=6; SET http_timeout=60000")
    db.execute(f"""COPY (SELECT names.primary AS name, list_distinct([{', '.join(f"names.common['{t}']" for t in TONGUES)}]) AS also, len(map_keys(names.common)) AS tongues, subtype, class, country, population, wikidata,
          list_transform(hierarchies[1], lambda h: [h.subtype, h.name]) AS up, (bbox.xmin + bbox.xmax) / 2 AS lon, (bbox.ymin + bbox.ymax) / 2 AS lat
        FROM read_parquet('s3://overturemaps-us-west-2/release/{RELEASE}/theme=divisions/type=division/*') WHERE country IN ({', '.join(f"'{c}'" for c in COUNTRIES)}) AND subtype IN ('locality', 'borough', 'macrohood', 'neighborhood')) TO '{path}' (FORMAT parquet, COMPRESSION zstd)""")


def fame(kind, size, people, tongues):
    """Ün, places.py'dekiyle aynı ölçüde: kent 9, kasaba 7. Köyün nüfusuna, semtin kaç dilde adı olduğuna bakılır; bilinmeyenler alınmaz. Dünyaca bilinen kent 11'e çıkar: "London" yazan, Ontario'dakinden çok İngiltere'dekini arıyordur."""
    people, tongues = people or 0, tongues or 0
    if kind == 'locality':
        if size == 'city': return 9 + (tongues >= 60) + (tongues >= 110)
        if size == 'town': return 7
        return 6 if people >= 10_000 else 4 if people >= 3_000 else 3 if people >= 1_000 else 2 if tongues >= 8 else None
    return 6 if tongues >= 40 else 4 if tongues >= 15 else 3 if tongues >= 6 else None


def main():
    import duckdb
    path, out = sys.argv[1:3]; os.path.exists(path) or download(path); seen, rows = {}, []
    for name, also, tongues, kind, size, country, people, up, lo, la in duckdb.execute(f"SELECT name, also, tongues, subtype, class, country, population, up, lon, lat FROM '{path}' WHERE name IS NOT NULL ORDER BY population DESC NULLS LAST, tongues DESC NULLS LAST").fetchall():
        famous = fame(kind, size, people, tongues)
        if famous is None: continue
        # Aynı yer hem kent hem ilçe diye iki kez yazılmış olabilir.
        key = fold(name); near = seen.setdefault(key, [])
        if any(abs(a - la) < .06 and abs(o - lo) < .08 for a, o in near): continue
        near.append((la, lo)); level = dict((a, b) for a, b in up or []); region = level.get('region') or level.get('county') or ''; nation = level.get('country') or ''
        others = '|'.join(dict.fromkeys(f for n in also or [] if n and (f := fold(n).replace('|', ' ').strip()) != key))
        rows.append(('town', name, f"||{'' if region == name else region}|{nation}", round(la, 5), round(lo, 5), famous, others or None))
    os.makedirs(f'{out}/known', exist_ok=True); json.dump(rows, open(f'{out}/known/00.json', 'w'), ensure_ascii=False, separators=(',', ':')); print(len(rows), 'yerleşim')


if __name__ == '__main__': main()
