"""Download every image of selected label folders from a public (not gated) Hugging Face dataset repo.
Usage: python3 hf_get.py <dataset id> <base path in repo> <dest> <labels comma list or all>"""
import json, os, sys, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor
ds, base, dest, labels = sys.argv[1:5]
api = f"https://huggingface.co/api/datasets/{ds}/tree/main/"
def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return r.read()
        except Exception as e:
            if i == tries - 1:
                raise
            time.sleep(2 + 3 * i)
def ls(p):
    return json.loads(get(api + urllib.parse.quote(p)))
want = None if labels == 'all' else set(labels.split(','))
jobs = []
for d in ls(base):
    if d['type'] != 'directory':
        continue
    lab = d['path'].split('/')[-1]
    if want is not None and lab not in want:
        continue
    os.makedirs(os.path.join(dest, lab), exist_ok=True)
    for f in ls(d['path']):
        if f['type'] == 'file' and f['path'].lower().endswith(('.jpg', '.jpeg', '.png')):
            jobs.append((f"https://huggingface.co/datasets/{ds}/resolve/main/" + urllib.parse.quote(f['path']), os.path.join(dest, lab, f['path'].split('/')[-1])))
def fetch(j):
    try:
        open(j[1], 'wb').write(get(j[0])); return 1
    except Exception:
        return 0
with ThreadPoolExecutor(8) as ex:
    n = sum(ex.map(fetch, jobs))
print('downloaded', n, 'of', len(jobs))
