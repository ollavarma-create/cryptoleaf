#!/usr/bin/env python3
"""Compare matched decoded frames; run in directory containing the three frame folders."""
import argparse, csv, json
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.stats import entropy
from skimage.metrics import structural_similarity
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

PASS={3,4,7,11,12,14,17,18,20,21,22,24}
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--root',type=Path,default=Path('.'))
p.add_argument('--local',default='frames_local_vp9_180')
p.add_argument('--facebook',default='frames_facebook_720')
p.add_argument('--out',type=Path,default=Path('video_analysis'))
a=p.parse_args(); out=a.out
sets={'local':a.local,'facebook':a.facebook}
for folder in ['frames',*sets.values()]:
    for i in range(1,27):
        f=a.root/folder/f'frame_{i:02d}.png'
        if not f.is_file(): p.error(f'Missing {f}')
out.mkdir(parents=True,exist_ok=True)
def load(folder,i):
    with Image.open(a.root/folder/f'frame_{i:02d}.png') as im: return np.asarray(im.convert('RGB'),dtype=np.float64)
def lum(x): return x @ np.array([.2126,.7152,.0722])
def ent(x):
    h=np.bincount(np.clip(np.rint(x),0,255).astype(np.uint8).ravel(),minlength=256)
    return float(entropy(h,base=2))
def haar(x):
    z={}
    for level in range(1,4):
        h,w=x.shape; x=x[:h//2*2,:w//2*2]
        u,v,w_,q=x[::2,::2],x[::2,1::2],x[1::2,::2],x[1::2,1::2]
        for name,b in [('LH',(u+v-w_-q)/2),('HL',(u-v+w_-q)/2),('HH',(u-v-w_+q)/2)]: z[f'haar_{level}_{name}_energy']=float(np.mean(b*b))
        x=(u+v+w_+q)/2
    z['haar_3_LL_energy']=float(np.mean(x*x)); return z
rows=[]; accum={}; win=None
for i in range(1,27):
    ref=load('frames',i); y=lum(ref)
    if win is None: win=np.outer(np.hanning(y.shape[0]),np.hanning(y.shape[1]))
    for tag,folder in sets.items():
        img=load(folder,i)
        if img.shape!=ref.shape: raise ValueError(f'Shape mismatch: {tag} {i}: {img.shape} vs {ref.shape}')
        d=img-ref; r=lum(d); mse=float(np.mean(d*d)); centered=r-r.mean()
        power=np.abs(np.fft.fft2(centered*win))**2/np.sum(win**2)
        ac=np.fft.fftshift(np.fft.ifft2(np.abs(np.fft.fft2(centered))**2).real)
        ac/=max(float(ac[y.shape[0]//2,y.shape[1]//2]),1e-30)
        row=dict(frame=i,pipeline=tag,recovery='PASS' if tag=='local' or i in PASS else 'FAIL',psnr_db=10*np.log10(255**2/mse) if mse else float('inf'),ssim=structural_similarity(ref,img,data_range=255,channel_axis=2),mae_rgb=np.mean(np.abs(d)),mean_R=d[:,:,0].mean(),mean_G=d[:,:,1].mean(),mean_B=d[:,:,2].mean(),mean_Y=r.mean(),rmse_Y=np.sqrt(np.mean(r*r)),entropy_Y=ent(lum(img)),reference_entropy_Y=ent(y),fft_mean_power=power.mean())
        for lag in (1,2,4,8,16,32,64):
            row[f'ac_x{lag}']=ac[y.shape[0]//2,y.shape[1]//2+lag]; row[f'ac_y{lag}']=ac[y.shape[0]//2+lag,y.shape[1]//2]
        row.update(haar(r)); rows.append(row)
        folderout=out/tag; folderout.mkdir(exist_ok=True)
        Image.fromarray(np.uint8(np.clip(128+4*r,0,255))).save(folderout/f'residual_{i:02d}.png')
        group=tag+'_'+row['recovery'];
        if group not in accum: accum[group]=[0,np.zeros_like(r),np.zeros_like(r),np.zeros_like(r)]
        s=accum[group]; s[0]+=1; s[1]+=r; s[2]+=np.fft.fftshift(power); s[3]+=ac
    print(f'Analyzed {i}/26',flush=True)
with (out/'metrics.csv').open('w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
metrics=['psnr_db','ssim','mae_rgb','rmse_Y','mean_Y','entropy_Y','fft_mean_power','haar_1_HH_energy','haar_2_HH_energy','haar_3_HH_energy']
summary={}
for group,(n,r,power,ac) in accum.items():
    subset=[v for v in rows if v['pipeline']+'_'+v['recovery']==group]; summary[group]={'n':n}
    for m in metrics:
        v=np.array([q[m] for q in subset]); v=v[np.isfinite(v)]; summary[group][m]={'mean':float(v.mean()),'median':float(np.median(v))} if len(v) else None
    np.savez_compressed(out/f'{group}_arrays.npz',mean_residual=r/n,mean_power=power/n,mean_autocorrelation=ac/n)
    for name,data in [('mean_residual',r/n),('spectrum',np.log1p(power/n)),('autocorrelation',ac/n)]:
        if name=='autocorrelation':
            h,w=data.shape; data=data[h//2-64:h//2+65,w//2-64:w//2+65]
        fig,ax=plt.subplots(figsize=(6,8)); im=ax.imshow(data,cmap='gray' if name=='spectrum' else 'coolwarm',vmin=-5 if name=='mean_residual' else (-.25 if name=='autocorrelation' else None),vmax=5 if name=='mean_residual' else (.25 if name=='autocorrelation' else None)); fig.colorbar(im,ax=ax); ax.set_title(group+' '+name); fig.tight_layout(); fig.savefig(out/f'{group}_{name}.png',dpi=120); plt.close(fig)
with (out/'summary.json').open('w') as f: json.dump(summary,f,indent=2,allow_nan=False)
for m in ['psnr_db','ssim','mae_rgb','rmse_Y']:
    fig,ax=plt.subplots(figsize=(10,4));
    for tag in sets:
        v=[q for q in rows if q['pipeline']==tag]; ax.plot([q['frame'] for q in v],[q[m] for q in v],'.-',label=tag)
    for i in range(1,27):
        if i not in PASS: ax.axvspan(i-.3,i+.3,color='gray',alpha=.14)
    ax.set(xticks=range(1,27),xlabel='Frame (shading = Facebook FAIL)',ylabel=m); ax.legend(); fig.tight_layout(); fig.savefig(out/f'{m}.png',dpi=130); plt.close(fig)
print(json.dumps(summary,indent=2)); print(f'Output: {out}')