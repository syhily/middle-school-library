import json
import os
import shutil
from pathlib import Path

import cv2
import numpy as np

from .pdf_geometry import transform

ROOT = Path(__file__).resolve().parents[3]


def plain(value):
    if isinstance(value, dict):
        return {key: plain(item) for key,item in value.items() if not key.endswith('_dt')}
    if isinstance(value, (list,tuple)):
        return [plain(item) for item in value]
    if isinstance(value, np.ndarray):
        return plain(value.tolist())
    if isinstance(value, (np.floating,np.integer)):
        return value.item()
    return value


def save_json(path,value):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(plain(value),ensure_ascii=False,indent=2),encoding='utf-8')


def load_json(path):
    value = json.loads(Path(path).read_text(encoding='utf-8'))
    def arrays(v):
        if isinstance(v,dict):
            return {k:np.array(x,dtype=float) if k in ('center','matrix','inverse','correction','expected','points','crossings') and not (isinstance(x,list) and x and isinstance(x[0],str)) else arrays(x) for k,x in v.items()}
        if isinstance(v,list):
            return [arrays(x) for x in v]
        return v
    return arrays(value)


def render_existing(book,bid,stem):
    source = (book/'tikz'/f'{stem}.tex').read_text(encoding='utf-8')
    work = ROOT/'build'/'geo_ocr'/bid/stem/'compiled-current'
    return render_candidate(source,work)


def render_candidate(source,work):
    from scripts.build.figcache import _render_variant
    work = Path(work)
    (work/'tikz').mkdir(parents=True,exist_ok=True)
    (work/'tikz'/'figure.tex').write_text(source,encoding='utf-8')
    shutil.copy2(ROOT/'template'/'zxsw.sty',work/'zxsw.sty')
    if not (work/'fonts').exists():
        os.symlink(ROOT/'fonts',work/'fonts',target_is_directory=True)
    _,_,sizes,errors,_ = _render_variant(work,'g','b',['tikz/figure'],'geo-ocr',300)
    if not sizes:
        raise RuntimeError('; '.join(errors))
    if 'tikz/figure' not in sizes:
        raise RuntimeError('candidate produced no PDF page')
    return work/'figcache'/'figs-g.geo-ocr.b.pdf'


def panel_overlay(g,pdf,comparison,outdir,tag='current'):
    outdir = Path(outdir)
    outdir.mkdir(parents=True,exist_ok=True)
    h,w = g['size'][::-1]
    matrix = np.array(comparison['matrix'])
    original = cv2.cvtColor(cv2.imread(str(outdir/'original.png'),cv2.IMREAD_GRAYSCALE),cv2.COLOR_GRAY2BGR)
    detected = original.copy()
    for edge in g['lines']:
        a,b = [tuple(np.rint(g['points'][i]).astype(int)) for i in edge['ends']]
        color = (40,155,40) if not edge['dashed'] else (0,145,200)
        cv2.line(detected,a,b,color,1,cv2.LINE_AA)
    for ring in g['circles']:
        cv2.circle(detected,tuple(np.rint(ring['center']).astype(int)),round(ring['radius']),(0,100,230),1,cv2.LINE_AA)
    for i,p in enumerate(g['points']):
        cv2.circle(detected,tuple(np.rint(p).astype(int)),max(2,round(g['stroke']*.3)),(220,40,30),-1)
        cv2.putText(detected,g['names'][i],tuple(np.rint(p+[4,-5]).astype(int)),cv2.FONT_HERSHEY_SIMPLEX,max(.35,min(w,h)/1000), (140,30,160),1,cv2.LINE_AA)
    overlay = original.copy()
    rendered = np.full((h,w,3),255,np.uint8)
    for path in pdf['paths']:
        mapped = np.rint(transform(path,matrix)).astype(np.int32)
        cv2.polylines(overlay,[mapped],False,(220,70,20),1,cv2.LINE_AA)
        cv2.polylines(rendered,[mapped],False,(0,0,0),1,cv2.LINE_AA)
    for item in comparison['labels']:
        if not item['passed']:
            word = next((w for w in g['labels'] if w['point'] is not None and g['names'][w['point']] == item['name']),None)
            if word:
                cv2.arrowedLine(overlay,tuple(np.rint(word['center']-item['correction']).astype(int)),
                                tuple(np.rint(word['center']).astype(int)),(30,30,230),1,cv2.LINE_AA,tipLength=.15)
    for item in comparison['relations']:
        if not item['passed']:
            mid = g['names'].index(item['mid'])
            center = g['points'][mid]
            cv2.circle(overlay,tuple(np.rint(center).astype(int)),round(g['stroke']*1.5),(30,30,230),2)
    prefix = '' if tag=='current' else tag+'-'
    cv2.imwrite(str(outdir/f'{prefix}detected.png'),detected)
    cv2.imwrite(str(outdir/f'{prefix}overlay.png'),overlay)
    cv2.imwrite(str(outdir/f'{prefix}rendered.png'),rendered)


def repair_prompt(bid,stem,g,relations,comparison):
    lines = [f'# TikZ geometry repair: {bid}/{stem}','',
             f'- Original: `books/{bid}/figures/{stem}.png`',
             f'- Current: `books/{bid}/tikz/{stem}.tex`',
             '- Work files are in `build/geo_ocr/'+bid+'/'+stem+'/`.',
             '- All detected labels and constraints are candidates; check the original image and context before editing.',
             '- Preserve the mathematical construction with named coordinates and TikZ calc/intersections.',
             '- Recompile and rerun `verify`; do not accept a lower raster score at the expense of a stated geometric relation.','',
             '## Detected vertices (pixel coordinates, origin at top left)','']
    for name,point in zip(g['names'],g['points']):
        lines.append(f'- `{name}`: ({point[0]:.2f}, {point[1]:.2f})')
    lines += ['','## Detected segments','']
    for edge in g['lines']:
        lines.append(f"- `{g['names'][edge['ends'][0]]}--{g['names'][edge['ends'][1]]}`: {'dashed' if edge['dashed'] else 'solid'}")
    if relations:
        lines += ['','## Text constraints','']
        for rel in relations:
            lines.append(f"- `{rel['mid']}` is the midpoint of `{rel['ends'][0]}--{rel['ends'][1]}`; {rel['status']}; evidence `{rel['evidence']['source']}`")
    lines += ['','## Verification','',f"- bidirectional score: `{comparison['score']:.3f}`",
              f"- missing segments: `{len(comparison['missing'])}`; unexpected: `{len(comparison['extra'])}`"]
    for error in comparison['errors']:
        lines.append(f'- {error}')
    for item in comparison['labels']:
        if not item['passed']:
            lines.append(f"- label `{item['name']}` correction in original pixels: dx={item['correction'][0]:.2f}, dy={item['correction'][1]:.2f}")
    lines += ['','## Request','',
              'Read the original, current TikZ, detected.png, overlay.png, and the context below.',
              'Repair only genuine geometric errors. Keep correct parts unchanged and return the edited TikZ plus the rerun verification.','',
              '## Context','']
    for row in g.get('context',[]):
        lines.append(f"- `{row['source']}`: {row['text']}")
    return '\n'.join(lines)+'\n'
