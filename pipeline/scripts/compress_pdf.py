#!/usr/bin/env python3
import os
import subprocess
import sys
from pathlib import Path

GS_ARGS = [
    "gs", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.5", "-dNOPAUSE", "-dQUIET", "-dBATCH",
    "-dAutoRotatePages=/None",
    "-dDownsampleGrayImages=true", "-dGrayImageResolution=150", "-dGrayImageDownsampleType=/Bicubic",
    "-dAutoFilterGrayImages=false", "-dGrayImageFilter=/DCTEncode", "-dJPEGQ=85",
    "-dDownsampleColorImages=true", "-dColorImageResolution=150", "-dColorImageDownsampleType=/Bicubic",
    "-dAutoFilterColorImages=false", "-dColorImageFilter=/DCTEncode",
    "-dDownsampleMonoImages=true", "-dMonoImageResolution=300",
    "-dColorConversionStrategy=/LeaveColorUnchanged",
]


def compress_file(path: Path) -> bool:
    src = path.resolve()
    tmp = src.with_suffix(".gs_tmp.pdf")
    cmd = GS_ARGS + [f"-sOutputFile={tmp}", str(src)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        if tmp.exists():
            tmp.unlink()
        return False
    if tmp.stat().st_size < src.stat().st_size * 0.92:
        os.replace(tmp, src)
        return True
    tmp.unlink()
    return False


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        p = Path(arg)
        before = p.stat().st_size
        ok = compress_file(p)
        after = p.stat().st_size
        print(f"{'COMPRESSED' if ok else 'KEPT'} {p.name}: {before/1e6:.1f}MB -> {after/1e6:.1f}MB")
