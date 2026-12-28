import itertools
import re

import numpy as np

from .detect import norm


def context(book, stem):
    for path in sorted((book / 'tex').glob('*.tex')):
        lines = path.read_text(encoding='utf-8').splitlines()
        for i, line in enumerate(lines):
            if '{tikz/' + stem + '}' in line:
                return [{'source': f'{path.name}:{j+1}', 'text': lines[j]} for j in
                        range(max(0, i-12), min(len(lines), i+5)) if lines[j].strip()]
    return []


def hypotheses(rows):
    found = {}
    for row in rows:
        text = re.sub(r'[$\s]', '', row['text'].split('%')[0])
        text = re.split(r'求证|证明|试证|可得|所以|因此|那末|则', text)[0]
        for a, d, tri in re.findall(r'([A-Z])([A-Z])是(?:\\triangle|三角形)([A-Z]{3})的中线', text):
            if a in tri and d not in tri and len(set(tri)) == 3:
                b, c = tri.replace(a, '')
                found[d,b,c] = row
        for d, b, c in re.findall(r'([A-Z])是(?:线段)?([A-Z])([A-Z])的中点', text):
            found[d,b,c] = row
        for a, d, e, left, right in re.findall(r'延长([A-Z])([A-Z])(?:到|至)([A-Z])，?使([A-Z]{2})=([A-Z]{2})', text):
            if {frozenset(left), frozenset(right)} == {frozenset(a+d), frozenset(d+e)}:
                found.setdefault((d,a,e), row)
    return [dict(mid=m, ends=[a,b], evidence=row, status='candidate')
            for (m,a,b), row in found.items() if len({m,a,b}) == 3]


def incidence(g):
    groups = []
    p = np.asarray(g['points'])
    for line in g['lines']:
        a, b = line['ends']
        u = p[b]-p[a]
        if norm(u) < 1:
            continue
        t = (p-p[a]) @ u / (u @ u)
        d = np.linalg.norm(p-p[a]-t[:,None]*u, axis=1)
        group = {int(i) for i in np.flatnonzero((t >= -.02) & (t <= 1.02) & (d < g['stroke']))}
        for other in groups[:]:
            shared = group & other
            if len(shared) >= 2 or (shared and all(d[i] < g['stroke'] for i in other)):
                group.update(other)
                groups.remove(other)
        groups.append(group)
    return groups


def assign(g, relations, model=None):
    names = g['names'][:]
    groups = incidence(g)
    p = np.array(g['points'])
    anchors = {i: name for i, name in enumerate(names) if len(name) == 1}
    if model:
        for name, xy in model.get('positions', {}).items():
            if len(p) and re.fullmatch('[A-Z]', name):
                dist = np.linalg.norm(p-xy, axis=1)
                if dist.min() < norm(g['size'])*.075:
                    anchors.setdefault(int(dist.argmin()), name)
    lines = model.get('lines', []) if model else []
    letters = sorted(set(''.join(lines)))
    if len(letters) == len(p) and 2 <= len(p) <= 8:
        candidates = []
        for order in itertools.permutations(letters):
            if all(any(set(line) <= {order[i] for i in group} for group in groups) for line in lines):
                candidates.append((sum(order[i] == v for i,v in anchors.items()), order))
        candidates.sort(reverse=True)
        if candidates and (len(candidates)==1 or candidates[0][0] > candidates[1][0]):
            names = list(candidates[0][1])
            anchors = dict(enumerate(names))
    for i, name in anchors.items():
        if name not in names:
            names[i] = name
    for rel in relations:
        m = rel['mid']
        if m not in names:
            continue
        mi = names.index(m)
        for a,b in (rel['ends'], rel['ends'][::-1]):
            if a not in names or b in names:
                continue
            ai = names.index(a)
            target = 2*p[mi]-p[ai]
            fits = [j for j in range(len(p)) if j not in (ai,mi) and norm(p[j]-target)<.035*norm(g['size'])
                    and any({ai,mi,j} <= group for group in groups)]
            if len(fits) == 1 and not (model and lines and names[fits[0]] in letters):
                names[fits[0]] = b
    g['names'] = names
    for rel in relations:
        symbols = [rel['mid'], *rel['ends']]
        if all(s in names for s in symbols):
            m,a,b = [names.index(s) for s in symbols]
            residual = norm(p[m]-(p[a]+p[b])/2)
            rel['scan_error_px'] = residual
            if residual < .025*norm(g['size']) and any({a,b,m} <= group for group in groups):
                rel['status'] = 'supported'
    return relations


def fit(g, relations):
    p = np.array(g['points'])
    names = g['names']
    rows, formulas = [], {}
    for rel in relations:
        if rel['status'] not in ('supported', 'confirmed'):
            continue
        m = rel['mid']
        a,b = rel['ends']
        row = np.zeros(len(p))
        row[[names.index(k) for k in (m,a,b)]] = 2,-1,-1
        rows.append(row)
        used = set(formulas) | {v for pair in formulas.values() for v in pair[:2]}
        for target,left,right,factor in [(m,a,b,.5),(b,a,m,2),(a,b,m,2)]:
            if target not in used:
                formulas[target] = left,right,factor
                break
    if rows:
        matrix = np.array(rows)
        p = p - np.linalg.lstsq(matrix, matrix @ p, rcond=None)[0]
    return p, formulas


def skeleton(g, relations):
    p, formulas = fit(g, relations)
    w,h = g['size']
    scale = 55/max(w,h)
    names = g['names']
    def coord(xy):
        return f'({xy[0]*scale:.4f},{(h-xy[1])*scale:.4f})'
    out = [r'\begin{tikzpicture}[x=1mm,y=1mm,line cap=round,line join=round,line width=0.8pt]',
           rf'\path[use as bounding box] (0,0) rectangle {coord((w,0))};']
    for name, xy in zip(names,p):
        if name not in formulas:
            out.append(rf'\coordinate ({name}) at {coord(xy)};')
    for name,(a,b,k) in formulas.items():
        out.append(rf'\coordinate ({name}) at ($({a})!{k}!({b})$);')
    for ring in g['circles']:
        out.append(rf"\draw {coord(ring['center'])} circle ({ring['radius']*scale:.4f}mm);")
    for edge in g['lines']:
        a,b = [names[i] for i in edge['ends']]
        dash = '[dashed]' if edge['dashed'] else ''
        out.append(rf'\draw{dash} ({a}) -- ({b});')
    for i, name in enumerate(names):
        if len(name) == 1:
            word = next((l for l in g['labels'] if l['point'] == i), None)
            shift = word['center']-g['points'][i] if word else np.array([0,-3/scale])
            out.append(rf'\node[font=\small] at {coord(p[i]+shift)} {{${name}$}};')
    return '\n'.join(out+[r'\end{tikzpicture}', ''])
