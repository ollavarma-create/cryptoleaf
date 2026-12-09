#!/usr/bin/env python3
"""Cryptoleaf v0.3 Test F: deterministic global photometric transforms.
Run from the repository root. No production code is modified.
"""
from __future__ import annotations

import argparse
import csv
import getpass
import hashlib
import importlib.metadata
import io
import json
import math
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
COMMIT = '35cbdb775a17359c8042df822f013f13d6931d71'
SOURCE_SHA = 'fc4a4003bfa9f7d4897c4a32f7e8c25bfbce77ab3da444fb88079b4bd084f4c6'
TEXT_SHA = '636f08e92468d067a04ec7330bd495ed06197dd542467475039b30c68ed8f5dd'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    return sha(Path(path).read_bytes())


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def values(s):
    try:
        out = sorted(set(float(x) for x in s.split(',')))
        if not out or not all(math.isfinite(x) for x in out):
            raise ValueError
        return out
    except ValueError as exc:
        raise argparse.ArgumentTypeError('Expected comma-separated finite numbers') from exc


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True, help='New output directory; must not exist')
    p.add_argument('--offsets', type=values, default=list(range(-40, 41)), help='Additive RGB offsets in integer channel units')
    p.add_argument('--gains', type=values, default=[i/100 for i in range(50,151,5)])
    p.add_argument('--contrasts', type=values, default=[i/100 for i in range(50,151,5)])
    p.add_argument('--gammas', type=values, default=[i/100 for i in range(50,201,5)])
    p.add_argument('--expected-commit', default=COMMIT)
    p.add_argument('--expected-source-sha256', default=SOURCE_SHA)
    p.add_argument('--expected-plaintext-sha256', default=TEXT_SHA)
    p.add_argument('--keep-examples', action='store_true', help='Save selected transformed PNG images and contact sheet')
    a = p.parse_args()
    if any(v != int(v) for v in a.offsets):
        p.error('Offsets must be integers')
    if any(v <= 0 for v in a.gains + a.contrasts + a.gammas):
        p.error('Gain, contrast and gamma must be positive')
    return a


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args], text=True).strip()


def transform(rgb, mode, v, pivot):
    import numpy as np
    x = rgb.astype(np.float64)
    if mode == 'offset':
        z = x + v
    elif mode == 'gain':
        z = x * v
    elif mode == 'contrast':
        z = pivot + (x-pivot)*v
    elif mode == 'gamma':
        z = 255 * (x/255)**v
    else:
        raise ValueError(mode)
    below, above = z < 0, z > 255
    clipped = below | above
    stats = dict(clip_low_channels_pct=float(below.mean()*100),
                 clip_high_channels_pct=float(above.mean()*100),
                 clip_any_pixels_pct=float(clipped.any(axis=2).mean()*100))
    return np.clip(np.rint(z), 0, 255).astype(np.uint8), stats


def png_roundtrip(rgb):
    import numpy as np
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format='PNG')
    buf.seek(0)
    with Image.open(buf) as im:
        result = im.convert('RGB')
    if not np.array_equal(np.asarray(result), rgb):
        raise RuntimeError('PNG roundtrip changed pixels')
    return result


def read_ll(im, ri):
    import numpy as np
    # Exactly the transform and integer YCbCr conversion used in v0.3.
    return ri.pywt.wavedec2(ri._ycc(im)[:, :, 0], 'haar', level=2,
                            mode='periodization')[0].ravel()


def raw_bits(ll, positions, delta, repeat):
    import numpy as np
    q = np.rint(ll[positions] / delta).astype(np.int64) & 1
    majority = (q.reshape(-1, repeat).sum(axis=1) > repeat//2).astype(np.uint8)
    return q, majority


def bit_diagnostics(ll, base_ll, positions, delta, repeat, truth, base_q, base_majority, header_bytes):
    import numpy as np
    q, majority = raw_bits(ll, positions, delta, repeat)
    expected_copies = np.repeat(truth, repeat)
    errors = majority != truth
    byte_errors = np.any(errors.reshape(-1, 8), axis=1)
    shift = ll[positions] - base_ll[positions]
    return dict(raw_copy_errors=int(np.count_nonzero(q != expected_copies)),
                raw_copy_ber_pct=float(np.mean(q != expected_copies)*100),
                raw_copy_changed_vs_reference_pct=float(np.mean(q != base_q)*100),
                majority_bit_errors=int(errors.sum()), majority_ber_pct=float(errors.mean()*100),
                majority_changed_vs_reference_pct=float(np.mean(majority != base_majority)*100),
                header_bit_errors=int(errors[:header_bytes*8].sum()),
                rs_symbol_errors=int(byte_errors[header_bytes:].sum()),
                selected_ll2_shift_mean=float(shift.mean()),
                selected_ll2_shift_std=float(shift.std()),
                selected_ll2_shift_rms=float(np.sqrt(np.mean(shift**2))))


def outcome(call, reference):
    start = time.perf_counter()
    stage = 'transport'
    size = None
    attempts = None
    try:
        data, size, attempts = call()
        stage = 'authentication'
        from src.crypto_gcm import decrypt_gcm
        plain = decrypt_gcm(data, reference['password'])
        status = 'PASS' if plain == reference['plain'] else 'MISMATCH'
        err_type = err = ''
        stage = 'complete' if status == 'PASS' else 'plaintext_mismatch'
    except ValueError as exc:
        status, err_type, err = 'FAIL', type(exc).__name__, str(exc)
        if attempts is None:
            match = re.search(r'after (\d+) candidates', err)
            if match:
                attempts = int(match.group(1))
    return dict(status=status, stage=stage, error_type=err_type, error=err,
                seconds=time.perf_counter()-start, attempts=attempts,
                width=size[0] if size else None, height=size[1] if size else None)


def blind_call(im, ri):
    r = ri.decode(im)
    return r.payload, r.original_size, r.attempts


def oracle_call(im, ri, size):
    return ri.decode_at_size(im, size), size, 1


def compare(im, rgb, base, base_y, base_ll, ri, ref, pos, truth, base_q, base_majority, ssim):
    import numpy as np
    result = {}
    for key, call in [('blind', lambda: blind_call(im, ri)),
                      ('oracle', lambda: oracle_call(im, ri, ref['size']))]:
        result.update({key+'_'+k: v for k,v in outcome(call, ref).items()})
    diff = rgb.astype(np.float64)-base
    mse = float(np.mean(diff**2))
    y = ri._ycc(im)[:, :, 0]
    dy = y-base_y
    result.update(psnr_db=None if mse == 0 else 10*math.log10(255**2/mse),
                  rgb_identical=bool(mse == 0), mae_rgb=float(np.abs(diff).mean()),
                  ssim=float(ssim(base, rgb, data_range=255, channel_axis=2)) if ssim else None,
                  luma_delta_mean=float(dy.mean()), luma_delta_rms=float(np.sqrt(np.mean(dy**2))),
                  luma_changed_pct=float(np.mean(dy != 0)*100))
    ll = read_ll(im, ri)
    result.update(bit_diagnostics(ll, base_ll, pos, ri.DELTA, ri.REPEAT,
                                  truth, base_q, base_majority, ri.HEADER_BYTES))
    # Diagnostic only: force true packet length, but still validate real packet
    # through the oracle above. No correction/inversion is applied to decoding.
    return result


def make_figures(rows, out, examples):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from PIL import Image
    modes = ['offset','gain','contrast','gamma']
    labels = ['RGB offset (channel units)','RGB gain','Contrast factor','Gamma exponent']
    def save(fig, name):
        for suffix in ('png','svg'):
            fig.savefig(out / f'{name}.{suffix}', dpi=160, bbox_inches='tight')
        plt.close(fig)
    fig, axes = plt.subplots(2,2,figsize=(12,8),layout='constrained')
    for ax, mode, label in zip(axes.flat,modes,labels):
        group=[r for r in rows if r['mode']==mode]
        x=[r['value'] for r in group]
        for key, marker, offset in [('blind','o',.035),('oracle','x',-.035)]:
            ax.scatter(x, [(1 if r[key+'_status']=='PASS' else 0)+offset for r in group], s=23, marker=marker, label=key)
        ax.set(xlabel=label, yticks=[0,1], yticklabels=['FAIL','PASS'], ylim=(-.15,1.15))
        ax.grid(alpha=.22); ax.legend()
    fig.suptitle('Cryptoleaf Test F — authenticated recovery (one image per point)')
    save(fig,'recovery_by_transform')
    fig, axes = plt.subplots(2,2,figsize=(12,8),layout='constrained')
    for ax,mode,label in zip(axes.flat,modes,labels):
        group=[r for r in rows if r['mode']==mode]; x=[r['value'] for r in group]
        for key,name in [('raw_copy_ber_pct','Copy BER'),('majority_ber_pct','Majority BER'),('clip_any_pixels_pct','Clipped pixels')]:
            ax.plot(x,[r[key] for r in group],'.-',label=name)
        ax.set(xlabel=label,ylabel='Percent',ylim=(-2,102)); ax.grid(alpha=.22); ax.legend()
    fig.suptitle('Cryptoleaf Test F — bit errors at true size and clipping')
    save(fig,'bit_errors_by_transform')
    fig, axes = plt.subplots(2,1,figsize=(12,7),layout='constrained')
    g=[r for r in rows if r['mode']=='offset']; x=[r['value'] for r in g]
    axes[0].plot(x,[r['header_bit_errors'] for r in g],'.-',label='Header bit errors')
    axes[0].plot(x,[r['rs_symbol_errors'] for r in g],'.-',label='RS symbol errors')
    axes[0].axhline(4,ls='--',color='gray',label='RS correction limit (symbols)')
    axes[0].set_ylabel('Errors'); axes[0].legend(); axes[0].grid(alpha=.22)
    axes[1].plot(x,[r['raw_copy_changed_vs_reference_pct'] for r in g],'.-',label='Changed QIM copies')
    axes[1].plot(x,[r['clip_any_pixels_pct'] for r in g],'.-',label='Clipped pixels')
    for ax in axes:
        for v in range(-32,33,16): ax.axvline(v,color='gray',alpha=.3,ls=':')
        ax.set_xlabel('Additive RGB offset (channel units)')
    axes[1].set_ylabel('Percent'); axes[1].legend(); axes[1].grid(alpha=.22)
    fig.suptitle('Additive brightness — QIM phase and packet diagnostics')
    save(fig,'offset_phase_diagnostics')
    if examples:
        for mode,label in zip(modes,labels):
            selected=[(r,p) for r,p in examples if r['mode']==mode]
            if not selected: continue
            fig, axes=plt.subplots(1,len(selected),figsize=(max(4,2.4*len(selected)),4),squeeze=False,layout='constrained')
            for ax,(r,p) in zip(axes.flat,selected):
                with Image.open(p) as im: ax.imshow(im)
                ax.set_title(f"{r['value']:g}\nB:{r['blind_status']} O:{r['oracle_status']}",fontsize=9); ax.axis('off')
            fig.suptitle(label+' — selected examples')
            save(fig,'examples_'+mode)


def main():
    a = parse_args()
    import numpy as np
    from PIL import Image, ImageOps
    sys.path.insert(0,str(ROOT))
    from src import robust_image as ri
    from src.robust_packet import pack
    from src.crypto_gcm import decrypt_gcm
    import matplotlib  # fail early if missing
    try:
        from skimage.metrics import structural_similarity as ssim
    except ImportError:
        ssim = None
    commit = git('rev-parse','HEAD')
    dirty = git('status','--porcelain','--untracked-files=no')
    if commit != a.expected_commit or dirty:
        raise SystemExit(f'Expected clean tracked baseline {a.expected_commit}; got {commit}, status={dirty!r}')
    if file_sha(a.source) != a.expected_source_sha256:
        raise SystemExit('Source SHA-256 mismatch')
    if a.out.exists(): raise SystemExit('Output directory already exists')
    password = getpass.getpass('Robust password: ')
    with Image.open(a.source) as im:
        decoded=ri.decode(im)
        base=np.asarray(ImageOps.exif_transpose(im).convert('RGB')).copy()
    plain=decrypt_gcm(decoded.payload,password)
    if sha(plain) != a.expected_plaintext_sha256: raise SystemExit('Plaintext SHA-256 mismatch')
    size=decoded.original_size
    if size != (base.shape[1],base.shape[0]): raise SystemExit('Reference decoded size differs from source pixel size; not a native-size study')
    ref=dict(password=password,plain=plain,size=size)
    packet=pack(decoded.payload)  # reconstruct original encoded packet, not a new encryption
    truth=np.unpackbits(np.frombuffer(packet,dtype=np.uint8))
    original=png_roundtrip(base)
    base_y=ri._ycc(original)[:,:,0]
    base_ll=read_ll(original,ri)
    pos=np.random.default_rng(ri.SEED).permutation(base_ll.size)[:len(truth)*ri.REPEAT]
    if len(pos)!=len(truth)*ri.REPEAT: raise SystemExit('Insufficient reference coefficients')
    base_q,base_majority=raw_bits(base_ll,pos,ri.DELTA,ri.REPEAT)
    pivot=float(base_y.mean())
    controls=[]
    with Image.open(a.source) as jpeg:
        controls.append(dict(mode='reference-jpeg',blind=outcome(lambda:blind_call(jpeg,ri),ref),oracle=outcome(lambda:oracle_call(ImageOps.exif_transpose(jpeg).convert('RGB'),ri,size),ref)))
    controls.append(dict(mode='png-roundtrip',blind=outcome(lambda:blind_call(original,ri),ref),oracle=outcome(lambda:oracle_call(original,ri,size),ref)))
    if any(c[k]['status']!='PASS' for c in controls for k in ('blind','oracle')): raise SystemExit('Control failure: no experiment started')
    tests=[(m,float(v)) for m,vs in [('offset',a.offsets),('gain',a.gains),('contrast',a.contrasts),('gamma',a.gammas)] for v in vs]
    a.out.mkdir(parents=True,exist_ok=False)
    write_json(a.out/'controls.json',controls)
    versions={}
    for name in ['numpy','Pillow','PyWavelets','scipy','reedsolo','pycryptodome','matplotlib','scikit-image']:
        try: versions[name]=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError: versions[name]=None
    manifest=dict(study='F: global photometric robustness',commit=commit,tracked_worktree_status=dirty,python=platform.python_version(),versions=versions,source=a.source.name,source_sha256=file_sha(a.source),plaintext_bytes=len(plain),plaintext_sha256=sha(plain),packet_bytes=len(packet),packet_sha256=sha(packet),width=size[0],height=size[1],delta=ri.DELTA,repeat=ri.REPEAT,seed=ri.SEED,header_bytes=ri.HEADER_BYTES,contrast_pivot=pivot,synthetic_format='PNG',transforms={'offset':a.offsets,'gain':a.gains,'contrast':a.contrasts,'gamma':a.gammas},rounding='numpy rint, clip to 0..255, RGB channels independently',gamma_convention='255*(RGB/255)**gamma',contrast_definition='pivot + factor*(RGB-pivot), pivot = mean decoder Y of reference',clip_definition='pre-round transformed values outside 0..255',script_sha256=file_sha(__file__),source_code_sha256={f:file_sha(ROOT/'src'/f) for f in ['robust_image.py','robust_packet.py','crypto_gcm.py','robust_service.py']},planned_trials=len(tests),completed_trials=0,complete=False,baseline_diagnostics=bit_diagnostics(base_ll,base_ll,pos,ri.DELTA,ri.REPEAT,truth,base_q,base_majority,ri.HEADER_BYTES))
    write_json(a.out/'manifest.json',manifest)
    example_targets={'offset':[-32,-16,-8,0,8,16,32],'gain':[.5,.9,1,1.1,1.5],'contrast':[.5,.9,1,1.1,1.5],'gamma':[.5,.8,1,1.2,2]}
    examples=[]; rows=[]
    if a.keep_examples: (a.out/'examples').mkdir()
    with (a.out/'metrics.csv').open('w',newline='',encoding='utf-8') as f:
        writer=None
        for i,(mode,v) in enumerate(tests,1):
            rgb,stats=transform(base,mode,v,pivot)
            im=png_roundtrip(rgb)
            row=dict(mode=mode,value=v,**stats,**compare(im,rgb,base,base_y,base_ll,ri,ref,pos,truth,base_q,base_majority,ssim))
            if writer is None:
                writer=csv.DictWriter(f,fieldnames=list(row));writer.writeheader()
            writer.writerow(row);f.flush();rows.append(row)
            if a.keep_examples and any(abs(v-t)<1e-9 for t in example_targets[mode]):
                path=a.out/'examples'/f'{mode}_{v:+.3f}.png';im.save(path);examples.append((row,path))
            print(f"[{i}/{len(tests)}] {mode:8s} {v:+.3f} blind={row['blind_status']} oracle={row['oracle_status']} copy BER={row['raw_copy_ber_pct']:.2f} majority BER={row['majority_ber_pct']:.2f}",flush=True)
            manifest['completed_trials']=i
            write_json(a.out/'manifest.json',manifest)
    summary=[]
    for mode in example_targets:
        g=[r for r in rows if r['mode']==mode]
        summary.append(dict(mode=mode,n=len(g),blind_pass=sum(r['blind_status']=='PASS' for r in g),oracle_pass=sum(r['oracle_status']=='PASS' for r in g),blind_fail_oracle_pass=sum(r['blind_status']=='FAIL' and r['oracle_status']=='PASS' for r in g),blind_pass_oracle_fail=sum(r['blind_status']=='PASS' and r['oracle_status']=='FAIL' for r in g),blind_mismatch=sum(r['blind_status']=='MISMATCH' for r in g),oracle_mismatch=sum(r['oracle_status']=='MISMATCH' for r in g),blind_pass_values=[r['value'] for r in g if r['blind_status']=='PASS'],oracle_pass_values=[r['value'] for r in g if r['oracle_status']=='PASS']))
    write_json(a.out/'summary.json',summary)
    with (a.out/'summary.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(summary[0]));w.writeheader();w.writerows(summary)
    make_figures(rows,a.out,examples)
    manifest['complete']=True
    write_json(a.out/'manifest.json',manifest)
    print(f'Completed {len(rows)} transforms; results: {a.out}',flush=True)


if __name__ == '__main__':
    main()
