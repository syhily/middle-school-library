from functools import lru_cache
from string import ascii_uppercase

import cv2
import numpy as np
import pymupdf


def norm(p):
    return float(np.linalg.norm(p))


def intervals(mask):
    edges = np.flatnonzero(np.diff(np.r_[0, mask, 0]))
    return edges.reshape(-1, 2)


def circles(ink, stroke):
    size = min(ink.shape)
    small = min(1, 700 / size)
    image = cv2.resize(ink, None, fx=small, fy=small, interpolation=cv2.INTER_AREA)
    peaks = cv2.HoughCircles(cv2.GaussianBlur(image, (5, 5), 1.5), cv2.HOUGH_GRADIENT,
                             1, max(10, size * small * .06), param1=100, param2=36,
                             minRadius=max(5, int(size * small * .08)), maxRadius=int(size * small * .55))
    if peaks is None:
        return []
    angles = np.deg2rad(np.arange(360))
    rays = np.stack([np.cos(angles), np.sin(angles)], axis=1)
    result = []
    for x, y, r in peaks.reshape(-1, 3)[:30] / small:
        center = np.array([x, y])
        for _ in range(2):
            radii = np.arange(r - 2 * stroke, r + 2 * stroke + 1)
            grid = np.rint(center + radii[:, None, None] * rays).astype(np.int32)
            hit = cv2.remap(ink, grid.astype(np.float32), None, cv2.INTER_NEAREST) > 0
            lo, hi = hit.argmax(0), len(hit) - 1 - hit[::-1].argmax(0)
            ok = (hi - lo >= .2 * stroke) & (hi - lo < 2.3 * stroke)
            if ok.sum() < 215:
                break
            pts = center + ((radii[hi] + radii[lo]) / 2)[ok, None] * rays[ok]
            a, b, c = np.linalg.lstsq(np.c_[2 * pts, np.ones(len(pts))], (pts ** 2).sum(1), rcond=None)[0]
            center = np.array([a, b])
            r = np.sqrt(max(0, c + a*a + b*b))
            error = np.abs(np.linalg.norm(pts - center, axis=1) - r)
        else:
            if np.percentile(error, 80) <= .55 * stroke and r > 3 * stroke:
                result.append(dict(center=center, radius=float(r), coverage=float(ok.mean()), mad=float(np.median(error))))
    return result


def supports(ink, stroke):
    size = max(ink.shape)
    length = max(12, int(size * .14))
    found = cv2.HoughLinesP(ink, 1, np.pi / 720, max(15, length // 2),
                            minLineLength=length, maxLineGap=int(max(2.8 * stroke, size * .032)))
    if found is None:
        return []
    pixels = np.argwhere(ink)[:, ::-1].astype(np.float32)
    lines = []
    for a, b in sorted(found.reshape(-1, 2, 2)[:600], key=lambda ab: -norm(ab[0]-ab[1])):
        v = (b - a) / norm(b - a)
        mid = (a + b) / 2
        if any(abs(v @ u) > .997 and abs((mid - p) @ [-u[1], u[0]]) < 1.6 * stroke for p, u, *_ in lines):
            continue
        p = mid
        for width in (1.6, 1.15, .92):
            d = (pixels[:, 0] - p[0]) * v[1] - (pixels[:, 1] - p[1]) * v[0]
            pts = pixels[abs(d) < width * stroke]
            if len(pts) < length:
                break
            vx, vy, x, y = cv2.fitLine(pts, cv2.DIST_HUBER, 0, .01, .001).ravel()
            v, p = np.array([vx, vy], float), np.array([x, y], float)
        else:
            t = np.round((pts - p) @ v).astype(int)
            counts = np.bincount(t - t.min())
            dark = counts >= max(1, .22 * stroke)
            spans = intervals(dark)
            for group in np.split(spans, np.where(spans[1:, 0] - spans[:-1, 1] > max(3*stroke, size*.037))[0]+1):
                if not len(group):
                    continue
                i, j = group[0, 0], group[-1, 1]
                if j - i < length or dark[i:j].mean() < (.83 if j-i < size*.42 else .46) or np.mean(counts[i:j]) < .29 * stroke:
                    continue
                if any(abs(v @ u) > .998 and abs((p + v*((i+j)/2+t.min()) - q) @ [-u[1], u[0]]) < stroke
                       and abs((p + v*((i+j)/2+t.min()) - q) @ u) < n/2 for q, u, n, _ in lines):
                    continue
                lines.append((p + v*((i+j-1)/2+t.min()), v, int(j-i), dark[i:j]))
        if len(lines) >= 60:
            break
    return lines


def is_dashed(dark, stroke):
    gaps = intervals(~dark)
    return sum(b - a >= max(2, .38 * stroke) for a, b in gaps) >= 2 and dark.mean() < .91


def network(lines, stroke, rings):
    cuts = [[] for _ in lines]
    for i, (p, u, n, _) in enumerate(lines):
        for j, (q, v, m, _) in enumerate(lines[:i]):
            if abs(u @ v) > .985:
                continue
            t, s = np.linalg.solve(np.stack([u, -v], axis=1), q - p)
            if abs(t) < n/2 + 2*stroke and abs(s) < m/2 + 2*stroke:
                cuts[i].append(t)
                cuts[j].append(s)
    points, edges, crossings = [], [], []

    def vertex(xy):
        for i, point in enumerate(points):
            if norm(point - xy) < 1.65 * stroke:
                return i
        points.append(xy)
        return len(points)-1

    for (p, v, n, dark), ts in zip(lines, cuts):
        bounds = [-n/2, n/2]
        for k in (0, 1):
            near = sorted(ts, key=lambda t: abs(t - bounds[k]))
            if near and abs(near[0] - bounds[k]) <= min(n*.23, 7*stroke):
                bounds[k] = near[0]
        for ring in rings:
            offset = ring['center'] - p
            along = offset @ v
            square = ring['radius']**2 - norm(offset - along*v)**2
            if square > 0:
                chord = along + np.array([-1, 1])*np.sqrt(square)
                if max(abs(chord - bounds)) < min(.15*n, 10*stroke):
                    bounds = chord
                    break
        inner = sorted(t for t in ts if bounds[0]+stroke < t < bounds[1]-stroke)
        breaks = [bounds[0]]
        for t in inner:
            left, right = np.split(dark, [int(t+n/2)])
            if is_dashed(left, stroke) != is_dashed(right, stroke):
                breaks.append(t)
            else:
                crossings.append(p + t*v)
        breaks.append(bounds[1])
        for a, b in zip(breaks, breaks[1:]):
            if b - a < 1.7 * stroke:
                continue
            i, j = vertex(p + a*v), vertex(p + b*v)
            segment = dark[max(0, round(a+n/2)):round(b+n/2)]
            edges.append(dict(ends=[i,j], dashed=bool(is_dashed(segment, stroke)), coverage=float(segment.mean())))
    return points, edges, crossings


def glyph(image):
    x, y, w, h = cv2.boundingRect(image)
    return cv2.resize(image[y:y+h, x:x+w], (28, 32), interpolation=cv2.INTER_AREA).astype(float)/255


@lru_cache(maxsize=1)
def alphabet():
    samples = []
    with pymupdf.open() as doc:
        page = doc.new_page(width=80, height=80)
        for font in ('tiit', 'tibi', 'tiro'):
            for letter in ascii_uppercase:
                page.clean_contents()
                page.insert_text((10, 58), letter, fontsize=50, fontname=font)
                pix = page.get_pixmap(colorspace=pymupdf.csGRAY)
                samples.append(glyph(255-np.frombuffer(pix.samples, np.uint8).reshape(80, 80)))
                doc.update_stream(page.get_contents()[-1], b'')
    return np.array(samples)


def labels(ink, points, edges, rings, stroke):
    rest = ink.copy()
    for edge in edges:
        a, b = (tuple(np.rint(points[k]).astype(int)) for k in edge['ends'])
        cv2.line(rest, a, b, 0, int(1.35*stroke))
    for ring in rings:
        cv2.circle(rest, tuple(np.rint(ring['center']).astype(int)), round(ring['radius']), 0, int(1.6*stroke))
    _, ids, stats, _ = cv2.connectedComponentsWithStats(rest)
    result = []
    for index, (x, y, w, h, area) in enumerate(stats[1:], 1):
        if not (1.65*stroke < h < max(ink.shape)*.16 and .24*h < w < 1.8*h and area > stroke**2):
            continue
        sample = glyph((ids[y:y+h,x:x+w] == index).astype('uint8')*255)
        errors = abs(alphabet() - sample).mean((1,2)).reshape(-1,26).min(0)
        k = int(errors.argmin())
        center = np.array([x+w/2, y+h/2])
        distances = [norm(p-center) for p in points]
        near = int(np.argmin(distances)) if distances and min(distances) < 2.2*h else None
        result.append(dict(text=ascii_uppercase[k], error=float(errors[k]), center=center, point=near,
                           bbox=[int(t) for t in (x,y,w,h)]))
    return sorted(result, key=lambda item: item['error'])


def detect(image):
    _, ink = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    dt = cv2.distanceTransform(ink, cv2.DIST_L2, 5)
    maxima = dt[(dt >= cv2.dilate(dt, np.ones((3,3), np.uint8))) & (dt > 0)]
    stroke = float(np.clip(2*np.median(maxima)-1, 2, max(2, max(image.shape)*.023))) if len(maxima) else 2.
    rings = circles(ink, stroke)
    linear = ink.copy()
    for ring in rings:
        cv2.circle(linear, tuple(np.rint(ring['center']).astype(int)), round(ring['radius']), 0, int(1.4*stroke))
    points, edges, crossings = network(supports(linear, stroke), stroke, rings)
    words = labels(ink, points, edges, rings, stroke)
    names = {}
    for word in words:
        if word['point'] is not None and word['error'] < .31 and word['text'] not in names.values():
            names.setdefault(word['point'], word['text'])
    return dict(size=list(image.shape[::-1]), stroke=stroke, points=points, lines=edges, circles=rings,
                crossings=crossings, labels=words, names=[names.get(i, f'V{i}') for i in range(len(points))])
