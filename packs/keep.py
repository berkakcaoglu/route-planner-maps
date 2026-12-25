"""Haritalar bitene kadar eksik kalan parçaları yeniden başlatır, hepsi hazır olunca birleştirme işini açar. GitHub'da zamanlayıcıyla çalışır (keep.yml).

    python3 -I packs/keep.py <gün>

Bir parçayı yeniden yaptırmak için `parts-<gün>` sürümünden dizin dosyasını silmek yeter: w8n38.json ya da p-turkey.json.
"""
import json, os, subprocess, sys, tempfile

LIMIT = '1.2e8'  # roads.yml'deki ile aynı: bloklar aynı bölünsün
TRIES = 14  # bir adım bu kadar kez açıldıysa sorun kendiliğinden geçmeyecek demektir
LIVE = {'queued', 'in_progress', 'waiting', 'requested', 'pending'}


def run(*args): return subprocess.run(args, check=True, capture_output=True, text=True).stdout
def gh(*args): return run('gh', *args)
def assets(tag): return set(gh('release', 'view', tag, '--json', 'assets', '--jq', '.assets[].name').split())
def python(script, *args): return run(sys.executable, '-I', f'packs/{script}', *args)


def blocks(day, continent, folder):
    cuts = [f'{folder}/cut-{i}.json' for i in python('regions.py', 'ids', 'regions.json', continent).split()]
    return [b['name'] for b in json.loads(python('roads.py', 'plan', LIMIT, *cuts))]


def main(day):
    parts = assets(f'parts-{day}'); folder = tempfile.mkdtemp(); gh('release', 'download', f'cut-{day}', '--pattern', 'cut-*.json', '--dir', folder)
    runs = json.loads(gh('run', 'list', '--limit', '200', '--json', 'databaseId,status,conclusion,displayTitle,workflowName,createdAt')); mine = lambda flow: [r for r in runs if r['workflowName'].startswith(flow)]
    busy = lambda flow, word='': any(r['status'] in LIVE and (word in r['displayTitle'] or r['displayTitle'] == r['workflowName']) for r in mine(flow))
    whole, left, stuck = [], 0, False

    def start(file, flow, lacking, **inputs):
        nonlocal stuck
        if len(mine(flow)) >= TRIES * (2 if flow == '2' else 1): stuck = True; return print(f'  {file}: çok denendi, durdu')
        gh('workflow', 'run', file, *(x for k, v in {'day': day, 'only': ' '.join(lacking), **inputs}.items() for x in ('-f', f'{k}={v}'))); print(f'  {file} yeniden açıldı')

    for continent in ('europe', 'america'):
        names = blocks(day, continent, folder); whole += names; lacking = [n for n in names if f'{n}.json' not in parts]; left += len(lacking); print(f'{continent}: yol {len(names) - len(lacking)}/{len(names)}, eksik {" ".join(lacking)}')
        if lacking and not busy('2', continent): start('roads.yml', '2', lacking, continent=continent)
    regions = [i for c in ('america', 'europe') for i in python('regions.py', 'ids', 'regions.json', c).split()]; lacking = [i for i in regions if f'p-{i}.json' not in parts]; left += len(lacking); print(f'yer {len(regions) - len(lacking)}/{len(regions)}, eksik {" ".join(lacking)}')
    if lacking and not busy('3'): start('places.yml', '3', lacking)
    if not left and not busy('4'):
        done = [r for r in mine('4') if r['conclusion'] == 'success' and 'whole' in r['displayTitle']]
        if done: print('hepsi yayımlandı'); gh('workflow', 'disable', 'keep.yml')
        else: gh('workflow', 'run', 'join.yml', '-f', f'day={day}', '-f', f'blocks={" ".join(whole)}'); print('  birleştirme açıldı')
    sys.exit(stuck)


if __name__ == '__main__': main(sys.argv[1])
