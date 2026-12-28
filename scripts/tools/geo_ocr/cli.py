#!/usr/bin/env python3
import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

import cv2

from scripts.tools.geo_ocr.construct import assign, context, hypotheses, skeleton
from scripts.tools.geo_ocr.detect import detect
from scripts.tools.geo_ocr.pdf_geometry import compare, read_pdf
from scripts.tools.geo_ocr.runtime import panel_overlay, render_candidate, render_existing, repair_prompt, save_json


def prepare(args,use_model=False):
    bid,stem = args.bid.zfill(2),args.stem
    book = ROOT/'books'/bid
    image = book/'figures'/f'{stem}.png'
    if not image.exists():
        raise FileNotFoundError(image)
    work = ROOT/'build'/'geo_ocr'/bid/stem
    work.mkdir(parents=True,exist_ok=True)
    shutil.copy2(image,work/'original.png')
    g = detect(cv2.imread(str(image),cv2.IMREAD_GRAYSCALE))
    g['context'] = context(book,stem)
    relations = hypotheses(g['context'])
    model = None
    if use_model:
        from scripts.tools.geo_ocr.models import run_models
        model = run_models(image,g['size'],work,getattr(args,'llama',None))
        save_json(work/'models.json',model)
    relations = assign(g,relations,model)
    g['figure_id'] = stem
    g['book_id'] = bid
    save_json(work/'geometry.json',dict(geometry=g,constraints=relations,model=model))
    return bid,stem,book,work,g,relations,model


def verify_one(bid,stem,book,work,g,relations,tikz=None,tag='current'):
    source = (book/'tikz'/f'{stem}.tex').read_text(encoding='utf-8') if tikz is None else tikz
    target = work if tikz is None else work/tag
    pdf_path = render_existing(book,bid,stem) if tikz is None else render_candidate(source,target)
    pdf = read_pdf(pdf_path)
    result = compare(g,pdf,relations)
    save_json(work/f'{tag}-verification.json',result)
    panel_overlay(g,pdf,result,work,tag)
    prompt_name = 'repair-prompt.md' if tikz is None else f'{tag}-repair-prompt.md'
    (work/prompt_name).write_text(repair_prompt(bid,stem,g,relations,result),encoding='utf-8')
    return result


def extract(args):
    bid,stem,book,work,g,relations,model = prepare(args,args.model)
    source = skeleton(g,relations)
    (work/'candidate.tex').write_text(source,encoding='utf-8')
    result = verify_one(bid,stem,book,work,g,relations,source,'candidate')
    print(f'{bid}/{stem}: {len(g["points"])} points, {len(g["lines"])} segments, {len(g["circles"])} circles; '
          f'candidate score={result["score"]:.3f}, errors={len(result["errors"])}')
    print(work)


def verify(args):
    bid,stem,book,work,g,relations,model = prepare(args,args.model)
    result = verify_one(bid,stem,book,work,g,relations)
    print(f'{bid}/{stem}: score={result["score"]:.3f}, passed={result["passed"]}')
    for error in result['errors']:
        print('  '+error)
    print(work)


def compare_command(args):
    bid,stem,book,work,g,relations,model = prepare(args,True)
    results = {}
    results['current'] = verify_one(bid,stem,book,work,g,relations)
    guided = skeleton(g,relations)
    (work/'model-assisted.tex').write_text(guided,encoding='utf-8')
    results['model-assisted'] = verify_one(bid,stem,book,work,g,relations,guided,'model-assisted')
    direct = model.get('qwen_tikz',{}).get('tikz')
    if direct:
        (work/'qwen-direct.tex').write_text(direct,encoding='utf-8')
        try:
            results['qwen-direct'] = verify_one(bid,stem,book,work,g,relations,direct,'qwen-direct')
        except Exception as exc:
            results['qwen-direct'] = dict(passed=False,errors=[str(exc)])
    else:
        results['qwen-direct'] = dict(passed=False,score=None,
                                      errors=['Qwen output did not contain a complete tikzpicture'])
    save_json(work/'comparison.json',results)
    for name,result in results.items():
        print(f'{name}: score={result.get("score","compile-error")}, passed={result["passed"]}, errors={len(result["errors"])}')
    print(work)


def extended(args):
    from scripts.tools.geo_ocr.models import docker_inference
    bid,stem,book,work,g,relations,model = prepare(args,False)
    results = {}
    image = book/'figures'/f'{stem}.png'
    for kind,filename in [('pgdp','pgdp.json'),('detikzify','detikzify-direct.tex')]:
        try:
            metadata = docker_inference(image,kind+'_runner.py',work/filename,kind,reuse=args.reuse,v1=not args.large_model,mps=args.mps)
            save_json(work/f'{kind}-runtime.json',metadata)
            candidate = work/filename if kind=='detikzify' else work/'pgdp-candidate.tex'
            if kind=='detikzify':
                from scripts.tools.geo_ocr.models import tikz_program
                source = tikz_program(candidate.read_text(encoding='utf-8'))
                if source is None:
                    raise RuntimeError('DeTikZify output has no complete tikzpicture')
            else:
                source = candidate.read_text(encoding='utf-8')
            results[kind] = verify_one(bid,stem,book,work,g,relations,source,kind)
        except Exception as exc:
            results[kind] = dict(passed=False,score=None,errors=[str(exc)])
    save_json(work/'extended-comparison.json',results)
    for name,result in results.items():
        print(f'{name}: score={result.get("score")}, passed={result["passed"]}, errors={len(result["errors"])}')
    print(work)


def audit(args):
    book = ROOT/'books'/args.bid.zfill(2)
    figures = sorted((book/'figures').glob('*.png'))
    if args.limit:
        figures = figures[:args.limit]
    results = []
    for i,image in enumerate(figures,1):
        args.stem = image.stem
        try:
            bid,stem,book,work,g,relations,model = prepare(args,False)
            result = verify_one(bid,stem,book,work,g,relations)
            results.append(dict(figure=stem,score=result['score'],passed=result['passed'],errors=result['errors']))
            print(f'[{i}/{len(figures)}] {stem}: {result["score"]:.3f}',flush=True)
        except Exception as exc:
            results.append(dict(figure=image.stem,passed=False,errors=[str(exc)]))
            print(f'[{i}/{len(figures)}] {image.stem}: ERROR {exc}',flush=True)
    results.sort(key=lambda item:item.get('score',1e9),reverse=True)
    path = ROOT/'build'/'geo_ocr'/args.bid.zfill(2)/'audit.json'
    save_json(path,results)
    print(f'{len(results)} figures; {sum(r["passed"] for r in results)} passed; {path}')


def main():
    parser = argparse.ArgumentParser(description='Geometry OCR and compiled TikZ verification')
    parser.add_argument('--llama',help='path to llama-mtmd-cli')
    sub = parser.add_subparsers(dest='command',required=True)
    for name in ('extract','verify','compare','extended'):
        command = sub.add_parser(name)
        command.add_argument('bid')
        command.add_argument('stem')
        if name not in ('compare','extended'):
            command.add_argument('--model',action='store_true')
        if name == 'extended':
            command.add_argument('--reuse',action='store_true',help='reuse existing PGDPNet/DeTikZify outputs')
            command.add_argument('--large-model',action='store_true',help='use DeTikZify v2.5-8B instead of the default 1.1B model')
            command.add_argument('--mps',action='store_true',help='run DeTikZify 1.1B on macOS Metal GPU')
    command = sub.add_parser('audit')
    command.add_argument('bid')
    command.add_argument('--limit',type=int)
    args = parser.parse_args()
    {'extract':extract,'verify':verify,'compare':compare_command,'extended':extended,'audit':audit}[args.command](args)


if __name__ == '__main__':
    main()
