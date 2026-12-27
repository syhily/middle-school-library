#!/usr/bin/env python3
"""Render bottom strips of a PDF's pages into montage batches, for footnote audits.

Old series books set page-bottom footnotes above the folio. Auditing them
visually is the reliable way to check that every footnote was recovered in the
re-typeset; the strip height is chosen to include the footnote band.

Usage:
    python3 scripts/tools/fn_strips.py BOOK.pdf FIRST_PAGE LAST_PAGE [OUT_DIR]

Writes OUT_DIR/s<p>.jpg strips and OUT_DIR/batch<i>.jpg montages (10 strips
each). Read the montages and note pages whose strip contains a footnote line.
"""
import subprocess
import sys
from pathlib import Path


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit('command failed: %s\n%s' % (' '.join(cmd), r.stderr))


def main():
    pdf, first, last = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    out = Path(sys.argv[4]) if len(sys.argv) > 4 else Path('fn_strips_out')
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / '_page.jpg'
    strips = []
    for p in range(first, last + 1):
        sh(['gs', '-q', '-dNOPAUSE', '-dBATCH', '-sDEVICE=jpeg', '-r150',
            '-dFirstPage=%d' % p, '-dLastPage=%d' % p,
            '-sOutputFile=%s' % tmp, pdf])
        sh(['sips', '-g', 'pixelHeight', str(tmp)])
        h = int(subprocess.run(['sips', '-g', 'pixelHeight', str(tmp)],
                               capture_output=True, text=True)
                .stdout.strip().split()[-1])
        # footnote band: ~17% of page height, stopping above the folio
        band, y = 230, h - 280
        strip = out / ('s%03d.jpg' % p)
        sh(['sips', '-c', str(band), '900', '--cropOffset', str(y), '60',
            str(tmp), '--out', str(strip)])
        strips.append(strip)
    per = 10
    for i in range(0, len(strips), per):
        batch = strips[i:i + per]
        name = out / ('batch%02d.jpg' % (i // per))
        sh(['montage'] + [str(b) for b in batch] +
           ['-tile', '2x%d' % ((len(batch) + 1) // 2), '-geometry', '+4+4',
            '-background', 'gray', str(name)])
        print('wrote', name, '(%d strips, pages %d-%d)'
              % (len(batch), batch[0].stem and int(batch[0].stem[1:]),
                 int(batch[-1].stem[1:])))


if __name__ == '__main__':
    main()
