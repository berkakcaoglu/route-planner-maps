"""İki kıtanın kent ve kasabaları: uygulamanın içinde durur, haritası inmemiş yerin adı çevrimdışıyken de aranabilsin diye.

    python3 -I towns.py <dosya.parquet> <çıktı klasörü>      dosya yoksa Overture'ın "divisions" verisinden indirir (ODbL; kaynağı OpenStreetMap ve geoBoundaries)

Çıktı: <klasör>/known/00.json; world.py ünlü yerlerle birleştirir.

Gerekenler: pip install duckdb
"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from overture import RELEASE
from places import fold

# İki kıta: Avrupa (Türkiye, Kıbrıs ve Gürcistan dahil, Rusya hariç) ve Amerika (ABD, Kanada, Porto Riko, Virjin Adaları)
COUNTRIES = 'AL AD AT AX BY BE BA BG HR CY CZ DK EE FO FI FR DE GE GR GG JE HU IS IE IM IT XK LV LI LT LU MK MT MD MC ME NL NO PL PT RO SM RS SJ SK SI ES SE CH TR UA GB GI VA US CA PR VI'.split()
TONGUES = ('en', 'tr', 'de', 'fr', 'es', 'it')
# "austin tx", "calgary ab"
SHORT = dict(p.split(':') for p in ('Alabama:AL,Alaska:AK,Arizona:AZ,Arkansas:AR,California:CA,Colorado:CO,Connecticut:CT,Delaware:DE,District of Columbia:DC,Florida:FL,Georgia:GA,Hawaii:HI,Idaho:ID,Illinois:IL,Indiana:IN,Iowa:IA,Kansas:KS,Kentucky:KY,Louisiana:LA,Maine:ME,Maryland:MD,'
    'Massachusetts:MA,Michigan:MI,Minnesota:MN,Mississippi:MS,Missouri:MO,Montana:MT,Nebraska:NE,Nevada:NV,New Hampshire:NH,New Jersey:NJ,New Mexico:NM,New York:NY,North Carolina:NC,North Dakota:ND,Ohio:OH,Oklahoma:OK,Oregon:OR,Pennsylvania:PA,Rhode Island:RI,South Carolina:SC,South Dakota:SD,Tennessee:TN,'
    'Texas:TX,Utah:UT,Vermont:VT,Virginia:VA,Washington:WA,West Virginia:WV,Wisconsin:WI,Wyoming:WY,Puerto Rico:PR,Alberta:AB,British Columbia:BC,Manitoba:MB,New Brunswick:NB,Newfoundland and Labrador:NL,Nova Scotia:NS,Northwest Territories:NT,Nunavut:NU,Ontario:ON,Prince Edward Island:PE,Québec:QC,Quebec:QC,Saskatchewan:SK,Yukon:YT').split(','))


def download(path):
    import duckdb
    db = duckdb.connect(); db.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET memory_limit='4GB'; SET http_retries=6; SET http_timeout=60000")
    db.execute(f"""COPY (SELECT names.primary AS name, list_distinct([{', '.join(f"names.common['{t}']" for t in TONGUES)}]) AS also, names.common['en'] AS en, names.common['tr'] AS tr, len(map_keys(names.common)) AS tongues, id, subtype, class, country, population, wikidata,
          list_transform(hierarchies[1], lambda h: [h.subtype, h.name, h.division_id]) AS up, (bbox.xmin + bbox.xmax) / 2 AS lon, (bbox.ymin + bbox.ymax) / 2 AS lat
        FROM read_parquet('s3://overturemaps-us-west-2/release/{RELEASE}/theme=divisions/type=division/*') WHERE country IN ({', '.join(f"'{c}'" for c in COUNTRIES)}) AND subtype IN ('country', 'dependency', 'region', 'county', 'locality', 'borough', 'macrohood', 'neighborhood')) TO '{path}' (FORMAT parquet, COMPRESSION zstd)""")


def fame(kind, size, people, tongues):
    """Ün, places.py'dekiyle aynı ölçüde: kent 9, kasaba 7. Köyün nüfusuna, semtin kaç dilde adı olduğuna bakılır; bilinmeyenler alınmaz. Dünyaca bilinen kent 11'e çıkar: "London" yazan, Ontario'dakinden çok İngiltere'dekini arıyordur."""
    people, tongues = people or 0, tongues or 0
    if kind == 'locality':
        if size == 'city': return 9 + (tongues >= 60) + (tongues >= 110)
        if size == 'town': return 7
        return 6 if people >= 10_000 else 4 if people >= 3_000 else 3 if people >= 1_000 else 2 if tongues >= 8 else None
    return 6 if tongues >= 40 else 4 if tongues >= 15 else 3 if tongues >= 6 else None


def tidy(name):
    """Türkçe adlardaki ek, ters ve yanlış çeviriler: "Burgaz (il)", "Bölgesi Peloponnese", "Winnipeg Nehri", "Aziz Turpe" (Saint-Tropez), "Beled ül-Velid" (Valladolid)."""
    name = re.sub(r'\s*\((il|bölge|eyalet)\)$| (ili|bölgesi)$', '', name or '', flags=re.I); return '' if re.search(r"^(Bölgesi|Azize?) | (Nehri|Gölü|Dağı|Parkı|Savaşı|Yerleşimi)$|ül-|'n[ıi]n$", name) else name


def main():
    """Satır: tür, ad, ayrıntı, enlem, boylam, ün, öteki adları, yalnız aramada geçen sözcükler. Ayrıntı: "||bölge|ülke|ülke kodu|İngilizce adı|Türkçe adı|bölgenin İngilizcesi|bölgenin Türkçesi"; aynı olan ad yazılmaz. app/src/data/tongue.ts okur."""
    import duckdb
    path, out = sys.argv[1:3]; os.path.exists(path) or download(path); seen, rows = {}, []
    names = {i: (en or '', tidy(tr)) for i, en, tr in duckdb.execute(f"SELECT id, en, tr FROM '{path}' WHERE subtype IN ('country', 'dependency', 'region', 'county')").fetchall()}
    for name, also, en, tr, tongues, kind, size, country, people, up, lo, la in duckdb.execute(f"SELECT name, also, en, tr, tongues, subtype, class, country, population, up, lon, lat FROM '{path}' WHERE name IS NOT NULL AND subtype IN ('locality', 'borough', 'macrohood', 'neighborhood') ORDER BY population DESC NULLS LAST, tongues DESC NULLS LAST").fetchall():
        famous = fame(kind, size, people, tongues)
        if famous is None: continue
        # Aynı yer hem kent hem ilçe diye iki kez yazılmış olabilir.
        key = fold(name); near = seen.setdefault(key, [])
        if any(abs(a - la) < .06 and abs(o - lo) < .08 for a, o in near): continue
        near.append((la, lo)); level = {k: (n, i) for k, n, i in up or []}; region, rid = level.get('region') or level.get('county') or ('', None); nation, nid = level.get('country') or ('', None)
        if region == name: region, rid = '', None
        others = '|'.join(dict.fromkeys(f for n in also or [] if n and (f := fold(n).replace('|', ' ').strip()) != key))
        other = lambda a, b: '' if not a or a == b else a.replace('|', ' ')
        region_en, region_tr = names.get(rid, ('', '')) if region else ('', '')
        detail = '|'.join(['', '', region, nation, country, other(en, name), other(tidy(tr), name), other(region_en, region), other(region_tr, region)]).rstrip('|')
        more = ' '.join(dict.fromkeys(w for w in (*names.get(nid, ('', '')), {'US': 'USA ABD', 'GB': 'UK'}.get(country), region_en, region_tr, SHORT.get(region if country in ('US', 'CA') else None)) if w and w not in (nation, region)))
        rows.append(('town', name, detail, round(la, 5), round(lo, 5), famous, others or None, more or None))
    os.makedirs(f'{out}/known', exist_ok=True); json.dump(rows, open(f'{out}/known/00.json', 'w'), ensure_ascii=False, separators=(',', ':')); print(len(rows), 'yerleşim')


if __name__ == '__main__': main()
