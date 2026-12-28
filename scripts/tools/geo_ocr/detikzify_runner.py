#!/usr/bin/env python3
import argparse
import json
import os
import time
from pathlib import Path

if os.environ.get('DETIKZIFY_V1') != '1':
    os.environ.setdefault('HF_HUB_OFFLINE','1')
    os.environ.setdefault('TRANSFORMERS_OFFLINE','1')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--image',required=True)
    parser.add_argument('--model',required=True)
    parser.add_argument('--output',required=True)
    parser.add_argument('--max-length',type=int,default=2400)
    parser.add_argument('--v1',action='store_true')
    parser.add_argument('--device',choices=['cpu','mps'],default='cpu')
    args = parser.parse_args()
    if args.v1:
        os.environ['DETIKZIFY_V1'] = '1'
        os.environ.pop('HF_HUB_OFFLINE',None)
        os.environ.pop('TRANSFORMERS_OFFLINE',None)
    import torch
    torch.set_num_threads(min(24,os.cpu_count() or 8))
    import typing
    import typing_extensions
    if not hasattr(typing,'Unpack'):
        typing.Unpack = typing_extensions.Unpack
    from detikzify.model import load
    from detikzify.infer import DetikzifyPipeline
    start = time.perf_counter()
    model,processor = load(model_name_or_path=args.model,device_map=args.device,torch_dtype=torch.float16 if args.v1 else 'auto',is_v1=args.v1,
                           modality_projector=str(Path(args.model)/'projector'/'model.safetensors') if args.v1 else None)
    if args.v1 and not hasattr(model.config,'text_config'):
        model.config.text_config = model.config
    loaded = time.perf_counter()
    print(f'Model loaded in {loaded-start:.1f}s',flush=True)
    torch.manual_seed(0)
    pipeline = DetikzifyPipeline(model,processor,metric='fast')
    pipeline.gen_kwargs['max_length'] = args.max_length
    print('Generating TikZ',flush=True)
    figure = pipeline.sample(image=args.image)
    Path(args.output).write_text(figure.code,encoding='utf-8')
    report = dict(model=Path(args.model).name,load_seconds=loaded-start,
                  generation_seconds=time.perf_counter()-loaded,output_characters=len(figure.code))
    Path(args.output).with_suffix('.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
