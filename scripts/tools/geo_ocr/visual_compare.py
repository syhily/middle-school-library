#!/usr/bin/env python3
import argparse
import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

from scripts.tools.geo_ocr.construct import context, hypotheses
from scripts.tools.geo_ocr.detect import detect
from scripts.tools.geo_ocr.pdf_geometry import align, read_pdf
from scripts.tools.geo_ocr.runtime import render_candidate

BLUE = np.array([25,95,220],dtype=float)


def write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def overlay_images(original,page,pdf_geometry,matrix,work):
    width,height = original.width,original.height
    zoom = 1
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom,zoom),alpha=False)
    rendered = np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width,pix.n)
    mask = (rendered[:,:,:3].mean(axis=2)<245).astype(np.uint8)
    blue = np.full((pix.height,pix.width,3),255,np.uint8)
    blue[mask.astype(bool)] = BLUE.astype(np.uint8)
    Image.fromarray(blue).save(work/'rendered-blue.png')
    mapped = cv2.warpAffine(mask,np.asarray(matrix,dtype=float),(width,height),
                            flags=cv2.INTER_NEAREST,borderMode=cv2.BORDER_CONSTANT,borderValue=0)
    base = np.asarray(original).astype(float)
    alpha = .82*mapped[:,:,None]
    result = np.rint(base*(1-alpha)+BLUE[None,None,:]*alpha).clip(0,255).astype(np.uint8)
    Image.fromarray(result).save(work/'overlay.png')


def visual_compare(bid,stem,candidate=None):
    book = ROOT/'books'/bid
    original_path = book/'figures'/f'{stem}.png'
    tikz_path = Path(candidate) if candidate else book/'tikz'/f'{stem}.tex'
    if not original_path.is_file():
        raise FileNotFoundError(original_path)
    if not tikz_path.is_file():
        raise FileNotFoundError(tikz_path)
    work = ROOT/'build'/'geo_ocr'/bid/stem/'visual'
    work.mkdir(parents=True,exist_ok=True)
    pdf_path = render_candidate(tikz_path.read_text(encoding='utf-8'),work)
    with Image.open(original_path) as source:
        original = source.convert('RGB')
    doc = pymupdf.open(pdf_path)
    page = doc[0]
    zoom = 2*original.width/page.rect.width
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom,zoom),alpha=False)
    page_image = Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
    pdf = read_pdf(pdf_path)
    original.save(work/'original.png')
    page_image.save(work/'rendered.png')
    height = max(original.height,page_image.height)
    result = Image.new('RGB',(original.width+page_image.width,height+32),'white')
    result.paste(original,(0,32))
    result.paste(page_image,(original.width,32))
    draw = ImageDraw.Draw(result)
    draw.text((8,8),f'{stem}  ORIGINAL',fill=(160,20,20))
    draw.text((original.width+8,8),'TIKZ / CANDIDATE',fill=(20,80,160))
    result.save(work/'comparison.png')
    gray = cv2.imread(str(original_path),cv2.IMREAD_GRAYSCALE)
    geometry = detect(gray)
    relations = hypotheses(context(book,stem))
    registration = None
    try:
        fitted = align(geometry,pdf)
        registration = dict(method='similarity',score=fitted['score'],
                            review_required=fitted['score']>3,
                            matrix=fitted['matrix'].tolist(),inverse=fitted['inverse'].tolist())
        matrix = fitted['matrix']
    except Exception as exc:
        scale = original.width/page.rect.width
        matrix = np.array([[scale,0,0],[0,scale,0]])
        registration = dict(method='page_scale_fallback',score=None,matrix=matrix.tolist(),
                            warning=f'Geometry registration failed: {exc}')
    overlay_images(original,page,pdf,matrix,work)
    doc.close()
    source = tikz_path.read_text(encoding='utf-8')
    tikz_math_labels = re.findall(r'\{\$([^$]+)\$\}',source)
    rendered_bases = {label['base'] for label in pdf['labels']}
    possibly_missing = [text for text in tikz_math_labels if re.fullmatch('[A-Z]',text) and text not in rendered_bases]
    report = dict(book=bid,figure=stem,original=str(original_path.relative_to(ROOT)),
                  tikz=str(tikz_path),status='ready_for_visual_review',
                  tikz_math_labels=tikz_math_labels,possibly_missing_ascii_labels=possibly_missing,
                  registration=registration,
                  detected_counts=dict(points=len(geometry['points']),lines=len(geometry['lines']),
                                       circles=len(geometry['circles'])),
                  rendered_counts=dict(paths=len(pdf['paths']),lines=len(pdf['lines']),
                                       circles=len(pdf['circles']),labels=len(pdf['labels'])),
                  rendered_labels=[label['text'] for label in pdf['labels']],
                  text_constraints=relations,
                  outputs=dict(comparison='comparison.png',overlay='overlay.png',blue='rendered-blue.png'),
                  acceptance='Requires full-image and text-context review; OCR score alone is not acceptance')
    write_json(work/'report.json',report)
    return work,report


def audit_book(bid,limit=None):
    book = ROOT/'books'/bid
    figures = sorted((book/'figures').glob('*.png'))
    if limit is not None:
        figures = figures[:limit]
    reports = []
    for image in figures:
        try:
            work,report = visual_compare(bid,image.stem)
            reports.append(report)
            print(f'{bid}/{image.stem}: {report["registration"]["method"]} score={report["registration"]["score"]}')
        except Exception as exc:
            reports.append(dict(book=bid,figure=image.stem,status='error',error=str(exc)))
            print(f'{bid}/{image.stem}: ERROR {exc}')
    path = ROOT/'build'/'geo_ocr'/bid/'visual-audit.json'
    write_json(path,reports)
    return path


def main():
    parser = argparse.ArgumentParser(description='Full-image and blue-overlay scan/TikZ verification')
    parser.add_argument('bid')
    parser.add_argument('stem',nargs='?')
    parser.add_argument('--candidate',help='candidate TikZ file to render instead of the book version')
    parser.add_argument('--limit',type=int,help='audit the first N figures when stem is omitted')
    args = parser.parse_args()
    bid = args.bid.zfill(2)
    if args.stem:
        work,_ = visual_compare(bid,args.stem,args.candidate)
        print(work/'comparison.png')
        print(work/'overlay.png')
        print(work/'report.json')
    else:
        print(audit_book(bid,args.limit))


if __name__ == '__main__':
    main()
