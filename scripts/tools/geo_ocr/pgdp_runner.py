#!/usr/bin/env python3
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PGDP = ROOT/'build'/'geo-models'/'pgdp'/'PGDP-main'
sys.path.insert(0,str(PGDP))


def tikz(primitives,size):
    w,h = size
    scale = 55/max(w,h)
    out = [r'\begin{tikzpicture}[x=1mm,y=1mm,line cap=round,line join=round,line width=0.8pt]',
           rf'\path[use as bounding box] (0,0) rectangle ({w*scale:.4f},{h*scale:.4f});']
    for item in primitives:
        loc = item['loc']
        if item['type']=='line':
            (x1,y1),(x2,y2) = loc
            out.append(rf'\draw ({x1*scale:.4f},{(h-y1)*scale:.4f}) -- ({x2*scale:.4f},{(h-y2)*scale:.4f});')
        elif item['type']=='circle':
            (x,y),radius = loc[:2]
            out.append(rf'\draw ({x*scale:.4f},{(h-y)*scale:.4f}) circle ({radius*scale:.4f}mm);')
        elif item['type']=='point':
            (x,y), = loc
            out.append(rf'\fill ({x*scale:.4f},{(h-y)*scale:.4f}) circle (0.35mm);')
    return '\n'.join(out+[r'\end{tikzpicture}',''])


def main():
    rcnn = PGDP/'geo_parse/modeling/detector/generalized_rcnn.py'
    source = rcnn.read_text()
    cuda = 'loc_map.expand(len(features[0]),-1,-1,-1).cuda()'
    if cuda in source:
        rcnn.write_text(source.replace(cuda,'loc_map.expand(len(features[0]),-1,-1,-1).to(features[0].device)'))
    parser = argparse.ArgumentParser()
    parser.add_argument('--image',required=True)
    parser.add_argument('--weights',required=True)
    parser.add_argument('--output',required=True)
    parser.add_argument('--candidate',required=True)
    args = parser.parse_args()
    subprocess.run([sys.executable,'setup.py','build_ext','--inplace'],cwd=PGDP,check=True)
    import cv2
    from demo.predictor import GeoDemo
    from geo_parse.config import cfg
    import geo_parse.structures.boxlist_ops
    from torchvision.ops import batched_nms
    geo_parse.structures.boxlist_ops._box_ml_nms = batched_nms
    cfg.merge_from_file(str(PGDP/'configs/PGDP5K/geo_MNV2_FPN.yaml'))
    cfg.MODEL.WEIGHT = args.weights
    cfg.MODEL.DEVICE = 'cpu'
    text_path = Path(args.output).with_suffix('.text.json')
    text_path.write_text('{}')
    start = time.perf_counter()
    demo = GeoDemo(cfg,categories={},text_content_path=str(text_path))
    image = cv2.imread(args.image)
    prediction = demo.compute_prediction(image)
    seg = prediction['seg']
    primitives = []
    for label,loc,identity in zip(seg.get_field('labels'),seg.get_field('locs'),seg.get_field('ids')):
        kind = {1:'point',2:'line',3:'circle'}.get(int(label))
        if kind:
            primitives.append(dict(type=kind,loc=loc,id=str(identity)))
    size = [int(image.shape[1]),int(image.shape[0])]
    result = dict(model='PeijieWang/PGDPNet',weights=args.weights,seconds=time.perf_counter()-start,
                  image=args.image,size=size,primitives=primitives)
    Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    Path(args.candidate).write_text(tikz(primitives,size),encoding='utf-8')
    print(json.dumps({kind:sum(item['type']==kind for item in primitives) for kind in ('point','line','circle')}))


if __name__ == '__main__':
    main()
