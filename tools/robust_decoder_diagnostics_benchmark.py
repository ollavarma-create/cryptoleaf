#!/usr/bin/env python3
"""Cryptoleaf v0.3 Test H: paired decoder diagnostics, no production changes.
Requires the A/C, F and G benchmark helpers in tools/. All paths are known-size.
The reference packet length is known for diagnostics; no truth bits are used to
select soft decisions or erasures. Known-header recovery is explicitly oracle-only.
"""
from __future__ import annotations
import argparse
import csv
import getpass
import importlib.metadata
import json
import math
from pathlib import Path
import platform
import sys
import time
import zipfile
import zlib
from collections import defaultdict

import numpy as np
import robust_photometric_benchmark as f
import robust_geometric_benchmark as g
from robust_damage_benchmark import mask_for

ROOT = Path(__file__).resolve().parent.parent
METHODS = ('hard','linear','cosine','linear_e2','linear_e4','linear_e6','linear_e8',
           'oracle_header_hard','oracle_header_linear')
PUBLIC_METHODS = METHODS[:7]
LOCAL = [(1,p,c,0,0) for p in (1.5,2,2.5) for c in (0,64,128)] + [
    (4,p,0,x,y) for p in (10,15) for x,y in ((0,0),(2,2))] + [
    (32,p,c,0,0) for p in (10,15) for c in (0,8)] + [(4,15,8,0,0)]


def args():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True,help='New output directory; ZIP is written next to it')
    p.add_argument('--baseline-root',type=Path,help='Optional A-G study directory containing photometric/ and geometric/')
    p.add_argument('--trials',type=int,default=30)
    p.add_argument('--seed',type=int,default=20261209)
    p.add_argument('--expected-commit',default=f.COMMIT)
    p.add_argument('--expected-source-sha256',default=f.SOURCE_SHA)
    p.add_argument('--expected-plaintext-sha256',default=f.TEXT_SHA)
    p.add_argument('--smoke',action='store_true',help='Small end-to-end verification run, not the full study')
    a=p.parse_args()
    if not 1<=a.trials<=1000: p.error('Trials must be between 1 and 1000')
    if a.seed<0: p.error('Seed must be nonnegative')
    return a


def csv_write(path, rows):
    with path.open('w',newline='',encoding='utf-8') as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


def bits_to_packet(bits):
    return np.packbits(bits.astype(np.uint8)).tobytes()


def decisions(ll, positions, delta, repeat):
    """Hard vote and two untrained, confidence-weighted alternatives."""
    z=(ll[positions]/delta).reshape(-1,repeat)
    nearest=np.rint(z).astype(np.int64)
    copies=(nearest&1).astype(np.uint8)
    hard=(copies.sum(axis=1)>repeat//2).astype(np.uint8)
    signs=1-2*copies.astype(np.float64)
    # Confidence is zero at a decision boundary and one at a lattice center.
    linear=(signs*np.maximum(0,1-2*np.abs(z-nearest))).sum(axis=1)
    cosine=np.cos(np.pi*z).sum(axis=1)
    def vote(score):
        return np.where(np.abs(score)<=1e-12,hard,score<0).astype(np.uint8)
    return copies, {'hard':hard,'linear':vote(linear),'cosine':vote(cosine)}, linear, cosine


def error_stats(bits, truth, header_bytes):
    err=bits!=truth; byte_err=err.reshape(-1,8).any(axis=1)
    return dict(bit_errors=int(err.sum()),ber_pct=float(err.mean()*100),
                header_bit_errors=int(err[:header_bytes*8].sum()),
                rs_symbol_errors=int(byte_err[header_bytes:].sum()))


def copy_stats(copies, truth):
    err=(copies!=truth[:,None]); n,r=err.shape
    counts=err.sum(axis=1); hist=np.bincount(counts,minlength=r+1)
    p=float(err.mean()); expected=sum(math.comb(r,k)*p**k*(1-p)**(r-k) for k in range(r//2+1,r+1))
    # Pairwise Pearson/phi across packet bits, ignoring zero-variance columns.
    v=err.astype(float); centered=v-v.mean(axis=0); norm=np.sqrt((centered**2).sum(axis=0))
    cov=centered.T@centered; den=norm[:,None]*norm[None,:]
    corr=np.divide(cov,den,out=np.zeros_like(cov),where=den>0)
    pairs=np.triu(den>0,1); phi=float(corr[pairs].mean()) if pairs.any() else None
    joint=float(np.mean(counts*(counts-1))/(r*(r-1)))
    result=dict(copy_errors=int(err.sum()),copy_ber_pct=p*100,
                independent_majority_ber_pct=expected*100,mean_pairwise_phi=phi,
                joint_error_pct=joint*100,independent_joint_error_pct=p*p*100,
                variance_errors_per_bit=float(counts.var()),independent_variance=r*p*(1-p))
    result.update({f'copies_wrong_{k}':int(v) for k,v in enumerate(hist)})
    result.update({f'copy_{i}_ber_pct':float(err[:,i].mean()*100) for i in range(r)})
    return result,err


def erasure_payload(packet, indices, rp):
    """Real RS8 errors-and-erasures decoding with original CRC check."""
    from reedsolo import RSCodec, ReedSolomonError
    header=packet[:rp.HEADER_BYTES]; word=packet[rp.HEADER_BYTES:]
    if header[:4]!=rp.MAGIC or int.from_bytes(header[4:6],'big')!=len(word):
        raise ValueError('Invalid header or length')
    try:
        corrected,_,_=RSCodec(rp.PARITY).decode(word,erase_pos=list(map(int,indices)))
    except (ReedSolomonError,ValueError,IndexError) as exc:
        raise ValueError('RS erasure correction failed') from exc
    corrected=bytes(corrected)
    if len(corrected)<4 or zlib.crc32(corrected[:-4])!=int.from_bytes(corrected[-4:],'big'):
        raise ValueError('CRC mismatch')
    return corrected[:-4]


def authenticate(payload,ctx):
    # Cache only previously authenticated byte-identical ciphertexts. A new
    # candidate always undergoes AES-GCM authentication; no truth-guided search.
    if payload not in ctx['auth_cache']:
        try: plain=ctx['decrypt'](payload,ctx['password'])
        except ValueError: ctx['auth_cache'][payload]='FAIL'
        else: ctx['auth_cache'][payload]='PASS' if plain==ctx['plain'] else 'MISMATCH'
    return ctx['auth_cache'][payload]


def try_packet(packet,ctx,erase=None):
    try: payload=ctx['rp'].unpack(packet) if erase is None else erasure_payload(packet,erase,ctx['rp'])
    except ValueError: return 'FAIL'
    return authenticate(payload,ctx)


def measure(im,ctx,meta):
    ri=ctx['ri']; rp=ctx['rp']; truth=ctx['truth']; hb=rp.HEADER_BYTES
    if im.size!=ctx['size']: raise RuntimeError('Diagnostic image must have native dimensions')
    ll=f.read_ll(im,ri)
    copies,bits,linear,cosine=decisions(ll,ctx['positions'],ri.DELTA,ri.REPEAT)
    row=dict(meta); stats,err=copy_stats(copies,truth); row.update(stats)
    for key,b in bits.items():
        row.update({key+'_'+k:v for k,v in error_stats(b,truth,hb).items()})
        row[key+'_status']=try_packet(bits_to_packet(b),ctx)
    # Actual native-size production decoder check, not just inferred PASS/FAIL.
    try: actual=authenticate(ri.decode_at_size(im.copy(),ctx['size']),ctx)
    except ValueError: actual='FAIL'
    row['production_status']=actual
    if actual!=row['hard_status']: raise RuntimeError('Hard diagnostic differs from production decoder')
    # Score symbol by weakest absolute bit margin. Select without reference bits.
    confidence=np.min(np.abs(linear[hb*8:]).reshape(-1,8),axis=1)
    order=np.argsort(confidence,kind='stable')
    word_errors=(bits['linear'][hb*8:]!=truth[hb*8:]).reshape(-1,8).any(axis=1)
    soft_packet=bits_to_packet(bits['linear'])
    for n in (2,4,6,8):
        key=f'linear_e{n}'; idx=order[:n]
        row[key+'_status']=try_packet(soft_packet,ctx,idx)
        row[key+'_erased_wrong_symbols']=int(word_errors[idx].sum())
    # Deliberately give the known reference header, never ciphertext/body bits.
    for key in ('hard','linear'):
        packet=ctx['packet'][:hb]+bits_to_packet(bits[key])[hb:]
        row['oracle_header_'+key+'_status']=try_packet(packet,ctx)
        # Hypothetical parity count, NOT a new RS encoding or a measured recovery.
        row[key+'_ideal_required_parity']=2*row[key+'_rs_symbol_errors']
    row['best_nonoracle_status']='PASS' if any(row[k+'_status']=='PASS' for k in PUBLIC_METHODS) else ('MISMATCH' if any(row[k+'_status']=='MISMATCH' for k in PUBLIC_METHODS) else 'FAIL')
    row['header_only_blocker']=bool(row['hard_header_bit_errors']>0 and row['hard_rs_symbol_errors']<=rp.PARITY//2)
    row['oracle_header_rescued']=bool(row['hard_status']=='FAIL' and row['oracle_header_hard_status']=='PASS')
    return row,np.packbits(err.ravel()),np.packbits((bits['linear']!=truth)),np.packbits((bits['cosine']!=truth))


def cases(base,original,pivot,a):
    """Same mask helper/seed as A-E and exact F/G transforms."""
    from PIL import Image
    def meta(family,mode,value=None,seed=None,block=None,fill=None,dx=None,dy=None,path='native',coverage=None,mask_hash=None):
        return dict(family=family,mode=mode,value=value,seed=seed,block_size=block,fill=fill,dx=dx,dy=dy,path=path,actual_masked_pct=coverage,mask_sha256=mask_hash)
    yield meta('control','identity',0),original.copy()
    local=LOCAL if not a.smoke else [LOCAL[0],LOCAL[9],LOCAL[-1]]
    for b,p,c,x,y in local:
        for seed in range(a.seed,a.seed+(min(2,a.trials) if a.smoke else a.trials)):
            mask=mask_for(base.shape[:2],'pixels' if b==1 else 'blocks',p/100,seed,b)
            if x or y: mask=np.roll(mask,(y,x),axis=(0,1))
            rgb=base.copy();rgb[mask]=c
            yield meta('local','pixels' if b==1 else 'blocks',p,seed,b,c,x,y,coverage=float(mask.mean()*100),mask_hash=f.sha(np.packbits(mask.ravel()).tobytes())),f.png_roundtrip(rgb)
    for p in ([13,14] if a.smoke else [10,13,14,15]):
        mask=mask_for(base.shape[:2],'center',p/100,a.seed,32);rgb=base.copy();rgb[mask]=0
        yield meta('local','center',p,coverage=float(mask.mean()*100),fill=0,mask_hash=f.sha(np.packbits(mask.ravel()).tobytes())),f.png_roundtrip(rgb)
    photo={'offset':list(range(-40,41)),'gain':[i/100 for i in range(50,151,5)],'contrast':[i/100 for i in range(50,151,5)],'gamma':[i/100 for i in range(50,201,5)]}
    if a.smoke: photo={'offset':[0,8,16,31],'gain':[.95,1.0],'contrast':[1.05],'gamma':[.95]}
    for mode,vs in photo.items():
        for v in vs:
            rgb,_=f.transform(base,mode,v,pivot)
            yield meta('photometric',mode,v),f.png_roundtrip(rgb)
    geo=g.DEFAULTS if not a.smoke else {'scale':[40,50],'rotation':[.25,5],'shift_xy':[1,8],'crop':[10,15],'mirror':[1],'right_angle':[90]}
    for mode,vs in geo.items():
        for v in vs:
            received,restore,_=g.transform(original,mode,v)
            # Lossless storage roundtrip of received pixels, matching G.
            received=f.png_roundtrip(np.asarray(received))
            size_im=received.resize(original.size,Image.Resampling.LANCZOS) if received.size!=original.size else received.copy()
            yield meta('geometric',mode,v,path='size'),size_im
            yield meta('geometric',mode,v,path='inverse'),restore(received.copy())


def summarize(rows):
    groups=defaultdict(list)
    for r in rows:
        groups[('all','all')].append(r); groups[(r['family'],r['path'])].append(r)
    out=[]
    for (family,path),rr in groups.items():
        item=dict(family=family,path=path,n=len(rr))
        for m in METHODS+('best_nonoracle',):
            item[m+'_pass']=sum(r[m+'_status']=='PASS' for r in rr)
            item[m+'_mismatch']=sum(r[m+'_status']=='MISMATCH' for r in rr)
            item[m+'_rescued_vs_hard']=sum(r['hard_status']=='FAIL' and r[m+'_status']=='PASS' for r in rr)
            item[m+'_lost_vs_hard']=sum(r['hard_status']=='PASS' and r[m+'_status']!='PASS' for r in rr)
        item['header_only_blockers']=sum(r['header_only_blocker'] for r in rr)
        item['mean_copy_ber_pct']=float(np.mean([r['copy_ber_pct'] for r in rr]))
        item['mean_hard_ber_pct']=float(np.mean([r['hard_ber_pct'] for r in rr]))
        item['mean_independent_majority_ber_pct']=float(np.mean([r['independent_majority_ber_pct'] for r in rr]))
        phis=[r['mean_pairwise_phi'] for r in rr if r['mean_pairwise_phi'] is not None]
        item['mean_pairwise_phi']=float(np.mean(phis)) if phis else None
        out.append(item)
    return out


def condition_summary(rows):
    groups=defaultdict(list)
    for r in rows:
        k=tuple(r.get(v) for v in ('family','mode','path','value','block_size','fill','dx','dy'))
        groups[k].append(r)
    results=[]
    for k,rs in groups.items():
        d=dict(zip(('family','mode','path','value','block_size','fill','dx','dy'),k));d['n']=len(rs)
        for m in METHODS+('best_nonoracle',):
            d[m+'_pass']=sum(r[m+'_status']=='PASS' for r in rs)
        for field in ('copy_ber_pct','hard_ber_pct','linear_ber_pct','cosine_ber_pct','independent_majority_ber_pct'):
            d['mean_'+field]=float(np.mean([r[field] for r in rs]))
        d['header_only_blockers']=sum(r['header_only_blocker'] for r in rs)
        results.append(d)
    return results


def parity_scenarios(rows):
    groups=defaultdict(list)
    for r in rows: groups[(r['family'],r['path'])].append(r)
    return [dict(family=family,path=path,n=len(rs),decision=method,parity_symbols=p,
                 within_error_budget_header_intact=sum(r[method+'_header_bit_errors']==0 and 2*r[method+'_rs_symbol_errors']<=p for r in rs),
                 within_error_budget_assuming_protected_header=sum(2*r[method+'_rs_symbol_errors']<=p for r in rs))
            for (family,path),rs in groups.items() for method in ('hard','linear','cosine') for p in (8,16,24,32,48,64)]


def baseline_comparison(root,rows,manifest):
    results=[]
    for family,folder in (('photometric','photometric'),('geometric','geometric')):
        folder=root/folder
        if not (folder/'metrics.csv').is_file() or not (folder/'manifest.json').is_file():
            raise RuntimeError(f'Missing earlier benchmark data: {folder}')
        prior=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
        for key in ('commit','source_sha256','plaintext_sha256','packet_sha256','source_code_sha256'):
            if prior.get(key)!=manifest.get(key): raise RuntimeError(f'Baseline {folder.name}: {key} mismatch')
        if not prior.get('complete'): raise RuntimeError(f'Baseline {folder.name} incomplete')
        with (folder/'metrics.csv').open(newline='',encoding='utf-8') as stream:
            lookup={(r['mode'],float(r['value'])):r for r in csv.DictReader(stream)}
        for row in rows:
            if row['family']!=family: continue
            old=lookup[(row['mode'],float(row['value']))]; prefix='' if family=='photometric' else row['path']+'_'
            fields=(('hard_status', 'oracle_status' if family=='photometric' else prefix+'status'),('copy_errors',prefix+'raw_copy_errors'),('hard_bit_errors',prefix+'majority_bit_errors'),('hard_header_bit_errors',prefix+'header_bit_errors'),('hard_rs_symbol_errors',prefix+'rs_symbol_errors'))
            for new,prev in fields:
                current=str(row[new]); earlier=old[prev]
                results.append(dict(case_id=row['case_id'],family=family,mode=row['mode'],value=row['value'],path=row['path'],metric=new,previous=earlier,current=current,match=current==earlier))
    return results


def figures(rows,summary,out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    def save(fig,name):
        for suffix in ('png','svg'): fig.savefig(out/f'{name}.{suffix}',dpi=150,bbox_inches='tight')
        plt.close(fig)
    rr=[r for r in rows if r['family']!='control']
    groups=defaultdict(list)
    for r in rr: groups[r['family']+'/'+r['path']].append(r)
    fig,ax=plt.subplots(figsize=(11,6),layout='constrained')
    for label,rs in groups.items():
        ax.scatter([r['independent_majority_ber_pct'] for r in rs],[r['hard_ber_pct'] for r in rs],s=12,alpha=.5,label=label)
    ax.plot([0,100],[0,100],'--',color='gray',label='independent model')
    ax.set(xlabel='Expected majority BER from independent equal-rate copies (percent)',ylabel='Measured hard majority BER (percent)',xlim=(-2,102),ylim=(-2,102));ax.grid(alpha=.2);ax.legend()
    save(fig,'independent_vs_measured_ber')
    fig,ax=plt.subplots(figsize=(11,6),layout='constrained')
    for label,rs in groups.items():
        hist=np.array([[r[f'copies_wrong_{i}'] for i in range(10)] for r in rs]).sum(axis=0);ax.plot(range(10),100*hist/hist.sum(),'.-',label=label)
    ax.set(xlabel='Wrong copies per packet bit (out of nine)',ylabel='Share of packet bits (percent)',xticks=range(10));ax.legend();ax.grid(alpha=.2);save(fig,'copy_error_distribution')
    labels=list(METHODS)+['best_nonoracle'];fig,ax=plt.subplots(figsize=(12,6),layout='constrained')
    x=np.arange(len(labels));width=.8/max(1,len(groups))
    for i,(label,rs) in enumerate(groups.items()):
        ax.bar(x+(i-(len(groups)-1)/2)*width,[100*sum(r[m+'_status']=='PASS' for r in rs)/len(rs) for m in labels],width,label=label)
    ax.set_xticks(x,labels,rotation=35,ha='right');ax.set_ylabel('Authenticated recovery (percent)');ax.legend();ax.grid(axis='y',alpha=.2);save(fig,'decoder_recovery_comparison')
    fig,ax=plt.subplots(figsize=(10,6),layout='constrained')
    for label,rs in groups.items():
        ax.scatter([r['hard_rs_symbol_errors'] for r in rs],[r['hard_header_bit_errors'] for r in rs],s=12,alpha=.45,label=label)
    ax.axvline(4,ls='--',color='gray',label='RS8 error limit');ax.set(xlabel='Wrong RS symbols before correction',ylabel='Wrong header bits');ax.grid(alpha=.2);ax.legend();save(fig,'header_vs_rs_errors')


def archive(out):
    files=sorted(p for p in out.rglob('*') if p.is_file())
    (out/'SHA256SUMS.txt').write_text(''.join(f'{f.file_sha(p)}  {p.relative_to(out).as_posix()}\n' for p in files),encoding='utf-8')
    target=out.with_name(out.name+'-results.zip');tmp=target.with_suffix('.zip.tmp')
    with zipfile.ZipFile(tmp,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(out.rglob('*')):
            if p.is_file(): z.write(p,arcname=(Path(out.name)/p.relative_to(out)).as_posix())
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None: raise RuntimeError('ZIP integrity failure')
    tmp.rename(target)
    print(f'ZIP: {target}\nBytes: {target.stat().st_size}\nSHA-256: {f.file_sha(target)}',flush=True)


def main():
    a=args()
    from PIL import Image,ImageOps
    sys.path.insert(0,str(ROOT))
    from src import robust_image as ri, robust_packet as rp
    from src.crypto_gcm import decrypt_gcm
    import matplotlib
    commit=f.git('rev-parse','HEAD');dirty=f.git('status','--porcelain','--untracked-files=no')
    if commit!=a.expected_commit or dirty: raise SystemExit(f'Expected clean tracked baseline {a.expected_commit}; got {commit}, status={dirty!r}')
    if f.file_sha(a.source)!=a.expected_source_sha256: raise SystemExit('Source SHA-256 mismatch')
    if a.out.exists() or a.out.with_name(a.out.name+'-results.zip').exists() or a.out.with_name(a.out.name+'-results.zip.tmp').exists(): raise SystemExit('Output directory or ZIP already exists; choose a fresh path')
    password=getpass.getpass('Robust password: ')
    with Image.open(a.source) as im:
        decoded=ri.decode(im.copy());base=np.asarray(ImageOps.exif_transpose(im).convert('RGB')).copy()
    plain=decrypt_gcm(decoded.payload,password)
    if f.sha(plain)!=a.expected_plaintext_sha256: raise SystemExit('Plaintext SHA-256 mismatch')
    size=decoded.original_size;original=f.png_roundtrip(base)
    if size!=original.size or ri.REPEAT!=9 or ri.DELTA!=32 or rp.PARITY!=8: raise SystemExit('Unexpected baseline parameters')
    packet=rp.pack(decoded.payload);truth=np.unpackbits(np.frombuffer(packet,dtype=np.uint8))
    if len(packet)!=rp.HEADER_BYTES+rp.MAX_CODEWORD: raise SystemExit('This study requires the original full-length packet')
    base_ll=f.read_ll(original,ri);pos=np.random.default_rng(ri.SEED).permutation(base_ll.size)[:len(truth)*ri.REPEAT]
    if len(pos)!=len(truth)*ri.REPEAT: raise SystemExit('Insufficient coefficients')
    ctx=dict(ri=ri,rp=rp,truth=truth,positions=pos,size=size,packet=packet,password=password,plain=plain,decrypt=decrypt_gcm,auth_cache={decoded.payload:'PASS'})
    # Native-size identity control must agree with the reference and known packet.
    control,*_=measure(original,ctx,dict(family='control',mode='identity'))
    if any(control[m+'_status']!='PASS' for m in ('hard','linear','cosine','production')): raise SystemExit('Identity control failed; no study started')
    a.out.mkdir(parents=True,exist_ok=False)
    f.write_json(a.out/'controls.json',control)
    planned=(1+len(LOCAL)*a.trials+4+154+2*sum(map(len,g.DEFAULTS.values()))) if not a.smoke else (1+3*min(2,a.trials)+2+8+20)
    versions={}
    for n in ('numpy','Pillow','PyWavelets','scipy','reedsolo','pycryptodome','matplotlib','scikit-image'):
        try: versions[n]=importlib.metadata.version(n)
        except importlib.metadata.PackageNotFoundError: versions[n]=None
    manifest=dict(study='H: Error propagation and decoder diagnostics',commit=commit,tracked_worktree_status=dirty,source=a.source.name,source_sha256=f.file_sha(a.source),plaintext_bytes=len(plain),plaintext_sha256=f.sha(plain),packet_bytes=len(packet),packet_sha256=f.sha(packet),size=list(size),delta=ri.DELTA,repeat=ri.REPEAT,rs_parity=rp.PARITY,seed=a.seed,local_trials=a.trials,mask_sha256_definition='SHA-256 of row-major boolean mask packed with numpy.packbits, big bit order',local_conditions=[dict(block=b,coverage=p,fill=c,dx=x,dy=y) for b,p,c,x,y in LOCAL],smoke=a.smoke,python=platform.python_version(),versions=versions,planned_cases=planned,completed_cases=0,complete=False,methods=list(METHODS),method_notes={'hard':'exact v0.3 hard decision, cross-checked against production decode_at_size','linear':'sum signed distance-to-boundary confidence','cosine':'sum cos(pi * LL2 / DELTA)','linear_eN':'RS8 errors and erasures, N lowest-confidence bytes; CRC and GCM verified','oracle_header':'known reference header only; diagnostic, not deployable blind method','best_nonoracle':'union of successful hard, soft and erasure methods at known native size; not blind','ideal_required_parity':'2 * wrong symbols, theoretical only, new parity changes format and capacity','authentication':'AES-GCM checked for each distinct candidate ciphertext; cached only after actual check; reference plaintext used to verify outcomes','independence_model':'equal-rate independent copies, plug-in measured BER per case; deviation is descriptive, not a significance test','bit_details':'packed raw-copy errors (bit-major order), linear and cosine majority errors vs true reconstructed packet; no packet bits or password stored'},script_sha256=f.file_sha(__file__),helper_sha256={n:f.file_sha(Path(__file__).with_name(n)) for n in ('robust_damage_benchmark.py','robust_photometric_benchmark.py','robust_geometric_benchmark.py')},source_code_sha256={n:f.file_sha(ROOT/'src'/n) for n in ('robust_image.py','robust_packet.py','crypto_gcm.py','robust_service.py')})
    f.write_json(a.out/'manifest.json',manifest)
    rows=[];raw=[];linear=[];cosine=[];start=time.perf_counter();pivot=float(ri._ycc(original)[:,:,0].mean())
    with (a.out/'metrics.csv').open('w',newline='',encoding='utf-8') as stream:
        writer=None
        for i,(meta,im) in enumerate(cases(base,original,pivot,a),1):
            row,r,l,c=measure(im,ctx,dict(case_id=i,**meta));im.close()
            if writer is None: writer=csv.DictWriter(stream,fieldnames=list(row));writer.writeheader()
            writer.writerow(row);stream.flush();rows.append(row);raw.append(r);linear.append(l);cosine.append(c)
            if i==1 or i%10==0 or i==planned:
                print(f"[{i}/{planned}] {meta['family']}/{meta['mode']} {meta['value']} {meta['path']} hard={row['hard_status']} best={row['best_nonoracle_status']}",flush=True)
                manifest['completed_cases']=i;f.write_json(a.out/'manifest.json',manifest)
    if len(rows)!=planned: raise RuntimeError(f'Case count mismatch: {len(rows)} vs {planned}')
    np.savez_compressed(a.out/'bit_details.npz',case_id=np.arange(1,len(rows)+1),raw_errors=np.stack(raw),linear_errors=np.stack(linear),cosine_errors=np.stack(cosine),packet_bits=len(truth),repeat=ri.REPEAT)
    summary=summarize(rows);csv_write(a.out/'summary.csv',summary);f.write_json(a.out/'summary.json',summary)
    csv_write(a.out/'condition_summary.csv',condition_summary(rows))
    csv_write(a.out/'parity_scenarios.csv',parity_scenarios(rows))
    if a.baseline_root is not None:
        comparison=baseline_comparison(a.baseline_root,rows,manifest)
        csv_write(a.out/'fg_baseline_comparison.csv',comparison)
        manifest['fg_baseline_comparison']=dict(n=len(comparison),matched=sum(r['match'] for r in comparison))
        print(f"F/G baseline matches: {manifest['fg_baseline_comparison']['matched']}/{len(comparison)}",flush=True)
    figures(rows,summary,a.out)
    manifest.update(completed_cases=len(rows),complete=True,elapsed_seconds=time.perf_counter()-start)
    f.write_json(a.out/'manifest.json',manifest)
    archive(a.out)

if __name__=='__main__': main()
