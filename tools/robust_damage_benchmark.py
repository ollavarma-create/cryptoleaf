#!/usr/bin/env python3
"""Black-box spatial damage benchmark for Cryptoleaf's robust message API.
Save in tools/ and run from the repository root. No source images are modified.
"""
from __future__ import annotations

import argparse
import csv
import getpass
import hashlib
import json
import math
import platform
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np
import PIL
from PIL import Image

try:
    from skimage.metrics import structural_similarity
except ImportError:
    structural_similarity = None


def load_rgb(path):
    with Image.open(path) as image:
        return np.array(image.convert('RGB'))


def mask_for(shape, mode, fraction, seed, block_size):
    """Return a boolean mask; random modes are nested for a fixed seed."""
    h, w = shape
    n = round(h * w * fraction)
    mask = np.zeros((h, w), dtype=bool)
    if n == 0:
        return mask
    if n == h * w:
        mask[:] = True
        return mask
    if mode == 'center':
        # Preserve image aspect ratio approximately; report actual area.
        bh = max(1, round(h * math.sqrt(fraction)))
        bw = max(1, round(w * math.sqrt(fraction)))
        y, x = (h - bh) // 2, (w - bw) // 2
        mask[y:y+bh, x:x+bw] = True
    elif mode == 'pixels':
        rng = np.random.default_rng(seed)
        mask.ravel()[rng.permutation(h * w)[:n]] = True
    elif mode == 'blocks':
        rng = np.random.default_rng(seed)
        tiles = [(y, x) for y in range(0, h, block_size)
                 for x in range(0, w, block_size)]
        remaining = n
        for i in rng.permutation(len(tiles)):
            y, x = tiles[i]
            tile = mask[y:y+block_size, x:x+block_size]
            take = min(remaining, tile.size)
            if take == tile.size:
                tile[:] = True
            else:
                # A row-major partial final tile gives exact pixel coverage.
                rows, cols = divmod(take, tile.shape[1])
                tile[:rows, :] = True
                if cols:
                    tile[rows, :cols] = True
            remaining -= take
            if remaining == 0:
                break
    else:
        raise ValueError(f'Unknown mask mode: {mode}')
    return mask


def metrics(ref, image):
    if ref.shape != image.shape:
        return dict(psnr_db=None, ssim=None, mae_rgb=None,
                    changed_gt20_pct=None, changed_gt50_pct=None,
                    changed_gt100_pct=None)
    delta = ref.astype(np.float64) - image.astype(np.float64)
    absolute = np.abs(delta)
    mse = float(np.mean(delta**2))
    peak = absolute.max(axis=2)
    return dict(psnr_db=10*math.log10(255**2/mse) if mse else 'inf',
                ssim=float(structural_similarity(ref, image, data_range=255,
                           channel_axis=2)) if structural_similarity else None,
                mae_rgb=float(absolute.mean()),
                **{f'changed_gt{t}_pct': float(100*np.mean(peak > t))
                   for t in (20, 50, 100)})


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args):
    try:
        return subprocess.check_output(['git', '-C', str(repo), *args],
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def parse_levels(value):
    try:
        levels = sorted(set(float(v) for v in value.split(',')))
        if not levels or not all(math.isfinite(v) and 0 <= v <= 100 for v in levels):
            raise ValueError
        return levels
    except ValueError as exc:
        raise argparse.ArgumentTypeError('Use comma-separated percentages from 0 to 100') from exc


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path(__file__).resolve().parent.parent)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True, help='New output directory; must not exist')
    p.add_argument('--manual-dir', type=Path, help='Also compare existing JPEGs in this directory')
    p.add_argument('--expected-sha256', help='Expected plaintext SHA-256')
    p.add_argument('--modes', nargs='+', choices=['center','blocks','pixels'], default=['center','blocks','pixels'])
    p.add_argument('--levels', type=parse_levels, default=parse_levels('0,5,10,15,20,25,30,40,50,60'))
    p.add_argument('--trials', type=int, default=5, help='Trials per random mode and nonzero level')
    p.add_argument('--seed', type=int, default=20261209)
    p.add_argument('--block-size', type=int, default=32, help='Random tile size in pixels')
    p.add_argument('--fill', type=int, default=0, help='Gray value for masked pixels (0–255)')
    p.add_argument('--keep-images', action='store_true')
    a = p.parse_args()
    if a.trials < 1 or a.seed < 0 or a.block_size < 1 or not 0 <= a.fill <= 255:
        p.error('Invalid trials, seed, block size or fill value')
    a.repo = a.repo.resolve()
    a.source = a.source.resolve()
    if not a.source.is_file() or not (a.repo/'src'/'robust_service.py').is_file():
        p.error('Source image or repo/src/robust_service.py not found')
    if a.out.exists():
        p.error('Output directory already exists; choose a fresh path')
    if a.manual_dir and not a.manual_dir.is_dir():
        p.error('Manual directory not found')
    sys.path.insert(0, str(a.repo))
    from src.robust_service import decode_message
    password = getpass.getpass('Robust test password: ')
    reference = decode_message(a.source, password)
    ref_hash = sha256(reference)
    if a.expected_sha256 and ref_hash != a.expected_sha256.lower():
        p.error('Reference plaintext hash mismatch')
    ref = load_rgb(a.source)
    a.out.mkdir(parents=True, exist_ok=False)
    if a.keep_images:
        (a.out/'images').mkdir()
    manifest = dict(commit=git(a.repo,'rev-parse','HEAD'),
                    tracked_worktree_status=git(a.repo,'status','--porcelain','--untracked-files=no'),
                    python=platform.python_version(), numpy=np.__version__, pillow=PIL.__version__,
                    source=str(a.source), source_sha256=sha256(a.source.read_bytes()),
                    plaintext_bytes=len(reference), plaintext_sha256=ref_hash,
                    width=ref.shape[1], height=ref.shape[0], modes=a.modes,
                    levels=a.levels, trials=a.trials, seed=a.seed, block_size=a.block_size,
                    fill=a.fill, synthetic_format='PNG', ssim_available=structural_similarity is not None)
    (a.out/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
    print(f'Reference: {len(reference)} bytes, SHA256={ref_hash}', flush=True)
    if structural_similarity is None:
        print('Note: scikit-image unavailable; SSIM omitted.', flush=True)
    fields = ['mode','file','requested_pct','masked_pct','seed','status','seconds',
              'error_type','error','psnr_db','ssim','mae_rgb','changed_gt20_pct',
              'changed_gt50_pct','changed_gt100_pct']
    groups = defaultdict(list)
    with (a.out/'metrics.csv').open('w', newline='') as f, tempfile.TemporaryDirectory() as temp:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader(); f.flush()
        def measure(path, name, mode, requested=None, masked=None, seed=None):
            image = load_rgb(path)
            t = perf_counter()
            error_type = error = ''
            try:
                message = decode_message(path, password)
                status = 'PASS' if message == reference else 'MISMATCH'
            except Exception as exc:
                status = 'FAIL'
                error_type = type(exc).__name__
                error = str(exc)
            seconds = perf_counter()-t
            row = dict(mode=mode,file=name,requested_pct=requested,masked_pct=masked,
                       seed=seed,status=status,seconds=seconds,error_type=error_type,error=error,
                       **metrics(ref,image))
            writer.writerow(row); f.flush()
            groups[(mode,requested)].append(row)
            print(f'{status:8} {seconds:8.3f}s  {name}', flush=True)
            return status
        measure(a.source,a.source.name,'reference-jpeg')
        if a.manual_dir:
            for path in sorted(a.manual_dir.iterdir()):
                if path.is_file() and path.suffix.lower() in ('.jpg','.jpeg') and path.resolve()!=a.source:
                    measure(path,path.name,'manual')
        def synthetic(mode, level, seed=None):
            mask = mask_for(ref.shape[:2], mode, level/100, seed, a.block_size)
            changed = ref.copy(); changed[mask] = a.fill
            name = f'{mode}_{level:g}pct' + (f'_seed{seed}' if seed is not None else '') + '.png'
            path = (a.out/'images'/name) if a.keep_images else Path(temp)/name
            Image.fromarray(changed).save(path, format='PNG')
            status = measure(path,name,mode,level,100*float(mask.mean()),seed)
            if not a.keep_images:
                path.unlink()
            return status
        # Always verify the PNG round trip, even if 0 is not requested.
        if synthetic('center',0) != 'PASS':
            raise SystemExit('PNG control failed; aborting synthetic experiments. See metrics.csv.')
        for mode in dict.fromkeys(a.modes):
            for level in a.levels:
                if level == 0:
                    continue
                seeds = [None] if mode == 'center' else range(a.seed,a.seed+a.trials)
                for seed in seeds:
                    synthetic(mode,level,seed)
    summary=[]
    for (mode,level), rows in groups.items():
        passed=sum(r['status']=='PASS' for r in rows)
        summary.append(dict(mode=mode,requested_pct=level,n=len(rows),passed=passed,
                            failed=sum(r['status']=='FAIL' for r in rows),
                            mismatched=sum(r['status']=='MISMATCH' for r in rows),
                            pass_pct=100*passed/len(rows),
                            mean_seconds=sum(r['seconds'] for r in rows)/len(rows)))
    (a.out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    with (a.out/'summary.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(summary[0])); writer.writeheader(); writer.writerows(summary)
    print(f'Output: {a.out}',flush=True)


if __name__ == '__main__':
    main()
