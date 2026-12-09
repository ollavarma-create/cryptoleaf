#!/usr/bin/env python3
"""Cryptoleaf v0.3 Test D: paired 4x4 grid-phase damage study.
Place alongside robust_damage_benchmark.py in tools/. Run from the repo root.
Shift only the mask, using periodic wrap to preserve exact area and pairing.
"""
from __future__ import annotations

import argparse
import csv
import getpass
import json
import math
import platform
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from time import perf_counter

import numpy as np
import PIL
from PIL import Image

from robust_damage_benchmark import (git, load_rgb, mask_for, metrics, parse_levels,
                                     sha256, structural_similarity)

BASE_COMMIT = '35cbdb775a17359c8042df822f013f13d6931d71'
SOURCE_HASH = 'fc4a4003bfa9f7d4897c4a32f7e8c25bfbce77ab3da444fb88079b4bd084f4c6'
MESSAGE_HASH = '636f08e92468d067a04ec7330bd495ed06197dd542467475039b30c68ed8f5dd'


def parse_offsets(value):
    try:
        pairs = list(dict.fromkeys(tuple(map(int, x.split(':'))) for x in value.split(',')))
        if not pairs or any(len(x) != 2 or not all(0 <= z < 4 for z in x) for x in pairs):
            raise ValueError
        if (0, 0) not in pairs:
            raise ValueError
        return [(0, 0)] + [x for x in pairs if x != (0, 0)]
    except ValueError as exc:
        raise argparse.ArgumentTypeError('Use dx:dy pairs from 0 to 3, including 0:0') from exc


def shifted(mask, dx, dy):
    return np.roll(mask, shift=(dy, dx), axis=(0, 1))


def exposure(mask):
    """Geometric coverage of original aligned 4x4 cells, not decoder errors."""
    h, w = mask.shape
    counts = mask.reshape(h//4, 4, w//4, 4).sum(axis=(1, 3))
    hist = np.bincount(counts.ravel().astype(int), minlength=17)
    total = counts.size
    return dict(ll2_touched_pct=100*(total-int(hist[0]))/total,
                ll2_full_pct=100*int(hist[16])/total,
                ll2_partial_pct=100*int(hist[1:16].sum())/total,
                **{f'll2_cells_{i:02d}': int(n) for i, n in enumerate(hist)})


def wilson(k, n):
    z = 1.959963984540054
    p = k/n
    center = (p+z*z/(2*n))/(1+z*z/n)
    half = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return max(0, 100*(center-half)), min(100, 100*(center+half))


def write_csv(path, rows):
    if rows:
        with path.open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader(); writer.writerows(rows)


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def compare_c4(path, rows):
    """Compare zero-phase trials with the actual prior C4 metrics, by seed and level."""
    with path.open(newline='', encoding='utf-8') as f:
        prior = {(float(r['requested_pct']), int(r['seed'])): r
                 for r in csv.DictReader(f) if r['mode']=='blocks'}
    result = []
    for r in rows:
        if (r['dx'], r['dy']) != (0, 0):
            continue
        old = prior.get((r['requested_pct'], r['seed']))
        if old is None:
            continue
        checks = {'status_equal': old['status']==r['status']}
        for field in ('masked_pct','psnr_db','ssim','mae_rgb','changed_gt20_pct','changed_gt50_pct','changed_gt100_pct'):
            a, b = old.get(field), r.get(field)
            if a not in (None, '') and b is not None:
                checks[field+'_equal'] = math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-9)
            else:
                checks[field+'_equal'] = None
        result.append(dict(requested_pct=r['requested_pct'],seed=r['seed'],**checks))
    return result


def make_plots(out, summary, levels, offsets, examples, ref):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    lookup = {(r['requested_pct'],r['dx'],r['dy']):r for r in summary}
    for field, title, cmap, filename in (
        ('pass_pct','Message recovery (%)','viridis','recovery_by_phase'),
        ('mean_ll2_touched_pct','LL2 cells touched (%)','magma','ll2_exposure_by_phase')):
        fig, axes = plt.subplots(1,len(levels),figsize=(3.8*len(levels),4.3),squeeze=False,layout='constrained')
        for ax, level in zip(axes[0],levels):
            data = np.full((4,4),np.nan)
            for dx,dy in offsets:
                data[dy,dx]=lookup[level,dx,dy][field]
            im=ax.imshow(np.ma.masked_invalid(data),cmap=cmap,norm=Normalize(0,100),origin='upper')
            for dx,dy in offsets:
                v=data[dy,dx]
                color='white' if sum(im.cmap(im.norm(v))[:3])/3 < .52 else 'black'
                label=f'{v:.1f}' if field!='pass_pct' else f"{v:.1f}\n{lookup[level,dx,dy]['passed']}/{lookup[level,dx,dy]['n']}"
                ax.text(dx,dy,label,ha='center',va='center',color=color,fontsize=9)
            ax.set(xticks=range(4),yticks=range(4),xlabel='Horizontal shift dx (px)',ylabel='Vertical shift dy (px)',title=f'{level:g}% masked')
        fig.colorbar(im,ax=axes.ravel().tolist(),shrink=.75,label=title)
        fig.suptitle(title+' — Cryptoleaf Test D')
        for suffix in ('png','svg'):
            fig.savefig(out/f'{filename}.{suffix}',dpi=180)
        plt.close(fig)
    # Illustrate the actual mask geometry, in a fixed source-image crop.
    shown=[x for x in [(0,0),(1,0),(2,0),(1,1),(2,2),(3,3)] if x in examples]
    if shown:
        # Fixed, grid-aligned crop, so the overlaid grid is the original LL2 grid.
        base=examples[(0,0)]; h,w=base.shape
        size=min(48,h,w); size-=size%4
        # Choose the grid-aligned crop with most masked pixels, from the baseline only.
        # This is explicitly illustrative, not a random sample or outcome selection.
        choices=[(int(base[y:y+size,x:x+size].sum()),y,x) for y in range(0,h-size+1,size) for x in range(0,w-size+1,size)]
        _,y,x=max(choices)
        fig,axes=plt.subplots(1,len(shown),figsize=(2.7*len(shown),3.3),squeeze=False,layout='constrained')
        for ax,(dx,dy) in zip(axes[0],shown):
            ax.imshow(examples[dx,dy][y:y+size,x:x+size],cmap='gray_r',vmin=0,vmax=1,interpolation='nearest')
            ax.set_xticks(np.arange(-.5,size,4),minor=True); ax.set_yticks(np.arange(-.5,size,4),minor=True)
            ax.grid(which='minor',color='#d97706',linewidth=.5)
            ax.tick_params(which='both',bottom=False,left=False,labelbottom=False,labelleft=False)
            ax.set_title(f'dx={dx}, dy={dy}')
        fig.suptitle('Same damage mask, different grid phase — black = masked; orange = LL2 grid')
        for suffix in ('png','svg'):
            fig.savefig(out/f'mask_phase_examples.{suffix}',dpi=180)
        plt.close(fig)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path(__file__).resolve().parent.parent)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True,help='New directory')
    p.add_argument('--levels',type=parse_levels,default=parse_levels('5,10,15'))
    p.add_argument('--trials',type=int,default=30)
    p.add_argument('--seed',type=int,default=20261209)
    p.add_argument('--offsets',type=parse_offsets,default=parse_offsets(','.join(f'{x}:{y}' for y in range(4) for x in range(4))))
    p.add_argument('--fill',type=int,default=0)
    p.add_argument('--expected-commit',default=BASE_COMMIT)
    p.add_argument('--expected-source-sha256',default=SOURCE_HASH)
    p.add_argument('--expected-sha256',default=MESSAGE_HASH)
    p.add_argument('--c4-metrics',type=Path,help='Prior C4 metrics.csv, for baseline cross-check')
    p.add_argument('--keep-examples',action='store_true',help='Keep damaged example PNGs (first seed only)')
    p.add_argument('--no-plots',action='store_true')
    a=p.parse_args()
    if a.trials<1 or a.seed<0 or not 0<=a.fill<=255 or any(v<=0 or v>=100 for v in a.levels):
        p.error('Require positive trial count, nonnegative seed, fill 0–255 and levels strictly between 0 and 100')
    a.repo=a.repo.resolve(); a.source=a.source.resolve(); a.out=a.out.resolve()
    if not a.source.is_file() or not (a.repo/'src'/'robust_service.py').is_file():
        p.error('Source or Cryptoleaf repository not found')
    if a.out.exists(): p.error('Output directory already exists')
    if a.c4_metrics and not a.c4_metrics.is_file(): p.error('C4 metrics not found')
    commit=git(a.repo,'rev-parse','HEAD'); status=git(a.repo,'status','--porcelain','--untracked-files=no')
    if commit!=a.expected_commit or status!='': p.error(f'Expected clean tracked checkout at {a.expected_commit}; got {commit}, status={status!r}')
    source_hash=sha256(a.source.read_bytes())
    if source_hash!=a.expected_source_sha256.lower(): p.error('Source SHA-256 mismatch')
    if not a.no_plots:
        try: import matplotlib
        except ImportError: p.error('Install matplotlib, or pass --no-plots')
    sys.path.insert(0,str(a.repo))
    from src.robust_service import decode_message
    password=getpass.getpass('Robust test password: ')
    t=perf_counter(); reference=decode_message(a.source,password); reference_time=perf_counter()-t
    if sha256(reference)!=a.expected_sha256.lower(): p.error('Plaintext SHA-256 mismatch')
    ref=load_rgb(a.source); h,w=ref.shape[:2]
    if h%4 or w%4: p.error('Image dimensions must be divisible by 4 for exact phase pairing')
    a.out.mkdir(parents=True,exist_ok=False)
    if a.keep_examples: (a.out/'examples').mkdir()
    import robust_damage_benchmark as helper
    manifest=dict(study='D: LL2 grid alignment',commit=commit,tracked_worktree_status=status,
        python=platform.python_version(),numpy=np.__version__,pillow=PIL.__version__,
        source=a.source.name,source_sha256=source_hash,plaintext_bytes=len(reference),plaintext_sha256=sha256(reference),
        width=w,height=h,block_size=4,levels=a.levels,trials=a.trials,seed=a.seed,fill=a.fill,
        offsets=[dict(dx=x,dy=y) for x,y in a.offsets],mask_method='C4 mask_for + np.roll; periodic wrap; paired by seed and level',
        synthetic_format='PNG',ssim_available=structural_similarity is not None,
        script_sha256=sha256(Path(__file__).read_bytes()),helper_sha256=sha256(Path(helper.__file__).read_bytes()),
        c4_metrics_sha256=sha256(a.c4_metrics.read_bytes()) if a.c4_metrics else None,
        examples_seed=a.seed,planned_damage_trials=len(a.levels)*a.trials*len(a.offsets),complete=False)
    if not a.no_plots: manifest['matplotlib']=matplotlib.__version__
    if structural_similarity is not None:
        import skimage
        manifest['scikit_image']=skimage.__version__
    write_json(a.out/'manifest.json',manifest)
    rows=[]; examples={}; groups=defaultdict(list); controls=[]
    with tempfile.TemporaryDirectory() as temp, (a.out/'metrics.csv').open('w',newline='',encoding='utf-8') as f:
        path=Path(temp)/'test.png'
        def decode(path):
            start=perf_counter()
            try:
                msg=decode_message(path,password)
                result=('PASS' if msg==reference else 'MISMATCH','','')
            except Exception as exc:
                result=('FAIL' if type(exc).__name__=='MessageNotFoundError' else 'ERROR',type(exc).__name__,str(exc))
            return (*result,perf_counter()-start)
        controls.append(dict(mode='reference-jpeg',status='PASS',seconds=reference_time))
        Image.fromarray(ref).save(path,format='PNG')
        outcome,typ,err,seconds=decode(path)
        controls.append(dict(mode='png-roundtrip',status=outcome,error_type=typ,error=err,seconds=seconds))
        write_json(a.out/'controls.json',controls)
        if outcome!='PASS': raise SystemExit('PNG control failed; aborting')
        writer=None
        total=manifest['planned_damage_trials']
        example_level=min(a.levels,key=lambda v:abs(v-10))
        for level in a.levels:
            for seed in range(a.seed,a.seed+a.trials):
                base=mask_for((h,w),'blocks',level/100,seed,4)
                expected_count=round(h*w*level/100)
                if int(base.sum())!=expected_count: raise RuntimeError('Baseline mask coverage mismatch')
                for dx,dy in a.offsets:
                    mask=shifted(base,dx,dy)
                    if int(mask.sum())!=expected_count: raise RuntimeError('Shift changed mask area')
                    changed=ref.copy(); changed[mask]=a.fill
                    Image.fromarray(changed).save(path,format='PNG')
                    outcome,typ,err,seconds=decode(path)
                    row=dict(mode='grid-alignment',requested_pct=level,masked_pct=100*expected_count/(h*w),seed=seed,dx=dx,dy=dy,
                        status=outcome,seconds=seconds,error_type=typ,error=err,mask_sha256=sha256(np.packbits(mask).tobytes()),
                        **exposure(mask),**metrics(ref,changed))
                    if writer is None:
                        writer=csv.DictWriter(f,fieldnames=list(row)); writer.writeheader()
                    writer.writerow(row); f.flush(); rows.append(row); groups[level,dx,dy].append(row)
                    if seed==a.seed and level==example_level: examples[dx,dy]=mask.copy()
                    if a.keep_examples and seed==a.seed:
                        name=f'level{level:g}_dx{dx}_dy{dy}_seed{seed}'
                        Image.fromarray(changed).save(a.out/'examples'/f'{name}.png')
                        Image.fromarray(mask.astype(np.uint8)*255).save(a.out/'examples'/f'{name}_mask.png')
                    print(f'[{len(rows)}/{total}] {level:g}% seed={seed} dx={dx} dy={dy}: {outcome} {seconds:.3f}s',flush=True)
                    if outcome in ('ERROR','MISMATCH'):
                        raise SystemExit('Unexpected decoder error or wrong plaintext; stopped. See metrics.csv and incomplete manifest.')
    summary=[]; paired=[]
    for (level,dx,dy), group in groups.items():
        n=len(group); k=sum(r['status']=='PASS' for r in group); lo,hi=wilson(k,n)
        summary.append(dict(requested_pct=level,dx=dx,dy=dy,n=n,passed=k,failed=n-k,mismatched=0,pass_pct=100*k/n,
            wilson95_low_pct=lo,wilson95_high_pct=hi,mean_seconds=mean(r['seconds'] for r in group),median_seconds=median(r['seconds'] for r in group),
            **{f'mean_{field}':mean(float(r[field]) for r in group if r[field] is not None) if any(r[field] is not None for r in group) else None
               for field in ('ll2_touched_pct','ll2_full_pct','ll2_partial_pct','psnr_db','ssim','mae_rgb')}))
        baseline={r['seed']:r['status']=='PASS' for r in groups[level,0,0]}
        counts=[0,0,0,0]
        for r in group:
            b=baseline[r['seed']]; s=r['status']=='PASS'; counts[2*int(b)+int(s)]+=1
        ff,fp,pf,pp=counts; discordant=fp+pf
        # Exact two-sided McNemar/binomial test, exploratory, unadjusted.
        pv=min(1.,2*sum(math.comb(discordant,i) for i in range(min(fp,pf)+1))/2**discordant) if discordant else 1.
        paired.append(dict(requested_pct=level,dx=dx,dy=dy,n=n,both_pass=pp,both_fail=ff,baseline_pass_shift_fail=pf,
                           baseline_fail_shift_pass=fp,delta_pass_percentage_points=100*(fp-pf)/n,mcnemar_exact_p_unadjusted=pv))
    write_csv(a.out/'summary.csv',summary); write_json(a.out/'summary.json',summary)
    write_csv(a.out/'paired_vs_aligned.csv',paired)
    if a.c4_metrics:
        checks=compare_c4(a.c4_metrics,rows); write_csv(a.out/'c4_baseline_comparison.csv',checks)
        expected=len(a.levels)*a.trials
        manifest['c4_comparison']=dict(matched_trials=len(checks),expected_trials=expected,
            differing_trials=sum(any(v is False for v in r.values()) for r in checks))
        print('C4 baseline comparison:',manifest['c4_comparison'],flush=True)
    if not a.no_plots: make_plots(a.out,summary,a.levels,a.offsets,examples,ref)
    manifest.update(complete=True,completed_damage_trials=len(rows),controls_passed=2)
    write_json(a.out/'manifest.json',manifest)
    print(f'Output: {a.out}',flush=True)


if __name__=='__main__':
    main()
