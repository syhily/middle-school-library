import json
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MODEL_DIR = ROOT/'build'/'geo-models'


def invoke(kind,image,prompt,outdir,llama=None,tokens=700):
    outdir = Path(outdir)
    outdir.mkdir(parents=True,exist_ok=True)
    if kind == 'gdp':
        model = MODEL_DIR/'GDP-4B.Q4_K_M.gguf'
        vision = MODEL_DIR/'GDP-4B.mmproj-Q8_0.gguf'
    elif kind == 'qwen':
        model = MODEL_DIR/'Qwen3-VL-2B-Instruct-Q8_0.gguf'
        vision = MODEL_DIR/'mmproj-Qwen3-VL-2B-Instruct-Q8_0.gguf'
    else:
        raise ValueError(kind)
    executable = Path(llama) if llama else MODEL_DIR/'cpu'/'bin'/'llama-mtmd-cli'
    if not executable.exists() or not model.exists() or not vision.exists():
        raise RuntimeError(f'{kind}: run scripts/tools/geo_ocr/setup_models.py first')
    command = [str(executable),'-m',str(model),'--mmproj',str(vision),'--image',str(image),
               '-p',prompt,'-t','12','-c','4096','-n',str(tokens),'--temp','0','--no-warmup',
               '--image-min-tokens','1024']
    start = time.perf_counter()
    proc = subprocess.run(command,cwd=ROOT,capture_output=True,text=True,timeout=900)
    log = proc.stdout+'\n'+proc.stderr
    (outdir/f'{kind}.log').write_text(log,encoding='utf-8')
    if proc.returncode:
        raise RuntimeError(f'{kind} inference failed: {log[-2000:]}')
    text = proc.stdout.strip()
    text = re.sub(r'^```(?:json|latex|tex)?\s*','',text)
    text = re.sub(r'```\s*$','',text).strip()
    (outdir/f'{kind}.txt').write_text(text,encoding='utf-8')
    return dict(text=text,seconds=time.perf_counter()-start,model=model.name)


def gdp_geometry(text):
    points = []
    lines = []
    for a in re.findall(r'\*\*Points:\*\*\s*\[([^\]]+)\]',text):
        points.extend(re.findall(r'\b[A-Z]\b',a))
    for letters in re.findall(r'^\s*(?:line|Line)\s+([A-Z ]+)\s*$',text,re.M):
        letters = ''.join(letters.split())
        if len(letters)>=2:
            lines.append(letters)
    return dict(points=points,lines=lines,raw=text)


def qwen_positions(text,size):
    match = re.search(r'\{.*\}',text,re.S)
    if not match:
        return {}
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    result = {}
    for name,xy in data.items():
        if re.fullmatch('[A-Z]',name) and isinstance(xy,list) and len(xy)==2:
            try:
                x,y = map(float,xy)
            except (TypeError,ValueError):
                continue
            if 0<=x<=1000 and 0<=y<=1000:
                result[name] = [x*size[0]/1000,y*size[1]/1000]
    return result


def tikz_program(text):
    match = re.search(r'\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}',text,re.S)
    return match.group(0)+'\n' if match else None


def run_models(image,size,outdir,llama=None):
    result = {}
    text = invoke('gdp',image,'Please parse the geometric diagram and provide its formal description.',outdir,llama)
    result['gdp'] = dict(**gdp_geometry(text['text']),seconds=text['seconds'],model=text['model'])
    prompt = ('Locate each labeled geometry vertex. Return only a JSON object mapping each letter to the [x,y] '
              'of the vertex (not the text), normalized to 0..1000 from top left.')
    text = invoke('qwen',image,prompt,outdir,llama,tokens=450)
    result['qwen'] = dict(positions=qwen_positions(text['text'],size),raw=text['text'],seconds=text['seconds'],model=text['model'])
    prompt = ('Redraw this mathematical figure using plain TikZ coordinates, \\coordinate, \\draw and \\node. '
              'Preserve every label, vertex, segment, dashed segment and circle. Output exactly one tikzpicture. '
              'Start with \\begin{tikzpicture}. Do not output documentclass, usepackage, document, explanations or repeated text.')
    text = invoke('qwen',image,prompt,outdir,llama,tokens=550)
    result['qwen_tikz'] = dict(tikz=tikz_program(text['text']),raw=text['text'],seconds=text['seconds'],model=text['model'])
    return result


def docker_inference(image,script,output,kind,reuse=False,v1=False,mps=False):
    if reuse and Path(output).exists():
        return dict(cached=True,seconds=0.0,output=str(Path(output).relative_to(ROOT)))
    if mps and kind == 'detikzify':
        model = MODEL_DIR/'hf'/'hub'/'models--nllg--detikzify-tl-1.1b'
        command = [str(MODEL_DIR/'mps-venv'/'bin'/'python'),f'scripts/tools/geo_ocr/{script}',
                   '--image',str(image),'--output',str(output),'--model',str(model),'--v1','--device','mps',
                   '--max-length','1200']
        env = dict(os.environ,HF_HOME=str(MODEL_DIR/'hf'))
        start = time.perf_counter()
        proc = subprocess.run(command,cwd=ROOT,capture_output=True,text=True,timeout=1800,env=env)
        log_path = Path(output).with_suffix('.log')
        log_path.write_text(proc.stdout+'\n'+proc.stderr,encoding='utf-8')
        if proc.returncode:
            raise RuntimeError(f'Metal inference failed; see {log_path}: {proc.stderr[-1800:]}')
        return dict(seconds=time.perf_counter()-start,device='mps',log=str(log_path.relative_to(ROOT)))
    command = ['docker','run','--rm','-v',f'{ROOT}:/work','-v',f'{MODEL_DIR}/hf:/root/.cache/huggingface',
               '-w','/work',f'geo-ocr/{kind}',
               'python',f'scripts/tools/geo_ocr/{script}', '--image',str(image),'--output',str(output)]
    if kind == 'pgdp':
        command += ['--weights',str(MODEL_DIR/'pgdp'/'model_final.pth'),
                    '--candidate',str(Path(output).with_name('pgdp-candidate.tex'))]
    else:
        model = 'models--nllg--detikzify-tl-1.1b' if v1 else 'models--nllg--detikzify-v2.5-8b'
        command += ['--model',str(MODEL_DIR/'hf'/'hub'/model)]
        if v1:
            command += ['--v1','--max-length','1200']
    start = time.perf_counter()
    proc = subprocess.run(command,cwd=ROOT,capture_output=True,text=True,timeout=3600)
    log_path = Path(output).with_suffix('.log')
    log_path.write_text(proc.stdout+'\n'+proc.stderr,encoding='utf-8')
    if proc.returncode:
        raise RuntimeError(f'{kind} inference failed; see {log_path}: {proc.stderr[-1800:]}')
    return dict(seconds=time.perf_counter()-start,log=str(log_path.relative_to(ROOT)))
