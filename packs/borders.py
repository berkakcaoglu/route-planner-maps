"""Ülke sınırları: Valhalla yolun hangi ülkede olduğunu buradan bilir (İngiltere'de, Kıbrıs'ta soldan gidilir; ülkeye özgü yol kuralları).

    python3 -I borders.py <sınırlar.parquet> <çıktı.osm.pbf>      dosya yoksa Overture'ın "divisions" verisinden indirir (ODbL; kaynağı OpenStreetMap ve geoBoundaries)

Kesilmiş ülke dosyalarında sınır ilişkileri yarım kalır; o yüzden sınırlar ayrı bir kaynaktan gelir ve Valhalla'nın okuduğu biçimde yazılır.

Gerekenler: pip install duckdb osmium shapely
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from overture import RELEASE

FINE = .0002  # 20 metre: sınırın iki yakasındaki yollar karışmasın diye
LEVEL = {'FR': {'admin_level': '3', 'name': 'France métropolitaine', 'name:en': 'Metropolitan France'}}  # Valhalla Fransa'yı denizaşırı topraklarıyla değil, bu adla arar


def download(path):
    import duckdb
    db = duckdb.connect(); db.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET http_retries=6; SET http_timeout=60000")
    db.execute(f"""COPY (SELECT country, class, names.primary AS name, names.common['en'] AS english, geometry FROM read_parquet('s3://overturemaps-us-west-2/release/{RELEASE}/theme=divisions/type=division_area/*') WHERE subtype IN ('country', 'dependency')) TO '{path}' (FORMAT parquet)""")


def main():
    import duckdb, osmium, shapely
    src, out = sys.argv[1:3]; os.path.exists(src) or download(src); from regions import COUNTRIES
    db = duckdb.connect(); db.execute('INSTALL spatial; LOAD spatial'); shapes = {}
    # Karasularını da kapsayan sınır varsa o alınır: köprüler, vapurlar ve kıyı yolları dışarıda kalmasın.
    for code, kind, name, english, wkb in db.execute(f"SELECT country, class, name, english, ST_AsWKB(geometry) FROM '{src}' WHERE country IN ({', '.join(repr(c) for c in COUNTRIES)}) ORDER BY country, class = 'maritime'").fetchall():
        shapes[code] = (name, english or name, shapely.from_wkb(bytes(wkb)))
    missing = set(COUNTRIES) - set(shapes); node = way = 0; nodes, ways, relations = [], [], []
    for number, (code, (name, english, shape)) in enumerate(sorted(shapes.items()), 1):
        shape = shapely.make_valid(shapely.simplify(shape, FINE)); members = []
        for part in shapely.get_parts(shape):
            if part.geom_type != 'Polygon' or part.area < 1e-7: continue
            for ring, role in [(part.exterior, 'outer'), *((r, 'inner') for r in part.interiors)]:
                pts = list(ring.coords)[:-1]; refs = []
                for lo, la in pts: node += 1; nodes.append(osmium.osm.mutable.Node(id=node, location=(lo, la), version=1)); refs.append(node)
                for a in range(0, len(refs), 1500):  # bir yolda en çok 2000 nokta olur
                    way += 1; ways.append(osmium.osm.mutable.Way(id=way, nodes=[*refs[a:a + 1501], *([refs[0]] if a + 1501 > len(refs) else [])], version=1, tags={'boundary': 'administrative', 'admin_level': '2'})); members.append(('w', way, role))
        relations.append(osmium.osm.mutable.Relation(id=number, version=1, members=members, tags={'type': 'boundary', 'boundary': 'administrative', **LEVEL.get(code, {'admin_level': '2', 'name': name, 'name:en': english}), 'ISO3166-1': code, 'ISO3166-1:alpha2': code}))
    with osmium.SimpleWriter(out, overwrite=True) as put:
        for o in (*nodes, *ways, *relations): put.add(o)
    print(len(shapes), 'ülke', node, 'nokta', os.path.getsize(out), 'bayt; sınırı bulunamayan:', sorted(missing) or 'yok')


if __name__ == '__main__': main()
