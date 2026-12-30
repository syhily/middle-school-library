import itertools
import re
import unicodedata

import cv2
import numpy as np
import pymupdf

from .detect import norm


def cubic(item, n=17):
    start, c1, c2, end = (np.array([point.x, point.y]) for point in item[1:])
    t = np.linspace(0, 1, n)[:, None]
    return (1-t)**3*start + 3*(1-t)**2*t*c1 + 3*(1-t)*t*t*c2 + t**3*end


def bezier_circle(items):
    if len(items) != 4 or any(item[0] != 'c' for item in items):
        return None
    pts = np.concatenate([cubic(item)[:-1] for item in items])
    x, y, w, h = cv2.boundingRect(pts.astype(np.float32))
    if min(w, h) < 5 or abs(w-h) > .02*max(w, h):
        return None
    a, b, c = np.linalg.lstsq(np.c_[2*pts, np.ones(len(pts))], (pts**2).sum(1), rcond=None)[0]
    center = np.array([a, b])
    radius = np.sqrt(max(0, c + a*a + b*b))
    residual = abs(np.linalg.norm(pts-center, axis=1)-radius)
    if np.median(residual) > .003*radius or np.max(residual) > .015*radius:
        return None
    return center, radius


def read_pdf(path):
    with pymupdf.open(path) as doc:
        if len(doc) != 1:
            raise ValueError(f'expected one-page figure PDF: {path}')
        page = doc[0]
        paths, segments, rings = [], [], []
        for drawing in page.get_drawings():
            if drawing['type'] != 's' or not drawing.get('width'):
                continue
            ring = bezier_circle(drawing['items'])
            if ring is not None:
                center, radius = ring
                angle = np.linspace(0, 2*np.pi, 181)
                paths.append(center + radius*np.stack([np.cos(angle), np.sin(angle)], axis=1))
                rings.append(dict(center=center, radius=radius))
                continue
            current = None
            for item in drawing['items']:
                if item[0] == 'l':
                    points = [np.array([p.x,p.y]) for p in item[1:]]
                    if current is not None and norm(current[-1]-points[0]) < .1:
                        current.append(points[1])
                    else:
                        if current is not None:
                            paths.append(np.array(current))
                        current = points[:]
                    if norm(points[0]-points[1]) > .4:
                        segments.append(points)
                elif item[0] == 'c':
                    if current is not None:
                        paths.append(np.array(current))
                        current = None
                    paths.append(cubic(item))
                elif item[0] == 're':
                    rect = item[1]
                    points = [np.array([rect.x0,rect.y0]), np.array([rect.x1,rect.y0]),
                              np.array([rect.x1,rect.y1]), np.array([rect.x0,rect.y1]), np.array([rect.x0,rect.y0])]
                    if current is not None:
                        paths.append(np.array(current))
                    paths.append(np.array(points))
                    current = None
                    segments.extend(points[i:i+2] for i in range(4))
            if current is not None:
                paths.append(np.array(current))
        labels = []
        for word in page.get_text('words'):
            text = unicodedata.normalize('NFKC', word[4]).strip()
            match = re.search('[A-Za-z]', text)
            if match:
                labels.append(dict(text=text, base=match.group(0).upper(),
                                   center=np.array([(word[0]+word[2])/2,(word[1]+word[3])/2]),
                                   bbox=list(word[:4])))
        width, height = float(page.rect.width), float(page.rect.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2,2), colorspace=pymupdf.csGRAY)
        ink = 255-np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width)
    return dict(size=[width,height], paths=paths, lines=segments, circles=rings, labels=labels,
                page_rect=[0,0,width,height], ink=ink)


def sample_paths(paths, spacing=3):
    result = []
    for path in paths:
        length = np.linalg.norm(np.diff(path,axis=0),axis=1)
        s = np.r_[0,np.cumsum(length)]
        if s[-1] > 0:
            result.extend(np.array([np.interp(np.arange(0,s[-1],spacing),s,path[:,i]) for i in range(2)]).T)
    return np.array(result) if result else np.empty((0,2))


def source_paths(g):
    result = [np.array([g['points'][a],g['points'][b]]) for a,b in (edge['ends'] for edge in g['lines'])]
    for ring in g['circles']:
        angle = np.linspace(0,2*np.pi,181)
        result.append(ring['center'] + ring['radius']*np.stack([np.cos(angle),np.sin(angle)],axis=1))
    return result


def similarity(src1, src2, dst1, dst2):
    if norm(src2-src1) < .01 or norm(dst2-dst1) < .01:
        return None
    a = complex(*(src2-src1))/complex(*(dst2-dst1))
    b = complex(*src1)-a*complex(*dst1)
    return np.array([[a.real,-a.imag,b.real],[a.imag,a.real,b.imag]])


def transform(points, matrix):
    points = np.asarray(points)
    return points @ matrix[:,:2].T + matrix[:,2]


def distances(dt, xy, cap):
    if len(xy) == 0:
        return np.array([])
    values = cv2.remap(dt,xy[:,0].astype(np.float32).reshape(-1,1),
                       xy[:,1].astype(np.float32).reshape(-1,1),cv2.INTER_NEAREST,
                       borderMode=cv2.BORDER_CONSTANT,borderValue=cap).ravel()
    return np.minimum(values,cap)


def align(g, pdf):
    sp, pp = source_paths(g), pdf['paths']
    source = sample_paths(sp)
    target = sample_paths(pp)
    if len(source) == 0 or len(target) == 0:
        raise ValueError('no comparable vector strokes')
    stroke = g['stroke']
    source_mask = np.zeros(g['size'][::-1],np.uint8)
    for path in sp:
        cv2.polylines(source_mask,[np.rint(path).astype(np.int32)],False,1,max(1,round(stroke*.18)))
    # PDF is rendered at 2 pixels per PDF unit.
    target_mask = np.zeros((round(pdf['size'][1]*2),round(pdf['size'][0]*2)),np.uint8)
    for path in pp:
        cv2.polylines(target_mask,[np.rint(path*2).astype(np.int32)],False,1,1)
    source_dt = cv2.distanceTransform(1-source_mask,cv2.DIST_L2,5)
    target_dt = cv2.distanceTransform(1-target_mask,cv2.DIST_L2,5)
    source_long = sorted(g['lines'],key=lambda edge: norm(g['points'][edge['ends'][0]]-g['points'][edge['ends'][1]]),reverse=True)[:16]
    target_long = sorted(pdf['lines'],key=lambda pair: norm(pair[0]-pair[1]),reverse=True)[:24]
    trials = []
    def score(matrix):
        if matrix is None:
            return 1e9
        if abs(np.linalg.det(matrix[:,:2])) < 1e-12:
            return 1e9
        angle = np.degrees(np.arctan2(matrix[1,0],matrix[0,0]))
        if abs(angle) > 15:
            return 1e9
        mapped = transform(target,matrix)
        forward = distances(source_dt,mapped,4*stroke)
        inverse = np.linalg.inv(np.vstack([matrix,[0,0,1]]))[:2]
        back = transform(source,inverse)*2
        backward = distances(target_dt,back,4*stroke)
        return float(np.mean(forward)+np.mean(backward))
    if g['circles'] and pdf['circles']:
        for src_i,src_j in itertools.combinations(g['circles'],2):
            for dst_i,dst_j in itertools.permutations(pdf['circles'],2):
                if norm(dst_i['center']-dst_j['center']) < 1:
                    continue
                ratio = (src_i['radius']/dst_i['radius'] + src_j['radius']/dst_j['radius'])/2
                z = complex(*(src_j['center']-src_i['center']))/complex(*(dst_j['center']-dst_i['center']))
                a = z*ratio
                b = complex(*src_i['center'])-a*complex(*dst_i['center'])
                matrix = np.array([[a.real,-a.imag,b.real],[a.imag,a.real,b.imag]])
                trials.append((score(matrix),matrix))
    for source_edge in source_long:
        a,b = [g['points'][i] for i in source_edge['ends']]
        for c,d in target_long:
            for c,d in [(c,d),(d,c)]:
                matrix = similarity(a,b,c,d)
                s = score(matrix)
                trials.append((s,matrix))
    for src in g['circles']:
        for dst in pdf['circles']:
            p,q = src['center'],dst['center']
            angle = np.deg2rad(np.arange(0,360,15))
            for theta in angle:
                r = src['radius']*np.array([np.cos(theta),np.sin(theta)])
                matrix = similarity(p,p+r,q,q+r*dst['radius']/src['radius'])
                trials.append((score(matrix),matrix))
    if not trials:
        raise ValueError('no matching lines or circles')
    trials.sort(key=lambda item: item[0])
    best_score,matrix = trials[0]
    if best_score >= 1e9:
        raise ValueError('no matching lines or circles within 15 degrees')
    inverse = np.linalg.inv(np.vstack([matrix,[0,0,1]]))[:2]
    mapped = transform(target,matrix)
    forward = distances(source_dt,mapped,4*stroke)
    backward = distances(target_dt,transform(source,inverse)*2,4*stroke)
    return dict(matrix=matrix, inverse=inverse, score=best_score,
                forward_median=float(np.median(forward)), backward_median=float(np.median(backward)),
                forward_p95=float(np.percentile(forward,95)), backward_p95=float(np.percentile(backward,95)),
                source_dt=source_dt, target_dt=target_dt, source=source, target=target)


def geometry_vertices(pdf):
    result = []
    for a,b in pdf['lines']:
        for point in (a,b):
            if not any(norm(point-old)<.75 for old in result):
                result.append(point)
    return result


def relation_report(g, pdf, matrix, relations):
    if not pdf['labels']:
        return []
    vertices = geometry_vertices(pdf)
    names = g['names']
    indices = {}
    for i,name in enumerate(names):
        if len(name)!=1 or not vertices:
            continue
        expected = transform([g['points'][i]],matrix)[0]
        source_label = next((word for word in g['labels'] if word['point']==i),None)
        matching = [label for label in pdf['labels'] if label['base']==name]
        if matching and source_label is not None:
            label = min(matching,key=lambda l:norm(transform([l['center']],matrix)[0]-source_label['center']))
            anchor = label['center']
        elif matching:
            label = min(matching,key=lambda l:norm(l['center']-expected))
            anchor = label['center']
        else:
            anchor = expected
        distances_ = [norm(p-anchor) for p in vertices]
        k = int(np.argmin(distances_))
        indices[name] = dict(pdf=vertices[k], expected=expected, error=float(norm(vertices[k]-expected)))
    result = []
    for rel in relations:
        if any(k not in indices for k in [rel['mid'],*rel['ends']]):
            continue
        m,a,b = [indices[k]['pdf'] for k in [rel['mid'],*rel['ends']]]
        offset = norm(m-(a+b)/2)
        base = max(norm(a-b),1e-6)
        equal_ratio = norm(m-a)/max(norm(m-b),1e-6)
        result.append(dict(mid=rel['mid'],ends=rel['ends'],offset=float(offset),
                           relative_offset=float(offset/base), equal_ratio=float(equal_ratio),
                           passed=offset/base < .025 and abs(equal_ratio-1)<.025,
                           evidence=rel['evidence']))
    return result


def segment_report(g,pdf,matrix):
    inverse = np.linalg.inv(np.vstack([matrix,[0,0,1]]))[:2]
    target_mask = np.zeros((round(pdf['size'][1]*2),round(pdf['size'][0]*2)),np.uint8)
    for path in pdf['paths']:
        cv2.polylines(target_mask,[np.rint(path*2).astype(np.int32)],False,1,1)
    target_dt = cv2.distanceTransform(1-target_mask,cv2.DIST_L2,5)
    missing = []
    for i,edge in enumerate(g['lines']):
        a,b = [g['points'][j] for j in edge['ends']]
        points = sample_paths([np.array([a,b])])
        d = distances(target_dt,transform(points,inverse)*2,4*g['stroke'])
        if np.mean(d<g['stroke']) < .8:
            missing.append(dict(id=i,ends=[g['names'][j] for j in edge['ends']],dashed=edge['dashed'],coverage=float(np.mean(d<g['stroke']))))
    source_mask = np.zeros(g['size'][::-1],np.uint8)
    for path in source_paths(g):
        cv2.polylines(source_mask,[np.rint(path).astype(np.int32)],False,1,1)
    source_dt = cv2.distanceTransform(1-source_mask,cv2.DIST_L2,5)
    extra = []
    for i,(a,b) in enumerate(pdf['lines']):
        points = transform(sample_paths([np.array([a,b])]),matrix)
        d = distances(source_dt,points,4*g['stroke'])
        if np.mean(d<g['stroke']) < .8:
            extra.append(dict(id=i,coverage=float(np.mean(d<g['stroke']))))
    return missing,extra


def compare(g,pdf,relations):
    fit = align(g,pdf)
    matrix = fit['matrix']
    inverse = fit['inverse']
    missing,extra = segment_report(g,pdf,matrix)
    relation_results = relation_report(g,pdf,matrix,relations)
    rings = []
    for src in g['circles']:
        candidates = []
        for i,dst in enumerate(pdf['circles']):
            mapped = transform([dst['center']],matrix)[0]
            candidates.append((norm(mapped-src['center']),i))
        if candidates:
            error,k = min(candidates)
            dst = pdf['circles'][k]
            scale = np.sqrt(abs(np.linalg.det(matrix[:,:2])))
            rings.append(dict(center_error=float(error),radius_error=float(abs(dst['radius']*scale-src['radius'])),circle=k))
    labels = []
    for point,name in enumerate(g['names']):
        words = [word for word in g['labels'] if word['point']==point]
        if not words or len(name)!=1:
            continue
        word = min(words,key=lambda item:item['error'])
        candidates = [l for l in pdf['labels'] if l['base']==name]
        if candidates:
            expected = word['center']
            chosen = min(candidates,key=lambda l: norm(transform([l['center']],matrix)[0]-expected))
            actual = transform([chosen['center']],matrix)[0]
            error = norm(actual-expected)
            labels.append(dict(name=name,error=float(error),correction=expected-actual,
                               bbox=word['bbox'],passed=error<3*g['stroke']))
    errors = []
    for item in missing:
        errors.append(f"missing segment {item['ends']} (coverage {item['coverage']:.1%})")
    for item in extra:
        errors.append(f"unexpected segment {item['id']} (coverage {item['coverage']:.1%})")
    for i,item in enumerate(rings):
        if item['center_error'] > .5*g['stroke'] or item['radius_error'] > .01*max(1,g['circles'][i]['radius']):
            errors.append(f"circle center {item['center_error']:.2f}px, radius {item['radius_error']:.2f}px")
    if len(pdf['circles']) < len(g['circles']):
        errors.append(f"missing {len(g['circles'])-len(pdf['circles'])} circle(s)")
    for item in labels:
        if not item['passed']:
            errors.append(f"label {item['name']} error {item['error']:.2f}px")
    for item in relation_results:
        if not item['passed']:
            errors.append(f"midpoint {item['mid']} of {item['ends']} residual {item['relative_offset']:.1%}")
    return dict(score=fit['score'],matrix=matrix.tolist(),inverse=inverse.tolist(),
                forward_median=fit['forward_median'],backward_median=fit['backward_median'],
                forward_p95=fit['forward_p95'],backward_p95=fit['backward_p95'],
                missing=missing,extra=extra,circles=rings,labels=labels,relations=relation_results,
                constraints_not_checked=len(relations) if not pdf['labels'] else 0,
                errors=errors, passed=not errors and bool(g['lines'] or g['circles']))
