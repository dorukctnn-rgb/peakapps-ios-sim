"""Build a balanced image list (path<TAB>label<TAB>id) from an extracted dataset folder.
Label = name of the image's parent folder (or the folder given by --label-depth from the root).
Usage: python3 sample.py <root> <out.tsv> <per_label> [labels comma list or 'all'] [path filter substring]"""
import os, random, sys
root, out, per = sys.argv[1], sys.argv[2], int(sys.argv[3])
want = None if len(sys.argv) < 5 or sys.argv[4] == 'all' else set(x.strip() for x in sys.argv[4].split(','))
filt = sys.argv[5] if len(sys.argv) > 5 else ''
by = {}
for d, _, files in os.walk(root):
    if filt and filt not in d:
        continue
    lab = os.path.basename(d)
    if want is not None and lab not in want:
        continue
    for f in files:
        if f.lower().endswith(('.jpg', '.jpeg', '.png', '.webp', '.bmp')):
            by.setdefault(lab, []).append(os.path.join(d, f))
rnd = random.Random(7)
rows = []
for lab in sorted(by):
    fs = sorted(by[lab]); rnd.shuffle(fs)
    for p in fs[:per]:
        rows.append(f"{p}\t{lab}\t{os.path.relpath(p, root)}")
open(out, 'w').write('\n'.join(rows) + '\n')
print('labels', len(by), 'rows', len(rows), 'counts', {k: min(len(v), per) for k, v in sorted(by.items())})
