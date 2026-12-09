#!/usr/bin/env python3
"""Cryptoleaf Test G: deterministic geometric robustness. Requires Test F helper.
Run from repository root; no production code is modified.
"""
from __future__ import annotations
import argparse
import csv
import getpass
import importlib.metadata
import math
from pathlib import Path
import platform
import sys

import robust_photometric_benchmark as f

ROOT = Path(__file__).resolve().parent.parent
MODES = ('scale','rotation','shift_x','shift_y','shift_xy','crop','aspect','mirror','right_angle')
LABELS = ('Isotropic scale (%)','Rotation (degrees CCW)','Horizontal shift (px)','Vertical shift (px)','Diagonal shift (px per axis)','Requested area removed (%)','Width factor','Mirror (0=none,1=H,2=V,3=both)','Right-angle rotation (degrees CCW)')
PATHS = ('blind','size','inverse')
DEFAULTS = dict(scale=[25,40,50,60,65,70,75,80,85,90,95,100,105,110,125,150,175,200],
                rotation=[i/4 for i in range(-20,21)], shift_x=list(range(9)),shift_y=list(range(9)),shift_xy=list(range(9)),
                crop=[0,1,2,5,10,15,20],aspect=[i/100 for i in range(90,111)],mirror=[0,1,2,3],right_angle=[90,180,270])
EXAMPLES = dict(scale=[25,50,75,100,150,200],rotation=[-5,-1,0,1,5],shift_x=[0,1,2,4,8],shift_y=[0,1,2,4,8],shift_xy=[0,1,2,4,8],crop=[0,5,10,20],aspect=[.9,.95,1,1.05,1.1],mirror=[0,1,2,3],right_angle=[90,180,270])


def args():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True,help='New output directory')
    p.add_argument('--modes',nargs='+',choices=MODES,default=list(MODES))
    for mode in MODES:
        p.add_argument('--'+mode.replace('_','-'),type=f.values,default=DEFAULTS[mode])
    p.add_argument('--expected-commit',default=f.COMMIT)
    p.add_argument('--expected-source-sha256',default=f.SOURCE_SHA)
    p.add_argument('--expected-plaintext-sha256',default=f.TEXT_SHA)
    p.add_argument('--keep-examples',action='store_true',help='Save selected received and inverse-corrected PNG images and contact sheets')
    a=p.parse_args()
    if any(v<=0 or v>200 for v in a.scale) or any(v<=0 or v>2 for v in a.aspect): p.error('Scale must be in (0,200], aspect in (0,2]')
    if any(v<0 or v>=100 for v in a.crop): p.error('Crop area must be in [0,100)')
    if any(v!=int(v) or abs(v)>128 for m in ('shift_x','shift_y','shift_xy') for v in getattr(a,m)): p.error('Shifts must be integers within -128..128')
    if any(v not in (0,1,2,3) for v in a.mirror) or any(v not in (0,90,180,270) for v in a.right_angle): p.error('Invalid mirror or right-angle value')
    if len(set(a.modes))!=len(a.modes): p.error('Duplicate modes')
    return a


def shifted(im, dx, dy):
    from PIL import Image
    # No wrap-around: the displaced border is permanently lost.
    out=Image.new('RGB',im.size,(0,0,0)); out.paste(im,(dx,dy)); return out


def mirror(im,v):
    from PIL import Image
    if int(v)&1: im=im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if int(v)&2: im=im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return im


def right_angle(im,v):
    from PIL import Image
    return im.copy() if v%360==0 else im.transpose({90:Image.Transpose.ROTATE_90,180:Image.Transpose.ROTATE_180,270:Image.Transpose.ROTATE_270}[v%360])


def transform(im,mode,v):
    from PIL import Image
    w,h=im.size
    meta=dict(dx=0,dy=0,crop_left=0,crop_top=0,crop_right=w,crop_bottom=h,actual_area_removed_pct=0.0)
    if mode=='scale':
        received=im.resize((max(1,round(w*v/100)),max(1,round(h*v/100))),Image.Resampling.LANCZOS)
        restore=lambda r:r.resize((w,h),Image.Resampling.LANCZOS)
    elif mode=='aspect':
        received=im.resize((max(1,round(w*v)),h),Image.Resampling.LANCZOS)
        restore=lambda r:r.resize((w,h),Image.Resampling.LANCZOS)
    elif mode=='rotation':
        # Fixed original canvas, center rotation, black fill. Two interpolations.
        received=im.rotate(v,resample=Image.Resampling.BICUBIC,expand=False,fillcolor=(0,0,0))
        restore=lambda r:r.rotate(-v,resample=Image.Resampling.BICUBIC,expand=False,fillcolor=(0,0,0))
    elif mode.startswith('shift_'):
        dx=int(v) if mode in ('shift_x','shift_xy') else 0
        dy=int(v) if mode in ('shift_y','shift_xy') else 0
        meta.update(dx=dx,dy=dy,actual_area_removed_pct=100*(1-max(0,w-abs(dx))*max(0,h-abs(dy))/(w*h)))
        received=shifted(im,dx,dy); restore=lambda r:shifted(r,-dx,-dy)
    elif mode=='crop':
        s=math.sqrt(1-v/100); cw=max(1,round(w*s));ch=max(1,round(h*s))
        left=(w-cw)//2; top=(h-ch)//2
        box=(left,top,left+cw,top+ch)
        meta.update(crop_left=left,crop_top=top,crop_right=left+cw,crop_bottom=top+ch,actual_area_removed_pct=100*(1-cw*ch/(w*h)))
        received=im.crop(box)
        def restore(r):
            canvas=Image.new('RGB',(w,h),(0,0,0)); canvas.paste(r,(left,top)); return canvas
    elif mode=='mirror':
        received=mirror(im.copy(),v);restore=lambda r:mirror(r.copy(),v)
    elif mode=='right_angle':
        received=right_angle(im,int(v));restore=lambda r:right_angle(r,-int(v))
    else: raise ValueError(mode)
    return received,restore,meta


def diagnostics(im,ctx):
    import numpy as np
    from PIL import Image
    ri=ctx['ri']; ref=ctx['ref']
    if im.size!=ref['size']: im=im.resize(ref['size'],Image.Resampling.LANCZOS)
    rgb=np.asarray(im,dtype=np.float64)
    diff=rgb-ctx['base']; mse=float(np.mean(diff**2))
    ll=f.read_ll(im,ri)
    result=f.bit_diagnostics(ll,ctx['base_ll'],ctx['pos'],ri.DELTA,ri.REPEAT,ctx['truth'],ctx['base_q'],ctx['base_majority'],ri.HEADER_BYTES)
    result.update(psnr_db=None if mse==0 else 10*math.log10(255**2/mse),rgb_identical=bool(mse==0),mae_rgb=float(np.abs(diff).mean()),ssim=float(ctx['ssim'](ctx['base'],np.asarray(im),data_range=255,channel_axis=2)) if ctx['ssim'] else None)
    return result


def compare(received,restored,ctx):
    ri=ctx['ri']; ref=ctx['ref']; size=ref['size']
    result={}
    # Production decode can mutate an oversized PIL image with thumbnail().
    # Pass a separate copy to every call, preserving the received geometry.
    calls={'blind':lambda:f.blind_call(received.copy(),ri),
           'size':lambda:f.oracle_call(received.copy(),ri,size),
           'inverse':lambda:f.oracle_call(restored.copy(),ri,size)}
    for key in PATHS:
        result.update({key+'_'+k:v for k,v in f.outcome(calls[key],ref).items()})
    for key,im in [('size',received),('inverse',restored)]:
        result.update({key+'_'+k:v for k,v in diagnostics(im,ctx).items()})
    return result


def csv_write(path,rows):
    with path.open('w',newline='',encoding='utf-8') as stream:
        wr=csv.DictWriter(stream,fieldnames=list(rows[0]));wr.writeheader();wr.writerows(rows)


def figures(rows,out,examples,modes):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from PIL import Image
    def save(fig,name):
        for suffix in ('png','svg'): fig.savefig(out/f'{name}.{suffix}',dpi=150,bbox_inches='tight')
        plt.close(fig)
    for kind in ('recovery','ber','packet'):
        fig,axes=plt.subplots(math.ceil(len(modes)/3),3,figsize=(14,3.8*math.ceil(len(modes)/3)),squeeze=False,layout='constrained')
        for ax,mode in zip(axes.flat,modes):
            group=[r for r in rows if r['mode']==mode]; x=[r['value'] for r in group]
            if kind=='recovery':
                for key,marker,dy in [('blind','o',.055),('size','x',0),('inverse','^',-.055)]:
                    ax.scatter(x,[(1 if r[key+'_status']=='PASS' else 0)+dy for r in group],s=20,marker=marker,label=key)
                ax.set(yticks=[0,1],yticklabels=['FAIL','PASS'],ylim=(-.15,1.15))
            elif kind=='ber':
                for key,ls in [('size','--'),('inverse','-')]:
                    for field,label in [('raw_copy_ber_pct','copy'),('majority_ber_pct','majority')]:
                        ax.plot(x,[r[key+'_'+field] for r in group],marker='.',ls=ls,label=key+' '+label)
                ax.set(ylabel='BER (%)',ylim=(-2,102))
            else:
                for key,ls in [('size','--'),('inverse','-')]:
                    for field,label in [('header_bit_errors','header bits'),('rs_symbol_errors','RS symbols')]:
                        ax.plot(x,[r[key+'_'+field] for r in group],marker='.',ls=ls,label=key+' '+label)
                ax.axhline(4,ls=':',color='gray',label='RS limit');ax.set_ylabel('Errors')
            ax.set_xlabel(LABELS[MODES.index(mode)]);ax.grid(alpha=.22);ax.legend(fontsize=8)
            if mode=='mirror': ax.set_xticks(x)
        for ax in list(axes.flat)[len(modes):]: ax.axis('off')
        fig.suptitle({'recovery':'Test G — authenticated recovery (one image per point)','ber':'Test G — bit errors after size-only and known inverse correction','packet':'Test G — packet errors before RS correction'}[kind]);save(fig,kind+'_by_geometry')
    for mode in modes:
        selected=[(r,p,q) for r,p,q in examples if r['mode']==mode]
        if not selected: continue
        fig,axes=plt.subplots(2,len(selected),figsize=(max(4,2.4*len(selected)),7),squeeze=False,layout='constrained')
        for i,(r,p,q) in enumerate(selected):
            for j,path in enumerate((p,q)):
                with Image.open(path) as im: axes[j,i].imshow(im)
                axes[j,i].axis('off')
            axes[0,i].set_title(f"{r['value']:g} received\nB:{r['blind_status']} S:{r['size_status']}",fontsize=9)
            axes[1,i].set_title(f"Known inverse\nI:{r['inverse_status']}",fontsize=9)
        fig.suptitle(LABELS[MODES.index(mode)]+' — received and inverse corrected');save(fig,'examples_'+mode)


def main():
    a=args()
    import numpy as np
    from PIL import Image,ImageOps
    import matplotlib
    sys.path.insert(0,str(ROOT))
    from src import robust_image as ri
    from src.robust_packet import pack
    from src.crypto_gcm import decrypt_gcm
    try: from skimage.metrics import structural_similarity as ssim
    except ImportError: ssim=None
    commit=f.git('rev-parse','HEAD');dirty=f.git('status','--porcelain','--untracked-files=no')
    if commit!=a.expected_commit or dirty: raise SystemExit(f'Expected clean tracked baseline {a.expected_commit}; got {commit}, status={dirty!r}')
    if f.file_sha(a.source)!=a.expected_source_sha256: raise SystemExit('Source SHA-256 mismatch')
    if a.out.exists(): raise SystemExit('Output directory already exists')
    password=getpass.getpass('Robust password: ')
    with Image.open(a.source) as im:
        decoded=ri.decode(im.copy());base=np.asarray(ImageOps.exif_transpose(im).convert('RGB')).copy()
    plain=decrypt_gcm(decoded.payload,password)
    if f.sha(plain)!=a.expected_plaintext_sha256: raise SystemExit('Plaintext SHA-256 mismatch')
    size=decoded.original_size
    if size!=(base.shape[1],base.shape[0]): raise SystemExit('Reference must be native size')
    ref=dict(password=password,plain=plain,size=size)
    packet=pack(decoded.payload);truth=np.unpackbits(np.frombuffer(packet,dtype=np.uint8))
    original=f.png_roundtrip(base);base_ll=f.read_ll(original,ri)
    pos=np.random.default_rng(ri.SEED).permutation(base_ll.size)[:len(truth)*ri.REPEAT]
    if len(pos)!=len(truth)*ri.REPEAT: raise SystemExit('Insufficient reference coefficients')
    base_q,base_majority=f.raw_bits(base_ll,pos,ri.DELTA,ri.REPEAT)
    ctx=dict(ri=ri,ref=ref,base=base,base_ll=base_ll,pos=pos,truth=truth,base_q=base_q,base_majority=base_majority,ssim=ssim)
    controls=[]
    for name in ('reference-jpeg','png-roundtrip'):
        with Image.open(a.source) as jpeg:
            im=jpeg if name=='reference-jpeg' else original
            normalized=ImageOps.exif_transpose(im).convert('RGB')
            c=dict(mode=name,blind=f.outcome(lambda:f.blind_call(im.copy(),ri),ref),size=f.outcome(lambda:f.oracle_call(normalized.copy(),ri,size),ref),inverse=f.outcome(lambda:f.oracle_call(normalized.copy(),ri,size),ref))
            controls.append(c)
    if any(c[k]['status']!='PASS' for c in controls for k in PATHS): raise SystemExit('Control failure: no experiment started')
    tests=[(m,float(v)) for m in a.modes for v in getattr(a,m)]
    a.out.mkdir(parents=True,exist_ok=False)
    f.write_json(a.out/'controls.json',controls)
    versions={}
    for name in ['numpy','Pillow','PyWavelets','scipy','reedsolo','pycryptodome','matplotlib','scikit-image']:
        try: versions[name]=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError: versions[name]=None
    manifest=dict(study='G: geometric robustness',commit=commit,tracked_worktree_status=dirty,python=platform.python_version(),versions=versions,source=a.source.name,source_sha256=f.file_sha(a.source),plaintext_bytes=len(plain),plaintext_sha256=f.sha(plain),packet_bytes=len(packet),packet_sha256=f.sha(packet),width=size[0],height=size[1],delta=ri.DELTA,repeat=ri.REPEAT,seed=ri.SEED,header_bytes=ri.HEADER_BYTES,synthetic_format='PNG',transforms={m:getattr(a,m) for m in a.modes},definitions={'scale':'Lanczos isotropic, rounded output dimensions','aspect':'Lanczos width only','rotation':'Bicubic, center, fixed canvas, black fill, inverse uses same interpolation','shift':'integer translation, black fill, no wrap; positive right/down','crop':'center crop preserving aspect approximately; parameter is area removed, inverse black padding','mirror':'exact pixel permutation, 0 none, 1 horizontal, 2 vertical, 3 both','right_angle':'exact pixel permutation, counterclockwise','blind':'unmodified production decode; internal oversized-image cap applies','size':'direct decode_at_size on received image; Lanczos resize to reference without production cap','inverse':'known inverse of applied geometry, then decode_at_size; no original pixels used','diagnostics':'reference-packet bits at true size; quality metrics compare resized or inverse-corrected images against original'},script_sha256=f.file_sha(__file__),helper_sha256=f.file_sha(f.__file__),source_code_sha256={n:f.file_sha(ROOT/'src'/n) for n in ('robust_image.py','robust_packet.py','crypto_gcm.py','robust_service.py')},planned_trials=len(tests),completed_trials=0,complete=False,baseline_diagnostics=diagnostics(original,ctx))
    f.write_json(a.out/'manifest.json',manifest)
    rows=[];examples=[]
    if a.keep_examples: (a.out/'examples').mkdir()
    with (a.out/'metrics.csv').open('w',newline='',encoding='utf-8') as stream:
        writer=None
        for i,(mode,v) in enumerate(tests,1):
            transformed,restore,meta=transform(original,mode,v)
            received=f.png_roundtrip(np.asarray(transformed)); restored=f.png_roundtrip(np.asarray(restore(received)))
            if restored.size!=size: raise RuntimeError('Inverse geometry did not return reference size')
            prepared=ri._prepare_decode_image(received.copy())
            prepared_size=prepared.size;prepared.close()
            row=dict(mode=mode,value=v,blind_prepared_width=prepared_size[0],blind_prepared_height=prepared_size[1],received_width=received.width,received_height=received.height,received_pixels=received.width*received.height,received_rgb_sha256=f.sha(received.tobytes()),inverse_rgb_sha256=f.sha(restored.tobytes()),**meta,**compare(received,restored,ctx))
            if writer is None: writer=csv.DictWriter(stream,fieldnames=list(row));writer.writeheader()
            writer.writerow(row);stream.flush();rows.append(row)
            if a.keep_examples and any(abs(v-t)<1e-9 for t in EXAMPLES[mode]):
                p=a.out/'examples'/f'{mode}_{v:+.3f}_received.png';q=a.out/'examples'/f'{mode}_{v:+.3f}_inverse.png';received.save(p);restored.save(q);examples.append((row,p,q))
            print(f"[{i}/{len(tests)}] {mode:12s} {v:+g} B={row['blind_status']} S={row['size_status']} I={row['inverse_status']} majority BER S/I={row['size_majority_ber_pct']:.2f}/{row['inverse_majority_ber_pct']:.2f}",flush=True)
            manifest['completed_trials']=i;f.write_json(a.out/'manifest.json',manifest)
    summary=[]
    for mode in a.modes:
        g=[r for r in rows if r['mode']==mode]; item=dict(mode=mode,n=len(g))
        for key in PATHS:
            item[key+'_pass']=sum(r[key+'_status']=='PASS' for r in g);item[key+'_fail']=sum(r[key+'_status']=='FAIL' for r in g);item[key+'_mismatch']=sum(r[key+'_status']=='MISMATCH' for r in g);item[key+'_pass_values']=[r['value'] for r in g if r[key+'_status']=='PASS']
        item.update(blind_fail_size_pass=sum(r['blind_status']=='FAIL' and r['size_status']=='PASS' for r in g),size_fail_inverse_pass=sum(r['size_status']=='FAIL' and r['inverse_status']=='PASS' for r in g),size_pass_inverse_fail=sum(r['size_status']=='PASS' and r['inverse_status']=='FAIL' for r in g));summary.append(item)
    csv_write(a.out/'summary.csv',summary);f.write_json(a.out/'summary.json',summary)
    figures(rows,a.out,examples,a.modes)
    manifest['complete']=True;f.write_json(a.out/'manifest.json',manifest)
    print(f'Completed {len(rows)} geometric transforms; results: {a.out}',flush=True)

if __name__=='__main__': main()
