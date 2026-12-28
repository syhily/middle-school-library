#!/usr/bin/env python3
"""Per-volume audit preparation:
rebuild, survey loose math blocks, apply macro conversion, rebuild if changed.

Usage:
    python3 scripts/tools/audit_prep.py 07        # book number, 1..48 (zero-padded ok)
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONVERT = ROOT / 'scripts' / 'tools' / 'convert_math_macros.py'


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    tail = (r.stdout + r.stderr).strip().splitlines()
    return r.returncode, (tail[-1] if tail else '')


def main():
    bid = sys.argv[1].zfill(2)
    tex = ROOT / 'books' / bid / 'tex'
    parts = sorted(sorted((p for p in tex.glob('*.tex') if re.match(r'^\d{2,3}_', p.stem)), key=lambda p: int(p.stem.split('_', 1)[0])))

    code, msg = sh(['make', bid])
    print('build#1:', msg)
    if code != 0:
        sys.exit('build failed before conversion — inspect build report')

    survey = {}
    for f in parts:
        s = f.read_text()
        survey[f.name] = {
            'gather': len(re.findall(r'\\begin\{gather(?:ed|\*)?\}', s)),
            'cases': len(re.findall(r'\\begin\{cases\}', s)),
            'left{': len(re.findall(r'\\left\\\{', s)),
            'array': len(re.findall(r'\\begin\{array\}', s)),
            'footnotes': len(re.findall(r'\\footnote\{', s)),
        }
    total = {k: sum(v[k] for v in survey.values())
             for k in ['gather', 'cases', 'left{', 'array']}
    print('math survey:', total, '| footnotes in tex:',
          sum(v['footnotes'] for v in survey.values()))

    if any(total.values()):
        r = subprocess.run([sys.executable, str(CONVERT)] +
                           [str(f) for f in parts], capture_output=True, text=True)
        print(r.stdout.strip())
        if r.returncode != 0:
            sys.exit('conversion crashed:\n' + r.stderr[-1500:])
        code, msg = sh(['make', bid])
        print('build#2:', msg)
        if code != 0:
            sys.exit('build failed after conversion — inspect build report')

    book = ROOT / 'books' / bid / 'book.json'
    import json
    meta = json.loads(book.read_text())
    print('BOOK %s | %s | figures %s | recorded pages %s'
          % (bid, meta.get('title'), meta.get('figure_count'),
             meta.get('typeset_pages')))
    print('NEXT: sync typeset_pages with the new build, run fn_strips.py audit,')
    print('then page sweep.')


if __name__ == '__main__':
    main()
