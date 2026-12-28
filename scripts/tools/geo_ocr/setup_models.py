#!/usr/bin/env python3
import argparse
import hashlib
import os
import subprocess
import sys
import tarfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEST = ROOT/'build'/'geo-models'
LLAMA_TAG = 'b13759'
FILES = {
    'gdp': [
        ('GDP-4B.Q4_K_M.gguf','https://huggingface.co/mradermacher/GDP-4B-GGUF/resolve/main/GDP-4B.Q4_K_M.gguf',
         'f81aaf2a1b68528e07f903d6fa0fc55f8211593bdf26d4e9844d37db41ec9a4e'),
        ('GDP-4B.mmproj-Q8_0.gguf','https://huggingface.co/mradermacher/GDP-4B-GGUF/resolve/main/GDP-4B.mmproj-Q8_0.gguf',
         '13a6b7e2466022513dc4841deffd500f48fadceecec3f98d0b802d951a173bec'),
    ],
    'qwen': [
        ('Qwen3-VL-2B-Instruct-Q8_0.gguf','https://huggingface.co/ggml-org/Qwen3-VL-2B-Instruct-GGUF/resolve/main/Qwen3-VL-2B-Instruct-Q8_0.gguf',
         'b7802e29f71a9e5b5e3f83f613df898a2204342dcea71a231ea501d481813c39'),
        ('mmproj-Qwen3-VL-2B-Instruct-Q8_0.gguf','https://huggingface.co/ggml-org/Qwen3-VL-2B-Instruct-GGUF/resolve/main/mmproj-Qwen3-VL-2B-Instruct-Q8_0.gguf',
         '69066c8f279ec85ff48ab4059f6ebba0d2932ca57667f2bbdac7d9805bca9e7b'),
    ],
    'pgdp': [
        ('pgdp/model_final.pth','https://huggingface.co/PeijieWang/PGDPNet/resolve/main/model_final.pth',
         '9e48680229e22a359792016dd64ae5363713a0a7ef37fe4f8bfab938e8ceafdd'),
    ],
}

DETIKZIFY = 'hf/hub/models--nllg--detikzify-v2.5-8b'
FILES['detikzify'] = [
    (f'{DETIKZIFY}/model-0000{i}-of-00004.safetensors',
     f'https://huggingface.co/nllg/detikzify-v2.5-8b/resolve/main/model-0000{i}-of-00004.safetensors',digest)
    for i,digest in enumerate([
        '3e92a22dd5b079870844eb164b0a00542798d2fdc3adf611c857a3d9125c4e3a',
        'e0f67379cb000fec999d7ed18c504baa8c104dbd1683cb5128d5e3fd2a0fa2f4',
        '3cfef31a9775aaa7457d92f28adf59089151c33d2f923b0b72fa6a72d4074085',
        '9d8347f2335dd91e5a4ab7bd9ae6e126c44ac9283f63c7d1c6e2830840310d5d'],1)
]
FILES['detikzify'] += [
    (f'{DETIKZIFY}/{name}',f'https://huggingface.co/nllg/detikzify-v2.5-8b/resolve/main/{name}',None)
    for name in ['config.json','generation_config.json','model.safetensors.index.json','preprocessor_config.json',
                 'processor_config.json','special_tokens_map.json','tokenizer.json','tokenizer_config.json']
]
DETIKZIFY1B = 'hf/hub/models--nllg--detikzify-tl-1.1b'
FILES['detikzify1b'] = [
    (f'{DETIKZIFY1B}/model.safetensors','https://huggingface.co/nllg/detikzify-tl-1.1b/resolve/main/model.safetensors',
     '3ef285e2bd2a0d87cd4bf0929f1ceb08b570b84d1a9af2a95093af025007760b'),
    (f'{DETIKZIFY1B}/projector/model.safetensors','https://huggingface.co/nllg/detikzify-tl-1.1b/resolve/main/projector/model.safetensors',
     'cf41c70e3b1145fa50b94688eaaa94d01c4206575df119226b7c6deba20682b5'),
    (f'{DETIKZIFY1B}/config.json','https://huggingface.co/nllg/detikzify-tl-1.1b/resolve/main/config.json',None),
    (f'{DETIKZIFY1B}/generation_config.json','https://huggingface.co/nllg/detikzify-tl-1.1b/resolve/main/generation_config.json',None),
]


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):
            digest.update(block)
    return digest.hexdigest()


def download(name,url,expected,force=False):
    path = DEST/name
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and not force:
        if expected is None or sha256(path)==expected:
            print(f'OK {name}')
            return
        raise RuntimeError(f'{name} exists with a different checksum; use --force to replace it')
    partial = path.with_suffix(path.suffix+'.part')
    print(f'Downloading {name}')
    subprocess.run(['curl','-fL','--retry','3','-o',str(partial),url],check=True)
    actual = sha256(partial)
    if expected is not None and actual != expected:
        raise RuntimeError(f'checksum mismatch for {name}: {actual}')
    os.replace(partial,path)
    print(f'OK {name}')


def build_llama(force=False):
    executable = DEST/'cpu'/'bin'/'llama-mtmd-cli'
    if executable.exists() and not force:
        print(f'OK {executable}')
        return
    archive = DEST/'llama.tar.gz'
    subprocess.run(['curl','-fL','--retry','3','-o',str(archive),
                    f'https://codeload.github.com/ggml-org/llama.cpp/tar.gz/refs/tags/{LLAMA_TAG}'],check=True)
    with tarfile.open(archive) as tar:
        tar.extractall(DEST)
    source = DEST/f'llama.cpp-{LLAMA_TAG}'
    subprocess.run(['cmake','-S',str(source),'-B',str(DEST/'cpu'),'-DGGML_METAL=OFF','-DGGML_OPENMP=OFF',
                    '-DLLAMA_BUILD_TESTS=OFF','-DLLAMA_BUILD_EXAMPLES=OFF','-DLLAMA_CURL=OFF',
                    '-DCMAKE_BUILD_TYPE=Release'],check=True)
    subprocess.run(['cmake','--build',str(DEST/'cpu'),'--target','llama-mtmd-cli','-j',str(min(12,os.cpu_count() or 4))],check=True)


def setup_mps():
    if not (DEST/'mps-venv'/'bin'/'python').exists():
        venv.EnvBuilder(with_pip=True).create(DEST/'mps-venv')
    pip = [str(DEST/'mps-venv'/'bin'/'pip')]
    subprocess.run(pip+['install','torch==2.2.2','torchvision==0.17.2'],check=True)
    subprocess.run(pip+['install','--ignore-requires-python','--no-deps',
                        'detikzify[legacy] @ git+https://github.com/potamides/DeTikZify@13ac429925f0125ce5117676450134f400499d0d'],check=True)
    subprocess.run(pip+['install','transformers[accelerate,tokenizers]==4.52.4','datasets==3.6.0',
                        'Pillow==10.4.0','requests~=2.32.3','numpy==1.26.4','PyMuPDF~=1.24.10',
                        'pdf2image~=1.17.0','pdfCropMargins~=2.1.4','POT~=0.9.4','torchmetrics~=1.7.2',
                        'timm~=1.0.11','typing_extensions>=4.12'],check=True)


def main():
    parser = argparse.ArgumentParser(description='Download pinned local vision models and build llama.cpp')
    parser.add_argument('--models',choices=['base','gdp','qwen','pgdp','detikzify','detikzify1b','extended','all'],default='base')
    parser.add_argument('--skip-build',action='store_true')
    parser.add_argument('--force',action='store_true')
    parser.add_argument('--mps',action='store_true',help='install the macOS Metal environment for DeTikZify 1.1B')
    args = parser.parse_args()
    DEST.mkdir(parents=True,exist_ok=True)
    groups = {'base':['gdp','qwen'],'extended':['pgdp','detikzify1b'],'all':list(FILES)}
    kinds = groups.get(args.models,[args.models])
    for kind in kinds:
        for item in FILES[kind]:
            download(*item,force=args.force)
    if 'pgdp' in kinds and not (DEST/'pgdp'/'PGDP-main').exists():
        archive = DEST/'pgdp'/'code.tar.gz'
        archive.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['curl','-fL','--retry','3','-o',str(archive),
                        'https://codeload.github.com/mingliangzhang2018/PGDP/tar.gz/refs/heads/main'],check=True)
        with tarfile.open(archive) as tar:
            tar.extractall(archive.parent)
    if not args.skip_build and any(kind in ('gdp','qwen') for kind in kinds):
        build_llama(args.force)
    if args.mps:
        setup_mps()


if __name__ == '__main__':
    main()
