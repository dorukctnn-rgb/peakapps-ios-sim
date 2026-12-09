#!/usr/bin/env python3
"""16 KB page-size check for an APK or AAB (Google Play blocks new apps whose 64-bit native libraries are not 16 KB ready).

For every lib/<abi>/*.so (APK) or base/lib/<abi>/*.so (AAB):
  - each ELF PT_LOAD segment must have p_align >= 16384 (64-bit ABIs only; 32-bit ABIs are exempt),
  - an uncompressed (stored) library must start at a 16 KB boundary inside the zip (APK only; Play re-packs AABs).
Prints one line per library and a final RESULT line. Always exits 0: the report is read by a person/agent.

  python3 check16k.py app.apk
"""
import struct
import sys
import zipfile

PAGE = 16384
PT_LOAD = 1
SIXTY_FOUR = ('arm64-v8a', 'x86_64')


def load_aligns(data):
    if data[:4] != b'\x7fELF':
        return None
    is64 = data[4] == 2
    end = '<' if data[5] == 1 else '>'
    if is64:
        phoff = struct.unpack_from(end + 'Q', data, 0x20)[0]
        phentsize, phnum = struct.unpack_from(end + 'HH', data, 0x36)
    else:
        phoff = struct.unpack_from(end + 'I', data, 0x1C)[0]
        phentsize, phnum = struct.unpack_from(end + 'HH', data, 0x2A)
    aligns = []
    for i in range(phnum):
        off = phoff + i * phentsize
        p_type = struct.unpack_from(end + 'I', data, off)[0]
        if p_type != PT_LOAD:
            continue
        aligns.append(struct.unpack_from(end + 'Q', data, off + 48)[0] if is64 else struct.unpack_from(end + 'I', data, off + 28)[0])
    return aligns


def data_offset(fh, info):
    fh.seek(info.header_offset)
    header = fh.read(30)
    name_len, extra_len = struct.unpack_from('<HH', header, 26)
    return info.header_offset + 30 + name_len + extra_len


def main(path):
    is_aab = path.lower().endswith('.aab')
    bad = 0
    count = 0
    with zipfile.ZipFile(path) as z, open(path, 'rb') as fh:
        for info in z.infolist():
            parts = info.filename.split('/')
            if not info.filename.endswith('.so'):
                continue
            if is_aab and not (len(parts) == 4 and parts[1] == 'lib'):
                continue
            if not is_aab and not (len(parts) == 3 and parts[0] == 'lib'):
                continue
            abi = parts[-2]
            if abi not in SIXTY_FOUR:
                continue
            count += 1
            aligns = load_aligns(z.read(info)) or []
            elf_ok = bool(aligns) and min(aligns) >= PAGE
            stored = info.compress_type == zipfile.ZIP_STORED
            zip_ok = True
            if stored and not is_aab:
                zip_ok = data_offset(fh, info) % PAGE == 0
            ok = elf_ok and zip_ok
            bad += 0 if ok else 1
            print('%s %s/%s elf_align=%s %s%s' % (
                'OK  ' if ok else 'FAIL',
                abi,
                parts[-1],
                min(aligns) if aligns else 'n/a',
                'stored' if stored else 'compressed',
                '' if zip_ok else ' zip_offset_not_16k',
            ))
    verdict = 'PASS' if bad == 0 else 'FAIL'
    if count == 0:
        verdict = 'PASS (no 64-bit native libraries)'
    print('RESULT: %s (%d libraries checked, %d not 16 KB ready)' % (verdict, count, bad))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(0)
    main(sys.argv[1])
