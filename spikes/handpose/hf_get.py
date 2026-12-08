"""Download every image of selected label folders from a public (not gated) Hugging Face dataset repo.
Usage: python3 hf_get.py <dataset id> <base path in repo> <dest> <labels comma list or all>"""
import json, os, sys, urllib.request, urllib.parse
ds, base, dest, labels = sys.argv[1:5]
api = f"https://huggingface.co/api/datasets/{ds}/tree/main/"
def ls(p):
    with urllib.request.urlopen(api + urllib.parse.quote(p)) as r:
        return json.load(r)
want = None if labels == 'all' else set(labels.split(','))
n = 0
for d in ls(base):
    if d['type'] != 'directory':
        continue
    lab = d['path'].split('/')[-1]
    if want is not None and lab not in want:
        continue
    os.makedirs(os.path.join(dest, lab), exist_ok=True)
    for f in ls(d['path']):
        if f['type'] == 'file' and f['path'].lower().endswith(('.jpg', '.jpeg', '.png')):
            url = f"https://huggingface.co/datasets/{ds}/resolve/main/" + urllib.parse.quote(f['path'])
            urllib.request.urlretrieve(url, os.path.join(dest, lab, f['path'].split('/')[-1]))
            n += 1
print('downloaded', n)
