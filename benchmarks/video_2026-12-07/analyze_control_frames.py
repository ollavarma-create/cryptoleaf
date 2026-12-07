#!/usr/bin/env python3
"""Paired Cryptoleaf/Facebook control analysis. Run in Videos directory."""
import argparse, csv, json
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.stats import wilcoxon
from skimage.metrics import structural_similarity
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

PASS={3,4,7,11,12,14,17,18,20,21,22,24}
FOLDERS={'S':'frames','FS':'frames_facebook_720','C':'frames_control','FC':'frames_facebook_control_720'}

def lum(x): return x @ np.array([.2126,.7152,.0722])
def corr(a,b):
    a=a-a.mean(); b=b-b.mean(); den=np.sqrt(np.sum(a*a)*np.sum(b*b))
    return float(np.sum(a*b)/den) if den else None

def haar(x):
    z={}
    for level in range(1,4):
        h,w=x.shape; x=x[:h//2*2,:w//2*2]
        u,v,w_,q=x[::2,::2],x[::2,1::2],x[1::2,::2],x[1::2,1::2]
        for name,b in [('LH',(u+v-w_-q)/2),('HL',(u-v+w_-q)/2),('HH',(u-v-w_+q)/2)]:
            z[f'haar_{level}_{name}_energy']=float(np.mean(b*b))
        x=(u+v+w_+q)/2
    return z

def metrics(ref,img):
    d=img-ref; r=lum(d); mse=float(np.mean(d*d))
    return dict(psnr_db=float(10*np.log10(255**2/mse)) if mse else None,
                ssim=float(structural_similarity(ref,img,data_range=255,channel_axis=2)),
                mae_rgb=float(np.mean(np.abs(d))), rmse_Y=float(np.sqrt(np.mean(r*r))),
                mean_Y=float(r.mean()), **haar(r))

def spectrum(r,win):
    return np.fft.fftshift(np.abs(np.fft.fft2((r-r.mean())*win))**2/np.sum(win**2))
def ac(r):
    f=np.fft.fft2(r-r.mean()); a=np.fft.fftshift(np.fft.ifft2(abs(f)**2).real)
    return a/max(float(a[a.shape[0]//2,a.shape[1]//2]),1e-30)
def write_csv(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
def stats(vals):
    v=np.array([x for x in vals if x is not None],float)
    return dict(n=len(v),mean=float(v.mean()),median=float(np.median(v))) if len(v) else None

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=Path('.')); p.add_argument('--out',type=Path,default=Path('control_analysis')); p.add_argument('--count',type=int,default=26); a=p.parse_args()
    if a.count<1: p.error('count must be positive')
    for folder in FOLDERS.values():
        for i in range(1,a.count+1):
            f=a.root/folder/f'frame_{i:02d}.png'
            if not f.is_file(): p.error(f'Missing {f}')
    out=a.out; out.mkdir(parents=True,exist_ok=True); rows=[]; pairs=[]; accum={}; win=None
    for i in range(1,a.count+1):
        images={}
        for k,folder in FOLDERS.items():
            with Image.open(a.root/folder/f'frame_{i:02d}.png') as im: images[k]=np.asarray(im.convert('RGB'),dtype=np.float64)
        if any(x.shape!=(1280,720,3) for x in images.values()): raise ValueError(f'Frame {i}: expected 720x1280 RGB; got {[(k,x.shape) for k,x in images.items()]}')
        S,FS,C,FC=(images[k] for k in ('S','FS','C','FC'))
        rs=lum(FS-S); rc=lum(FC-C); delta=rs-rc
        # Input/output differences include both embedding and encoding effects.
        ds=lum(S-C); df=lum(FS-FC)
        if win is None: win=np.outer(np.hanning(1280),np.hanning(720))
        status='PASS' if i in PASS else 'FAIL'
        for tag,ref,img in [('stego',S,FS),('control',C,FC),('input_pair',C,S),('output_pair',FC,FS)]:
            rows.append(dict(frame=i,pipeline=tag,stego_recovery=status,**metrics(ref,img)))
        row=dict(frame=i,stego_recovery=status,residual_corr=corr(rs,rc),input_output_difference_corr=corr(ds,df),delta_rmse_Y=float(np.sqrt(np.mean(delta**2))),delta_mean_Y=float(delta.mean()),**haar(delta))
        pairs.append(row)
        for tag,r in [('stego',rs),('control',rc),('delta',delta)]:
            power=spectrum(r,win); autoc=ac(r)
            if tag not in accum: accum[tag]=[np.zeros_like(r) for _ in range(3)]
            for k,x in enumerate((r,power,autoc)): accum[tag][k]+=x
            folder=out/tag; folder.mkdir(exist_ok=True)
            Image.fromarray(np.uint8(np.clip(128+4*r,0,255))).save(folder/f'residual_{i:02d}.png')
        print(f'Analyzed {i}/{a.count}',flush=True)
    write_csv(out/'metrics.csv',rows); write_csv(out/'paired_metrics.csv',pairs)
    summary={'n':a.count,'groups':{},'paired_tests':{},'paired_residuals':{}}
    keys=[k for k in rows[0] if k not in ('frame','pipeline','stego_recovery')]
    for tag in ('stego','control','input_pair','output_pair'):
        subset=[r for r in rows if r['pipeline']==tag]; summary['groups'][tag]={k:stats([r[k] for r in subset]) for k in keys}
    for k in keys:
        s=[r[k] for r in rows if r['pipeline']=='stego']; c=[r[k] for r in rows if r['pipeline']=='control']; d=np.array([x-y for x,y in zip(s,c) if x is not None and y is not None])
        summary['paired_tests'][k]={'difference_stego_minus_control':stats(d),'wilcoxon_p_unadjusted':float(wilcoxon(d).pvalue) if len(d) and np.any(d!=0) else None}
    summary['paired_residuals']={k:stats([r[k] for r in pairs]) for k in pairs[0] if k not in ('frame','stego_recovery')}
    with (out/'summary.json').open('w') as f: json.dump(summary,f,indent=2,allow_nan=False)
    arrays={tag:[x/a.count for x in vals] for tag,vals in accum.items()}
    # Shared color scales make cross-panel comparison meaningful.
    for j,name in enumerate(('mean_residual','spectrum','autocorrelation')):
        fig,axes=plt.subplots(1,3,figsize=(12,6)); data=[v[j] for v in arrays.values()]
        if j==1: data=[np.log1p(x) for x in data]; lo=0; hi=max(np.percentile(x,99.9) for x in data); cmap='gray'
        elif j==2: data=[x[576:705,296:425] for x in data]; lo,hi,cmap=-.25,.25,'coolwarm'
        else: hi=max(1,max(np.percentile(abs(x),99.9) for x in data)); lo=-hi; cmap='coolwarm'
        for ax,tag,x in zip(axes,arrays,data):
            im=ax.imshow(x,cmap=cmap,vmin=lo,vmax=hi); ax.set_title(tag); ax.set_axis_off()
        fig.colorbar(im,ax=axes,shrink=.65); fig.savefig(out/f'{name}_comparison.png',dpi=130,bbox_inches='tight'); plt.close(fig)
    for tag,(r,power,autoc) in arrays.items(): np.savez_compressed(out/f'{tag}_arrays.npz',mean_residual=r,mean_power=power,mean_autocorrelation=autoc)
    for k in ('psnr_db','ssim','rmse_Y','haar_3_HH_energy'):
        fig,ax=plt.subplots(figsize=(11,4))
        for tag in ('stego','control'):
            v=[r for r in rows if r['pipeline']==tag]; ax.plot([r['frame'] for r in v],[np.nan if r[k] is None else r[k] for r in v],'.-',label=tag)
        ax.set(xticks=range(1,a.count+1),xlabel='Frame',ylabel=k); ax.legend(); fig.tight_layout(); fig.savefig(out/f'{k}.png',dpi=130); plt.close(fig)
    print(f'Output: {out}')
if __name__=='__main__': main()