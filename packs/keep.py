"""Haritalar bitene kadar eksik kalan parçaları yeniden başlatır, hepsi hazır olunca birleştirme işini açar. GitHub'da zamanlayıcıyla çalışır (keep.yml).

    python3 -I packs/keep.py <gün>

Bir parçayı yeniden yaptırmak için `parts-<gün>` sürümünden dizin dosyasını silmek yeter: w8n38.json ya da p-turkey.json. Kesitler için `cut-<gün>` sürümünden cut-turkey.json; yollar bütün
kesitler tamamlanınca kurulmaya başlar.
"""
import calendar, json, os, re, subprocess, sys, tempfile, time

LIMIT = '3.5e8'  # roads.yml'deki ile aynı: bloklar aynı bölünsün
TRIES = 80  # bir adım bu kadar kez açıldıysa sorun kendiliğinden geçmeyecek demektir (sayı bütün turların toplamıdır)
LIVE = {'queued', 'in_progress', 'waiting', 'requested', 'pending'}


def run(*args):
    done = subprocess.run(args, capture_output=True, text=True)
    if done.returncode: print(' '.join(args)[:200], '→', done.stderr.strip()[:300], file=sys.stderr); done.check_returncode()
    return done.stdout


def gh(*args, tries=4):
    for left in range(tries - 1, -1, -1):
        try: return run('gh', *args)
        except subprocess.CalledProcessError:
            if not left: raise
            time.sleep(15)


def jobs_of(r):
    """Bir çalışmanın işleri. GitHub kimi iptal edilmiş büyük çalışmaya hep 502 veriyor: bitmişse yok sayılır, sürüyorsa None (bilinmiyor)."""
    try: return [j for j in json.loads(gh('run', 'view', str(r['databaseId']), '--json', 'jobs', tries=2))['jobs'] if j['name'] not in ('plan', 'list', 'next')]
    except subprocess.CalledProcessError: return None if r['status'] in LIVE else []


def assets(tag): return set(gh('release', 'view', tag, '--json', 'assets', '--jq', '.assets[].name').split())
def python(script, *args): return run(sys.executable, '-I', f'packs/{script}', *args)


def blocks(day, continent, folder):
    cuts = [f'{folder}/cut-{i}.json' for i in python('regions.py', 'ids', 'regions.json', continent).split()]
    return [b['name'] for b in json.loads(python('roads.py', 'plan', LIMIT, *cuts))]


def raw(day):
    """O günün ham dosyaları çıktı mı? Geofabrik bölgeleri saatler içinde sırayla yayımlar; iki kıtadan altı örnek hazırsa başlanır (eksik kalan bölge yeniden denenir)."""
    for i in ('turkey', 'hessen', 'wales', 'us-delaware', 'us-wyoming', 'new-brunswick'):
        url = python('regions.py', 'url', 'regions.json', i).strip()
        code = subprocess.run(['curl', '-sIL', '--max-time', '60', '-o', '/dev/null', '-w', '%{http_code}', '-A', 'map-pack-builder/1.0', f'{url}-{day}.osm.pbf'], capture_output=True, text=True).stdout
        if code != '200': print(f'ham dosya daha yok: {i} ({code})'); return False
    return True


def wait(day):
    """GitHub'ın zamanlayıcısı günde ancak birkaç kez çalışıyor: ham dosyalar çıkana kadar burada beklenir, süre dolarsa yerine yenisi açılır. Üç günde çıkmayan dosya beklenmez."""
    if not os.environ.get('GITHUB_ACTIONS'): return
    for _ in range(20):
        time.sleep(900)
        if raw(day): return main(day)
    if time.time() < calendar.timegm(time.strptime(day, '%y%m%d')) + 4 * 86400: gh('workflow', 'run', 'keep.yml')


def main(day):
    parts = assets(f'parts-{day}'); folder = tempfile.mkdtemp(); regions = [i for c in ('america', 'europe') for i in python('regions.py', 'ids', 'regions.json', c).split()]
    runs = json.loads(gh('run', 'list', '--limit', '200', '--json', 'databaseId,status,conclusion,displayTitle,workflowName,createdAt,updatedAt')); mine = lambda flow: [r for r in runs if r['workflowName'].startswith(flow)]
    whole, left, stuck = [], 0, False

    def idle(flow, lacking, tag=f'parts-{day}', mark=''):
        """Eksiklerden, kimsenin üstünde olmadığı parçalar. Süren bir çalışma varken yalnız hata verdiği görülenler: uzun iş adları kısaltılır, içindekilerin hepsi okunamaz."""
        if not lacking: return []
        live, failed, going = set(), set(), False
        for r in mine(flow)[:12]:
            jobs = jobs_of(r)
            if r['status'] in LIVE and not jobs: return []
            going |= any(j['status'] != 'completed' for j in jobs)
            for j in jobs:
                names = set(re.sub(r'^(?:places|cut) \((.*)\)$', r'\1', j['name']).split())
                if j['status'] != 'completed': live |= names
                elif j['conclusion'] != 'success': failed |= names
        there = assets(tag)  # biz bakarken bitmiş olabilir
        return [n for n in lacking if n not in live and (n in failed or not going) and f'{mark}{n}.json' not in there]

    def start(file, flow, lacking, **inputs):
        nonlocal stuck
        if len(mine(flow)) >= TRIES * (2 if flow == '2' else 1): stuck = True; return print(f'  {file}: çok denendi, durdu')
        gh('workflow', 'run', file, *(x for k, v in {'day': day, 'only': ' '.join(lacking), **inputs}.items() for x in ('-f', f'{k}={v}'))); print(f'  {file} yeniden açıldı')

    cuts = assets(f'cut-{day}'); uncut = [i for i in regions if f'cut-{i}.json' not in cuts]; left += len(uncut); print(f'kesit {len(regions) - len(uncut)}/{len(regions)}, eksik {" ".join(uncut)}')
    if len(uncut) == len(regions) and not raw(day): return wait(day)
    if uncut:
        again = idle('1', uncut, f'cut-{day}', 'cut-')
        if again: start('cut.yml', '1', again)
    else: subprocess.run(['bash', '-c', 'source packs/hub.sh; take "cut-$0" "$1"', day, folder], input='\n'.join(f'cut-{i}.json' for i in regions), text=True, check=True)
    for continent in () if uncut else ('europe', 'america'):
        names = blocks(day, continent, folder); whole += names; lacking = [n for n in names if f'{n}.json' not in parts]; left += len(lacking); print(f'{continent}: yol {len(names) - len(lacking)}/{len(names)}, eksik {" ".join(lacking)}')
        again = idle('2', lacking)
        if again: start('roads.yml', '2', again, continent=continent)
    lacking = [i for i in regions if f'p-{i}.json' not in parts]; left += len(lacking); print(f'yer {len(regions) - len(lacking)}/{len(regions)}, eksik {" ".join(lacking)}')
    again = idle('3', lacking, mark='p-')
    if again: start('places.yml', '3', again)
    if not left and not any(r['status'] in LIVE for r in mine('4')):
        made = max((r['updatedAt'] for r in mine('2') + mine('3') if r['status'] == 'completed'), default='')  # son birleştirmeden sonra yenilenen parça varsa yeniden birleştirilir
        done = [r for r in mine('4') if r['conclusion'] == 'success' and 'whole' in r['displayTitle'] and r['createdAt'] > made]
        if done: print('hepsi yayımlandı'); gh('workflow', 'disable', 'keep.yml')
        else: gh('workflow', 'run', 'join.yml', '-f', f'day={day}', '-f', f'blocks={" ".join(whole)}'); print('  birleştirme açıldı')
    sys.exit(stuck)


if __name__ == '__main__': main(sys.argv[1])
