#!/usr/bin/env python3
"""Convert loose multi-line math blocks to the series' standard macro forms.

Guards (blocks are kept verbatim when any applies):
  - cases inside inline math  ($...$ on the same line)
  - cases/aligned/gathered/array blocks that nest another math environment
    (gathered/aligned/matrix/cases inside their body)
  - gathers whose rows contain side-by-side solution groups
    (\\left\\{ / array / cases / aligned inside a gathered block)
  - blocks inside an open array/cases/aligned/gathered/tabular environment
    (balance-counted over a trailing window of the source)

Conversions:
  gather*/gathered  -> \\[ \\begin{aligned} LHS &= RHS ... \\end{aligned} \\]
                       (equations aligned on the first '=', \\tag -> \\qquad (n))
  cases             -> \\zxswcases{LHS & =RHS & (tag)}
  \\left\\{array     -> \\zxswcases{...}  (trailing \\tag moved into the tag column)
  \\left\\{aligned   -> \\zxswcases{...}

Usage:
    python3 scripts/tools/convert_math_macros.py BOOK_DIR/tex/*_chapter.tex
"""
import re
import sys

SPEC = r'\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}'
TAG = re.compile(r'\\tag\{([^}]*)\}')
TAGCELL = re.compile(r'^\((?:\d+|[IVXivx]+|[\u2460-\u2473])\)$')
CASES_PAT = re.compile(r'\\begin\{cases\}(.*?)\\end\{cases\}', re.S)
GATHER_PAT = re.compile(
    r'(?:\\\[)?\s*\\begin\{gather(?:ed|\*)?\}(.*?)\\end\{gather(?:ed|\*)?\}\s*(?:\\\])?', re.S)
ARRAY_PAT = re.compile(
    r'\\left\\\{\s*\\begin\{array\}\s*' + SPEC +
    r'(.*?)\\end\{array\}\s*\\right\.\s*(\\tag\{[^}]*\})?', re.S)
ALIGNED_BRACE = re.compile(
    r'\\left\\\{\s*\\begin\{aligned\}(.*?)\\end\{aligned\}\s*\\right\.', re.S)
NESTED = re.compile(r'\\begin\{(gathered|aligned|matrix|cases)\}')


def split_eq(math):
    """Split at the first top-level (brace-depth-0) '='."""
    d = 0
    for i, ch in enumerate(math):
        if ch == '{':
            d += 1
        elif ch == '}':
            d -= 1
        elif ch == '=' and d == 0:
            return math[:i], math[i:]
    return None


def strip_tags(row):
    tags = TAG.findall(row)
    return TAG.sub('', row).rstrip(), tags


def cell(content):
    c = content.strip()
    if not c:
        return None
    # (1) (II) ① … are plain-text tag cells; anything else is math
    return c if TAGCELL.match(c) else '$%s$' % c


def row_cells_tabular(row):
    """Split a cases/array row into zxswcases cells: LHS, =RHS, optional tag."""
    row, tags = strip_tags(row)
    parts = row.split('&')
    cells = []
    math = parts[0].strip()
    sp = split_eq(math)
    if sp is None:
        c = cell(math)
        if c:
            cells.append(c)
    else:
        cells += [c for c in (cell(sp[0]), cell(sp[1])) if c]
    if len(parts) > 1:
        c = cell(parts[1])
        if c:
            cells.append(c)
    for extra in parts[2:]:
        c = cell(extra)
        if c:
            cells.append(c)
    if len(cells) > 3:
        cells[2] = cells[2] + ' ' + ' '.join(cells[3:])
        cells = cells[:3]
    return ' & '.join(cells)


def fix_array(m):
    body = m.group(1)
    trailing_tag = m.group(2) or ''
    rows = re.split(r'(\\\\(?:\[\d+(?:\.\d+)?(?:bp|pt)\])?)', body)
    new = ''
    for cr, sep in zip(rows[0::2], rows[1::2] + ['']):
        if cr.strip() == '':
            continue
        new += row_cells_tabular(cr) + sep
    if trailing_tag:
        t = TAG.search(trailing_tag).group(1)
        new = new.rstrip()
        if new.endswith('\\\\'):
            new = new[:-2] + ' & (%s)\\\\' % t
        else:
            new += ' & (%s)' % t
    return '\\zxswcases{' + new + '}'


def fix_aligned_brace(m):
    body = m.group(1)
    rows = re.split(r'(\\\\(?:\[\d+(?:\.\d+)?(?:bp|pt)\])?)', body)
    new = ''
    for cr, sep in zip(rows[0::2], rows[1::2] + ['']):
        if cr.strip() == '':
            continue
        cr, tags = strip_tags(cr)
        cells = [c for c in (cell(x) for x in cr.split('&')) if c]
        for t in tags:
            cells.append('(%s)' % t)
        new += ' & '.join(cells) + sep
    return '\\zxswcases{' + new + '}'


def fix_cases(m):
    body = m.group(1)
    rows = [r for r in re.split(r'\\\\', body) if r.strip()]
    return '\\zxswcases{' + '\\\\'.join(row_cells_tabular(r) for r in rows) + '}'


def gather_to_aligned(m):
    body = m.group(1)
    rows = re.split(r'(\\\\(?:\[\d+(?:\.\d+)?(?:bp|pt)\])?)', body)
    new = ''
    for cr, sep in zip(rows[0::2], rows[1::2] + ['']):
        if cr.strip() == '':
            continue
        cr, tags = strip_tags(cr)
        sp = split_eq(cr.strip())
        if sp is None:
            new += cr.strip()
        else:
            new += sp[0].strip() + ' & ' + sp[1].strip()
        for t in tags:
            new += '\\qquad (%s)' % t
        new += sep
    return '\\[\n\\begin{aligned}\n' + new + '\n\\end{aligned}\n\\]'


def line_parity(s, pos):
    """True when an odd number of $ before pos opens inline math on this line."""
    ls = s.rfind('\n', 0, pos) + 1
    return s[ls:pos].count('$') % 2 == 1


def inside_open_env(s, pos, window=3000):
    seg = s[max(0, pos - window):pos]
    for env in ['array', 'cases', 'aligned', 'gathered', 'tabular']:
        if seg.count('\\begin{%s}' % env) - seg.count('\\end{%s}' % env) > 0:
            return True
    return False


def guarded_subn(s, pat, fixer, guard_inline, guard_nested, guard_env, guard_struct):
    out, last, n, manual, kept = [], 0, 0, [], 0
    for m in pat.finditer(s):
        out.append(s[last:m.start()])
        last = m.end()
        if guard_inline and line_parity(s, m.start()):
            kept += 1
            out.append(m.group(0))
            continue
        if guard_nested and NESTED.search(m.group(1)):
            manual.append(s[:m.start()].count('\n') + 1)
            out.append(m.group(0))
            continue
        if guard_struct and NESTED_STRUCT is not None and \
                NESTED_STRUCT.search(m.group(1)):
            kept += 1
            out.append(m.group(0))
            continue
        if guard_env and inside_open_env(s, m.start()):
            kept += 1
            out.append(m.group(0))
            continue
        out.append(fixer(m))
        n += 1
    out.append(s[last:])
    return ''.join(out), n, manual, kept


NESTED_STRUCT = re.compile(
    r'\\left\\\{|\\begin\{array\}|\\begin\{cases\}|\\begin\{aligned\}|\\begin\{gathered\}')


def main(argv):
    grand_manual = []
    for fname in argv:
        s = open(fname).read()
        s, n_c, m1, k1 = guarded_subn(s, CASES_PAT, fix_cases, True, True, False, False)
        s, n_ab, m2, k2 = guarded_subn(s, ALIGNED_BRACE, fix_aligned_brace,
                                       False, True, True, True)
        s, n_a, m3, k3 = guarded_subn(s, ARRAY_PAT, fix_array, False, True, True, True)
        s, n_g, m4, k4 = guarded_subn(s, GATHER_PAT, gather_to_aligned,
                                      False, False, True, True)
        manual = m1 and [] or []
        manual += [('cases', ln) for ln in m1]
        manual += [('aligned-brace', ln) for ln in m2]
        manual += [('array', ln) for ln in m3]
        grand_manual += [(fname, kind, ln) for kind, ln in manual]
        print('%s | cases:%d aligned-brace:%d array:%d gather:%d | '
              'kept inline/nested/env:%d | manual:%s'
              % (fname, n_c, n_ab, n_a, n_g, k1 + k2 + k3 + k4,
                 manual if manual else '[]'))
        open(fname, 'w').write(s)
    if grand_manual:
        print('MANUAL FOLLOW-UP NEEDED (nested blocks kept verbatim):')
        for f, kind, ln in grand_manual:
            print('  %s line %d (%s)' % (f, ln, kind))
    # residual literal-bracket rows: flag lines starting with '[' after a row break
    for fname in argv:
        s = open(fname).read()
        for m in re.finditer(r'\\\\\n(?=\[)', s):
            print('WARNING %s line %d: row starts with "[" '
                  '(consider a {} guard)' % (fname, s[:m.start()].count('\n') + 2))


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    main(sys.argv[1:])
