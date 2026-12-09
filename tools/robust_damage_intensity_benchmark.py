#!/usr/bin/env python3
"""Cryptoleaf Test E: paired local overwrite intensity study (not global brightness).
Place beside robust_damage_benchmark.py and robust_grid_alignment_benchmark.py in tools/.
Run from the repository root. No changes to source images or Cryptoleaf code.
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
import robust_damage_benchmark as helper
import robust_grid_alignment_benchmark as grid
from robust_damage_benchmark import git, load_rgb, mask_for, metrics, parse_levels, sha256, structural_similarity
from robust_grid_alignment_benchmark import wilson, write_csv, write_json


def parse_ints(value):
    try:
        result=sorted(set(int(x) for x in value.split(',')))
        if not result: raise ValueError
        return result
    except ValueError as exc:
        raise argparse.ArgumentTypeError('Use comma-separated integers') from exc


def luma(rgb):
    # Floating BT.601 luma proxy on gamma-encoded RGB; not linear-light luminance.
    return rgb[...,0]*0.299 + rgb[...,1]*0.587 + rgb[...,2]*0.114


def cells(a):
    h,w=a.shape
    return a.reshape(h//4,4,w//4,4).mean(axis=(1,3))


def intensity(mask, y, fill, touched=None):
    # Outside-mask differences are exactly zero. A 4x4 cell average is a
    # normalized Haar LL2 proxy, not the decoder's actual QIM input.
    d=np.zeros_like(y)
    d[mask]=fill-y[mask]
    local=d[mask]
    cell_delta=cells(d)
    if touched is None: touched=cells(mask)>0
    affected=cell_delta[touched]
    return dict(masked_source_y_mean=float(y[mask].mean()),
        masked_source_y_std=float(y[mask].std()),
        masked_delta_y_mean=float(local.mean()),
        masked_delta_y_mae=float(np.abs(local).mean()),
        masked_delta_y_rmse=float(np.sqrt(np.mean(local**2))),
        global_delta_y_mean=float(d.mean()),
        global_delta_y_mae=float(np.abs(d).mean()),
        global_delta_y_rmse=float(np.sqrt(np.mean(d**2))),
        ll2_touched_pct=float(100*touched.mean()),
        ll2_mean_delta_y=float(cell_delta.mean()),
        ll2_mean_abs_delta_y=float(np.abs(cell_delta).mean()),
        ll2_rmse_delta_y=float(np.sqrt(np.mean(cell_delta**2))),
        ll2_touched_mean_abs_delta_y=float(np.abs(affected).mean()),
        ll2_touched_rmse_delta_y=float(np.sqrt(np.mean(affected**2))),
        ll2_touched_p95_abs_delta_y=float(np.percentile(np.abs(affected),95)),
        **{f'll2_cells_abs_delta_y_gt{t}_pct':float(100*np.mean(np.abs(cell_delta)>t)) for t in (1,4,8,16,32)})


def paired_rows(groups):
    result=[]
    for (b,p,f), rows in sorted(groups.items()):
        if f==0 or (b,p,0) not in groups: continue
        baseline={r['seed']:r['status']=='PASS' for r in groups[b,p,0]}
        pp=pf=fp=ff=0
        for r in rows:
            old=baseline[r['seed']]; new=r['status']=='PASS'
            if old and new: pp+=1
            elif old: pf+=1
            elif new: fp+=1
            else: ff+=1
        n=len(rows); d=pf+fp
        pv=min(1.,2*sum(math.comb(d,i) for i in range(min(pf,fp)+1))/2**d) if d else 1.
        result.append(dict(block_size=b,requested_pct=p,fill=f,n=n,both_pass=pp,both_fail=ff,
            black_pass_other_fail=pf,black_fail_other_pass=fp,delta_pass_percentage_points=100*(fp-pf)/n,
            mcnemar_exact_p_unadjusted=pv))
    for r in result: r['mcnemar_bonferroni_p']=min(1.,r['mcnemar_exact_p_unadjusted']*len(result))
    return result


def load_baselines(root, blocks):
    prior={}; hashes={}
    for b in blocks:
        folder='pixels-refined' if b==1 else f'block-{b}'
        path=root/folder/'metrics.csv'
        if not path.is_file():
            raise ValueError(f'Baseline not found: {path}')
        hashes[folder]=sha256(path.read_bytes())
        mode='pixels' if b==1 else 'blocks'
        with path.open(newline='',encoding='utf-8') as f:
            for r in csv.DictReader(f):
                if r['mode']!=mode: continue
                key=(b,float(r['requested_pct']),int(r['seed']))
                if key in prior: raise ValueError(f'Duplicate baseline key: {key}')
                prior[key]=r
    return prior,hashes


def baseline_comparison(prior, rows):
    result=[]
    for r in rows:
        if r['fill']!=0: continue
        key=(r['block_size'],r['requested_pct'],r['seed'])
        old=prior.get(key)
        if old is None: continue
        checks={'status_equal':old['status']==r['status']}
        for field in ('masked_pct','psnr_db','ssim','mae_rgb','changed_gt20_pct','changed_gt50_pct','changed_gt100_pct'):
            a,b=old.get(field),r.get(field)
            if a not in (None,'') and b is not None:
                checks[field+'_equal']=math.isclose(float(a),float(b),rel_tol=1e-9,abs_tol=1e-9)
            else: checks[field+'_equal']=None
        result.append(dict(block_size=key[0],requested_pct=key[1],seed=key[2],**checks))
    return result


def plots(out, summary, blocks, levels, fills, examples):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    lookup={(r['block_size'],r['requested_pct'],r['fill']):r for r in summary}
    def save(fig,name):
        for ext in ('png','svg'): fig.savefig(out/f'{name}.{ext}',dpi=180)
        plt.close(fig)
    for field,title,name,limits in (
        ('pass_pct','Message recovery (%)','recovery_by_fill',(0,100)),
        ('mean_ll2_rmse_delta_y','LL2 cell-mean luma change RMS','ll2_change_by_fill',None),
        ('mean_masked_delta_y_rmse','Masked pixel luma change RMS','masked_luma_change_by_fill',None)):
        fig, axes=plt.subplots(1,len(blocks),figsize=(4.3*len(blocks),4.3),squeeze=False,layout='constrained')
        for b,ax in zip(blocks,axes[0]):
            for p in levels:
                rs=[lookup[b,p,f] for f in fills]
                y=[r[field] for r in rs]
                ax.plot(fills,y,'o-',label=f'{p:g}% masked')
                if field=='pass_pct':
                    ax.fill_between(fills,[r['wilson95_low_pct'] for r in rs],[r['wilson95_high_pct'] for r in rs],alpha=.10)
            ax.set(title=f'{b} × {b} px',xlabel='Gray fill (0–255)',ylabel=title,xticks=fills)
            if limits: ax.set_ylim(-3,103)
            ax.grid(alpha=.25); ax.legend(fontsize=8)
        fig.suptitle(title+' — Cryptoleaf Test E')
        save(fig,name)
    fig,axes=plt.subplots(1,len(blocks),figsize=(4.3*len(blocks),4.4),squeeze=False,layout='constrained')
    for b,ax in zip(blocks,axes[0]):
        for p in levels:
            rs=[lookup[b,p,f] for f in fills]
            ax.scatter([r['mean_ll2_rmse_delta_y'] for r in rs],[r['pass_pct'] for r in rs],label=f'{p:g}% masked')
            for r in rs: ax.annotate(str(r['fill']),(r['mean_ll2_rmse_delta_y'],r['pass_pct']),xytext=(3,3),textcoords='offset points',fontsize=7)
        ax.set(title=f'{b} × {b} px',xlabel='LL2 cell-mean luma change RMS',ylabel='Recovery (%)',ylim=(-5,108))
        ax.grid(alpha=.25); ax.legend(fontsize=8)
    fig.suptitle('Recovery vs. LL2 luma change — group means, labels = gray fill')
    save(fig,'recovery_vs_ll2_change')
    if examples:
        fig,axes=plt.subplots(len(blocks),len(fills),figsize=(2.25*len(fills),2.65*len(blocks)),squeeze=False,layout='constrained')
        for i,b in enumerate(blocks):
            for j,f in enumerate(fills):
                ax=axes[i,j]; im,status=examples[b,f]; ax.imshow(im); ax.set_axis_off()
                ax.set_title(f'{b}×{b} / {f} / {status}',fontsize=9)
        fig.suptitle('Same mask within each row, different gray fills — first seed')
        save(fig,'intensity_examples')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path(__file__).resolve().parent.parent)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True,help='New directory, must not exist')
    p.add_argument('--levels',type=parse_levels,default=parse_levels('5,10,15'))
    p.add_argument('--blocks',type=parse_ints,default=[1,4,32])
    p.add_argument('--fills',type=parse_ints,default=[0,64,128,192,255])
    p.add_argument('--trials',type=int,default=30)
    p.add_argument('--seed',type=int,default=20261209)
    p.add_argument('--expected-commit',default=grid.BASE_COMMIT)
    p.add_argument('--expected-source-sha256',default=grid.SOURCE_HASH)
    p.add_argument('--expected-sha256',default=grid.MESSAGE_HASH)
    p.add_argument('--baseline-root',type=Path,help='Prior study directory containing pixels-refined/ and block-N/ metrics.csv')
    p.add_argument('--keep-examples',action='store_true',help='Keep first-seed PNGs and masks at level nearest 10%')
    p.add_argument('--no-plots',action='store_true')
    a=p.parse_args()
    if a.trials<1 or a.seed<0 or any(b<1 for b in a.blocks) or any(not 0<=f<=255 for f in a.fills) or 0 not in a.fills or any(not 0<v<100 for v in a.levels):
        p.error('Positive trials/blocks, nonnegative seed, fills 0–255 including 0, levels strictly between 0 and 100 required')
    a.repo=a.repo.resolve(); a.source=a.source.resolve(); a.out=a.out.resolve()
    if not a.source.is_file() or not (a.repo/'src'/'robust_service.py').is_file(): p.error('Source or repository missing')
    if a.out.exists(): p.error('Output directory already exists')
    commit=git(a.repo,'rev-parse','HEAD'); status=git(a.repo,'status','--porcelain','--untracked-files=no')
    if commit!=a.expected_commit or status!='': p.error(f'Expected clean tracked checkout at {a.expected_commit}; got {commit}, status={status!r}')
    source_hash=sha256(a.source.read_bytes())
    if source_hash!=a.expected_source_sha256.lower(): p.error('Source SHA-256 mismatch')
    if not a.no_plots:
        try: import matplotlib
        except ImportError: p.error('Install matplotlib or use --no-plots')
    prior={}; baseline_hashes={}
    if a.baseline_root:
        try: prior,baseline_hashes=load_baselines(a.baseline_root,a.blocks)
        except (OSError,ValueError,KeyError) as exc: p.error(str(exc))
    sys.path.insert(0,str(a.repo))
    from src.robust_service import decode_message
    password=getpass.getpass('Robust test password: ')
    t=perf_counter(); reference=decode_message(a.source,password); reference_time=perf_counter()-t
    if sha256(reference)!=a.expected_sha256.lower(): p.error('Plaintext SHA-256 mismatch')
    ref=load_rgb(a.source); h,w=ref.shape[:2]; y=luma(ref)
    if h%4 or w%4 or any(round(h*w*p/100)==0 for p in a.levels): p.error('Dimensions must be divisible by 4 and masks nonempty')
    a.out.mkdir(parents=True,exist_ok=False)
    if a.keep_examples: (a.out/'examples').mkdir()
    total=len(a.blocks)*len(a.levels)*len(a.fills)*a.trials
    manifest=dict(study='E: local overwrite intensity',commit=commit,tracked_worktree_status=status,
        python=platform.python_version(),numpy=np.__version__,pillow=PIL.__version__,source=a.source.name,
        source_sha256=source_hash,plaintext_bytes=len(reference),plaintext_sha256=sha256(reference),width=w,height=h,
        blocks=a.blocks,levels=a.levels,fills=a.fills,trials=a.trials,seed=a.seed,synthetic_format='PNG',
        mask_method='Original mask_for; pixels for b=1, blocks otherwise; paired by block, coverage, seed across fills',
        luma_method='BT.601 floating gamma-encoded RGB luma; LL2 proxy = aligned 4x4 mean, not actual decoder coefficient',
        ssim_available=structural_similarity is not None,script_sha256=sha256(Path(__file__).read_bytes()),
        helper_sha256=sha256(Path(helper.__file__).read_bytes()),grid_helper_sha256=sha256(Path(grid.__file__).read_bytes()),
        baseline_metrics_sha256=baseline_hashes,planned_damage_trials=total,complete=False)
    if not a.no_plots: manifest['matplotlib']=matplotlib.__version__
    if structural_similarity is not None:
        import skimage
        manifest['scikit_image']=skimage.__version__
    write_json(a.out/'manifest.json',manifest)
    groups=defaultdict(list); rows=[]; examples={}
    example_level=min(a.levels,key=lambda v:abs(v-10))
    def decode(path):
        t=perf_counter()
        try:
            msg=decode_message(path,password); result=('PASS' if msg==reference else 'MISMATCH','','')
        except Exception as exc:
            result=('FAIL' if type(exc).__name__=='MessageNotFoundError' else 'ERROR',type(exc).__name__,str(exc))
        return (*result,perf_counter()-t)
    with tempfile.TemporaryDirectory() as temp,(a.out/'metrics.csv').open('w',newline='',encoding='utf-8') as f:
        path=Path(temp)/'test.png'
        Image.fromarray(ref).save(path,format='PNG'); outcome,typ,err,seconds=decode(path)
        controls=[dict(mode='reference-jpeg',status='PASS',seconds=reference_time),dict(mode='png-roundtrip',status=outcome,error_type=typ,error=err,seconds=seconds)]
        write_json(a.out/'controls.json',controls)
        if outcome!='PASS': raise SystemExit('PNG control failed; aborting')
        writer=None
        for b in a.blocks:
            mode='pixels' if b==1 else 'blocks'
            for level in a.levels:
                for seed in range(a.seed,a.seed+a.trials):
                    mask=mask_for((h,w),mode,level/100,seed,b)
                    count=int(mask.sum()); expected=round(h*w*level/100)
                    if count!=expected: raise RuntimeError('Mask coverage mismatch')
                    mask_hash=sha256(np.packbits(mask).tobytes()); touched=cells(mask)>0
                    if a.keep_examples and seed==a.seed and level==example_level:
                        Image.fromarray(mask.astype(np.uint8)*255).save(a.out/'examples'/f'b{b}_p{level:g}_mask.png')
                    for fill in a.fills:
                        changed=ref.copy(); changed[mask]=fill
                        Image.fromarray(changed).save(path,format='PNG')
                        outcome,typ,err,seconds=decode(path)
                        row=dict(mode=mode,block_size=b,requested_pct=level,masked_pct=100*count/(h*w),seed=seed,fill=fill,
                            status=outcome,seconds=seconds,error_type=typ,error=err,mask_sha256=mask_hash,
                            **intensity(mask,y,fill,touched),**metrics(ref,changed))
                        if writer is None:
                            writer=csv.DictWriter(f,fieldnames=list(row)); writer.writeheader()
                        writer.writerow(row); f.flush(); rows.append(row); groups[b,level,fill].append(row)
                        if seed==a.seed and level==example_level:
                            if not a.no_plots: examples[b,fill]=(changed.copy(),outcome)
                            if a.keep_examples: Image.fromarray(changed).save(a.out/'examples'/f'b{b}_p{level:g}_fill{fill}.png')
                        print(f'[{len(rows)}/{total}] b={b} {level:g}% seed={seed} fill={fill}: {outcome} {seconds:.3f}s',flush=True)
                        if outcome in ('ERROR','MISMATCH'): raise SystemExit('Unexpected decoder error or wrong plaintext; see metrics.csv and incomplete manifest')
    summary=[]
    excluded={'mode','block_size','requested_pct','masked_pct','seed','fill','status','seconds','error_type','error','mask_sha256'}
    for (b,level,fill),group in sorted(groups.items()):
        n=len(group); k=sum(r['status']=='PASS' for r in group); lo,hi=wilson(k,n)
        avg={}
        for field in group[0]:
            if field in excluded: continue
            values=[float(r[field]) for r in group if r[field] is not None]
            # JSON cannot represent infinity (possible on an already uniform source).
            avg['mean_'+field]=mean(values) if values and all(math.isfinite(x) for x in values) else None
        summary.append(dict(block_size=b,requested_pct=level,fill=fill,n=n,passed=k,failed=n-k,mismatched=0,pass_pct=100*k/n,
            wilson95_low_pct=lo,wilson95_high_pct=hi,mean_seconds=mean(r['seconds'] for r in group),median_seconds=median(r['seconds'] for r in group),**avg))
    write_csv(a.out/'summary.csv',summary); write_json(a.out/'summary.json',summary)
    paired=paired_rows(groups); write_csv(a.out/'paired_vs_black.csv',paired)
    if a.baseline_root:
        checks=baseline_comparison(prior,rows); write_csv(a.out/'black_baseline_comparison.csv',checks)
        manifest['black_baseline_comparison']=dict(matched_trials=len(checks),expected_overlap_trials=sum((r['block_size'],r['requested_pct'],r['seed']) in prior for r in rows if r['fill']==0),
            total_black_trials=sum(r['fill']==0 for r in rows),differing_trials=sum(any(v is False for v in r.values()) for r in checks))
        print('Black baseline comparison:',manifest['black_baseline_comparison'],flush=True)
    if not a.no_plots: plots(a.out,summary,a.blocks,a.levels,a.fills,examples)
    manifest.update(complete=True,completed_damage_trials=len(rows),controls_passed=2)
    write_json(a.out/'manifest.json',manifest)
    print(f'Output: {a.out}',flush=True)


if __name__=='__main__': main()
