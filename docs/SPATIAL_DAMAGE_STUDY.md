# Cryptoleaf v0.3 — Empirical and Mathematical Analysis of Steganographic Robustness

*Spatial damage, photometric and geometric transformations, and decoder error propagation*

**Research date:** 9 December 2026  
**Baseline:** [`35cbdb775a17359c8042df822f013f13d6931d71`](https://github.com/ollavarma-create/cryptoleaf/tree/35cbdb775a17359c8042df822f013f13d6931d71)  
**Status:** single-image exploratory research; cross-image validation deferred.

## Abstract

We characterize the robustness of Cryptoleaf v0.3's experimental Fourier/DWT image transport using controlled image modifications and authenticated message recovery. The study distinguishes local signal damage, global photometric changes, geometric misalignment and packet-level decoding failures. With one 1024 × 1280 JPEG and a 199-byte message, the observed 50% recovery transition for random black 32 × 32 block overwrites was approximately 13.78% of image area, compared with 2.18% for independently selected pixels. Alignment with the level-2 Haar grid and the parity of the quantization lattice strongly affected recovery. Additive brightness produced a 16-gray-level periodic response. Known geometric correction recovered 117 of 121 test conditions, versus 21 with the baseline blind decoder. In 941 diagnostic cases at known size (and known inverse geometry where applicable), a union of authenticated hard, soft and error-and-erasure decoding methods recovered 520 cases versus 443 for the baseline hard decision. These results identify concrete opportunities for a backward-compatible decoder enhancement and a future packet/embedding redesign. They are conditional on the tested image, packet and transformations and do not establish population-level performance or steganographic undetectability.

## 1. Motivation and scope

The initial observation was that manual drawing and AI-based removal of image objects could leave an embedded message intact, whereas apparently modest changes in brightness or orientation could prevent recovery. The experiments progressively isolate spatial distribution, grid phase, intensity, global transformations and decoder behavior. A successful result requires the recovered plaintext to match the reference after AES-GCM authentication; a failure is not proof that no embedded information remains.

No production algorithm was changed during this study. The research is about recovery robustness, not cryptographic security, resistance to steganalysis, or the performance of a future format. A planned independent validation on different covers and messages (study I) was deferred.

## 2. Baseline and experimental protocol

The reference is `research/password-Kerttu/encrypted-original.jpg` (1024 × 1280), SHA-256 `fc4a4003bfa9f7d4897c4a32f7e8c25bfbce77ab3da444fb88079b4bd084f4c6`. The 199-byte plaintext has SHA-256 `636f08e92468d067a04ec7330bd495ed06197dd542467475039b30c68ed8f5dd`; the recovered 261-byte transport packet has SHA-256 `ff03fbed24f697cc40458ac76961f45bebd6234a3dfebe283d3d8cad4c649a73`. No plaintext or password is included in this publication package. The reference image must be obtained separately from the project owner.

The baseline uses a radial Fourier pilot, level-2 orthonormal Haar DWT in periodization mode on Pillow's YCbCr Y channel, deterministic coefficient placement (seed 20261114), QIM step Δ = 32, nine copies per bit and hard majority voting. The transport is a six-byte `CLR1` magic/length header followed by an RS(255,247)-compatible codeword with eight parity bytes, protecting an AES-GCM payload plus CRC32. The header is outside RS protection. For this message the codeword is full length (255 bytes). The 2,088 packet bits occupy 18,792 selected coefficient positions.

Synthetic modifications were saved losslessly as PNG, avoiding a second JPEG compression confound. Local stochastic conditions generally use 30 seeds (20261209–20261238); the exploratory pilot uses five. Masks are paired between conditions when specified in the manifests. F/G parameter sweeps are deterministic; repeated identity conditions and repeated measurements are not independent samples. Center masks are single deterministic instances per level. Python 3.15.2, NumPy 2.5.5, Pillow 13.0.0, PyWavelets 1.10.0, SciPy 1.18.1, reedsolo 1.7.0 and PyCryptodome 4.5.0 were recorded in the later manifests. See the [data directory](../research/robustness-2026-12-09/) for exact settings.

| Stage | Measurement rows | Design |
|---|---:|---|
| Pilot | 104 | Exploratory local and manual edits |
| A | 343 | Center and random 32-pixel blocks |
| B | 332 | Random single pixels |
| C | 644 | Seven block sizes |
| D | 1,440 | 16 grid phases × 3 coverages × 30 masks |
| E | 1,350 | Local overwrite intensity |
| E2 blocks | 480 | Paired parity-sensitive gray fills |
| E2 pixels | 720 | Paired gray fills near the recovery boundary |
| F | 154 | Two decoder paths per transformation |
| G | 121 | Three decoder paths per transformation |
| H | 941 | Multiple diagnostic methods per case |
| **Total** | **6,629** | CSV rows, not independent images or decoder invocations |

The count includes controls recorded in metrics files but excludes separate control JSON records. It deliberately does not sum individual algorithm attempts or treat repeated cases as independent.

## 3. Local spatial damage (A–C)

A localized 32 × 32 random black overwrite remained recoverable in 29/30, 28/30, 27/30, 22/30, 13/30, 6/30 and 2/30 trials at 10–16% coverage, respectively; 17–20% gave no recoveries. Linear interpolation between adjacent empirical points gives RD50 = 13.78% (descriptive estimate, not a fitted population parameter). A centered overwrite recovered at 10–13% and failed at 14–20%.

Single-pixel overwrites recovered 30/30 up to 1.5%, 23/30 at 2%, 1/30 at 2.5%, and 0/30 at 3–5%. Interpolated RD50 is 2.18%. These thresholds apply to black overwrites of this cover only.

![Damage thresholds](figures/robustness-2026-12/01-damage-thresholds.svg)

**Figure 1.** Recovery fraction across 30 paired-seed trials per sampled coverage. The lines guide the eye; unsampled values are not measured.

| Block edge | 5% | 10% | 15% |
|---:|---:|---:|---:|
| 2 | 24/30 | 0/30 | 0/30 |
| 4 | 30/30 | 30/30 | 10/30 |
| 8 | 30/30 | 30/30 | 7/30 |
| 16 | 30/30 | 28/30 | 8/30 |
| 32 | 30/30 | 29/30 | 6/30 |
| 64 | 30/30 | 30/30 | 12/30 |
| 128 | 30/30 | 28/30 | 9/30 |

![Spatial scale](figures/robustness-2026-12/02-spatial-scale.svg)

**Figure 2.** Strong transition between two-pixel and four-pixel blocks, consistent with the 4 × 4 LL2 support.

## 4. Grid alignment (D)

Each 4 × 4 mask was shifted periodically by (dx, dy) ∈ {0,1,2,3}², preserving its area and seed. At 10% coverage the aligned case recovered 30/30, the six single-axis nonzero offsets recovered 162/180 in aggregate, and all nine two-axis offsets failed (0/270). At 5%, the (2,2) offset recovered 17/30 versus 27/30 for (1,1). This shows that the fraction of cells touched is not sufficient: the distribution of overwritten pixels among cells also matters.

![Grid phase](figures/robustness-2026-12/03-grid-phase.svg)

**Figure 3.** Authenticated recoveries per 30 masks for each phase and coverage. Masks wrap at image boundaries; this is not a translation of the actual image.

For an isolated aligned square, one LL2 cell is overwritten. A one-axis offset can affect two cells and a two-axis offset four. At (2,2) the area divides evenly among four cells; at (1,1) it divides 9/3/3/1. This changes individual coefficient perturbations despite identical damaged image area. At 10% coverage the aligned and (1,1) conditions have almost identical aggregate PSNR (~18.13 dB) but radically different recovery.

## 5. Overwrite intensity and QIM parity (E, E2)

For a fully aligned 4 × 4 patch with constant gray level g, the orthonormal Haar LL2 coefficient is 4g. The decoded bit is round(LL2/32) mod 2. Therefore, a +8 gray-level change reverses ideal parity, while +16 preserves it (exact tie cases and numerical/color conversion effects require care).

E compared fills 0, 64, 128, 192 and 255. All produce even parity when a cell is completely overwritten. For all 270 paired mask conditions, recovery status was invariant across the five fills. E2 tested fills 0, 8, 64, 72, 128, 136, 192 and 200 at 15% block coverage. All 60 paired block/seed groups were invariant within each of the two parity classes. At 4-pixel blocks the even/odd class recovered 10/30 and 6/30, respectively; at 32-pixel blocks 6/30 and 5/30. The paired directional differences alone are not strong evidence for an overall advantage of one parity; the striking result is within-class invariance.

For a partially overwritten cell, changing the fill by d for k pixels shifts the LL2 coefficient by kd/4. The full-cell parity rule cannot be transferred directly to single-pixel damage.

| Gray fill | 1.5% | 2.0% | 2.5% |
|---:|---:|---:|---:|
| 0 | 30/30 | 23/30 | 1/30 |
| 8 | 30/30 | 29/30 | 15/30 |
| 64 | 30/30 | 30/30 | 30/30 |
| 72 | 30/30 | 30/30 | 29/30 |
| 128 | 2/30 | 0/30 | 0/30 |
| 136, 192, 200 (each) | 0/30 | 0/30 | 0/30 |

![Pixel fill](figures/robustness-2026-12/04-pixel-fill.svg)

**Figure 4.** Single-pixel recovery for identical masks across fills at each level.

At 1.5% coverage, gray 128 has lower LL2-proxy RMS perturbation than black (2.86 vs 3.30), yet only 2/30 recoveries vs 30/30. The fraction of LL2 cells with absolute mean-luma change above four is 16.27% vs 8.29%. Four luma levels correspond to half a quantization interval for a coefficient initially centered on the lattice. This threshold is a useful heuristic, not a direct BER measurement; large shifts may return to the original parity. E's LL2 metrics are floating BT.601 luma/4 × 4 mean proxies, whereas F–H use actual decoder coefficients.

## 6. Global photometric robustness (F)

The study tested RGB additive offsets −40…+40 in unit steps, gain 0.5…1.5 and contrast 0.5…1.5 in 0.05 steps, and gamma 0.5…2 in 0.05 steps. RGB channels were independently rounded and clipped. Contrast pivot was the mean decoder Y (72.7052); gamma is defined as 255 × (RGB/255)^γ.

| Transformation | Blind | Known size |
|---|---:|---:|
| Offset | 17/81 | 17/81 |
| Gain | 1/21 | 1/21 |
| Contrast | 1/21 | 1/21 |
| Gamma | 2/31 | 2/31 |
| Total | 21/154 | 21/154 |

The two paths agreed for every condition. Gain and contrast passed only at identity; gamma passed at 0.95 and 1.0. The grid does not determine the exact tolerance around identity.

Without clipping, a global Y offset d shifts LL2 by 4d. The predicted parity alternation occurs every eight levels, with a sixteen-level period. Actual RGB clipping and color conversion change the ideal response.

![Photometric phase](figures/robustness-2026-12/05-offset-phase.svg)

**Figure 5.** Actual BER, clipping and authenticated recovery across all 81 offset points.

| RGB offset | Raw copy BER | Majority bit errors | PASS |
|---:|---:|---:|:---:|
| −32 | 24.92% | 112 | No |
| −16 | 16.82% | 24 | No |
| −8 | 96.31% | 2088 | No |
| 0 | 0.20% | 0 | Yes |
| +8 | 98.40% | 2088 | No |
| +16 | 4.06% | 0 | Yes |
| +24 | 93.57% | 2088 | No |
| +32 | 8.24% | 0 | Yes |

Observed successful ranges were −2…+4, +15…+20 and +32…+35. At −16, 59.75% of pixels had at least one clipped RGB channel, versus 6.93% at +16. The darker cover therefore has an asymmetric response. At ±8 and +24 every majority bit was inverted. Repetition protects against dispersed errors but cannot correct a systematic phase inversion.

All 133 known-size failures first encountered either invalid magic (122), invalid length (1) or RS8 correction failure (10). At +31, one header bit and one RS symbol were wrong: the unprotected header alone blocked an otherwise correctable packet. The baseline image already contained 38 erroneous raw copies (0.2022%), all corrected by voting.

## 7. Geometric robustness (G)

We compare baseline blind decoding, known-size Lanczos resampling, and known inverse geometry followed by decoding at the reference size. Inverse correction uses only the received image and known transformation parameters, not original pixels. It is an oracle-assisted diagnostic, not an implemented automatic registration algorithm. The production blind path caps the longest edge at 1280 pixels; its nominal Fourier scale search is 0.70–1.02, with additional fallback candidates.

| Geometry | Blind | Known size | Known inverse |
|---|---:|---:|---:|
| Scale | 13/18 | 16/18 | 16/18 |
| Rotation | 1/41 | 1/41 | 41/41 |
| Shift X | 2/9 | 1/9 | 9/9 |
| Shift Y | 1/9 | 1/9 | 9/9 |
| Shift XY | 1/9 | 1/9 | 9/9 |
| Crop | 1/7 | 1/7 | 5/7 |
| Aspect | 1/21 | 21/21 | 21/21 |
| Mirror | 1/4 | 1/4 | 4/4 |
| Right angles | 0/3 | 0/3 | 3/3 |
| **Total** | **21/121** | **43/121** | **117/121** |

![Geometric recovery](figures/robustness-2026-12/06-geometric-recovery.svg)

**Figure 6.** Fractions of selected parameter points that recovered. Not real-world success probabilities.

At 50% scale (512 × 640), known-size decoding recovered all 2,088 majority bits. Blind decoding recovered at every sampled scale from 70% to 200%, but not at 65% or below. At 40% scale (410 × 512), known-size decoding had six majority errors, including one header bit and five RS symbols. All 40 nonzero small rotations (±5°, 0.25° step) recovered after known inverse Bicubic rotation; all 24 nonzero integer shifts recovered with black-filled inverse translation. All sampled aspect changes, mirrors and right-angle turns recovered after the appropriate correction. Crops of up to 10% removed area recovered after inverse padding; 15% and 20% failed. A one-pixel horizontal shift recovered blindly using the alternate size 1023 × 1280, despite failure at the true size.

Only four inverse-corrected cases failed (25%, 40% scale; 15%, 20% crop). Thus 96 of the 100 baseline blind failures were recoverable with additional geometric knowledge. This does not imply that automatic search will recover those cases within practical latency.

Across F's known-size cases and G's two known-geometry paths (396 measurements), authenticated success coincided with zero header bit errors and at most four erroneous RS symbols. This is an empirical observation for these cases, consistent with the format's correction budget.

## 8. Error propagation and decoder alternatives (H)

H repeats selected local masks and F/G conditions with packet-level diagnostics. All paths use the known image size, and the geometric inverse path uses known transformation parameters. The hard decision is compared with signed linear distance-to-boundary weighting, cosine weighting, and linear voting followed by RS8 correction with 2/4/6/8 least-confident symbol erasures. CRC and AES-GCM validation are required. The union is not a new deployed blind decoder; it represents the success of any tested non-header-oracle method at that diagnostic input.

| Method | PASS | Rescued vs hard | Lost vs hard |
|---|---:|---:|---:|
| Hard | 443 | 0 | 0 |
| Linear | 401 | 71 | 113 |
| Cosine | 482 | 66 | 27 |
| Linear + 2 erasures | 404 | 72 | 111 |
| Linear + 4 erasures | 404 | 67 | 106 |
| Linear + 6 erasures | 393 | 58 | 108 |
| Linear + 8 erasures | 370 | 40 | 113 |
| Union | 520 | 77 | 0 |

![Decoder comparison](figures/robustness-2026-12/07-decoder-comparison.svg)

**Figure 7.** Authenticated recoveries in the 941-case diagnostic set.

The union improved from 47.08% to 55.26% (+8.18 percentage points; +17.38% relative). Of 77 rescued cases, 74 were single-pixel damage cases (146→220/270). The remaining three were contrast 1.05 and the 40% scaling case on both known-geometry paths; the last two are not independent images. Aligned or shifted block cases did not improve in aggregate. Hard voting must be retained: a soft decision may confidently select the wrong parity when an overwritten cell lies at a wrong lattice center.

For independent copies with a common error probability p, the expected majority BER is the binomial upper tail P(K ≥ 5), K ~ Binomial(9,p). H compared this plug-in prediction with measured BER. For black 4 × 4 aligned masks at 10% and 15%, measured majority BER was about ten times the predicted value; single pixels and shifted (2,2) masks were close to the model. Pooled phi correlations were approximately 0.069 for aligned 4 × 4 cases and near zero for single-pixel and shifted cases. These are descriptive deviations from an equal-rate model, not significance tests or proof of a particular dependence mechanism. A plausible explanation is parity-dependent error probability: constant overwrite favors one bit value, making copy errors heterogeneous conditional on the true bit.

A known-header diagnostic recovered twelve additional cases over hard voting. It is not a practical decoder unless header protection or estimation is provided. For RS8 errors and erasures, the usual budget is 2e+s ≤ 8. Larger parity budgets in `parity_scenarios.csv` are counterfactual counts based on the observed symbol errors, not trials using new encodings. With the same 255-byte codeword, 44-byte GCM overhead and four-byte CRC, RS16/24/32 would reduce maximum plaintext capacity from 199 to 191/183/175 bytes. An actual new code can alter error statistics and needs fresh tests.

A sequential policy on this dataset (hard, cosine, linear, linear+2 erasures, linear+6 erasures) yielded cumulative counts 443, 509, 516, 519 and 520. This order was selected retrospectively and must be validated independently, including failure-path latency.

## 9. Engineering implications

A proposed backward-compatible v0.3.1 decoder could retain the baseline fast path and add bounded candidate-size search, exact orientation alternatives, registration hypotheses and alternative bit decisions with authentication. A QIM phase estimator is another candidate. The experiments establish the potential of known transforms; practical blind estimation, latency bounds, cancellation and false-candidate behavior remain unmeasured.

A future v0.4 format could investigate header protection, stronger or adaptive error correction, normalized or differential QIM, and less grid-sensitive transforms. These are research directions, not established improvements. Existing images must remain decodable with the legacy path if backward compatibility is claimed.

## 10. Limitations, evidence audit and reproducibility

* One reference cover, one fixed packet, one maximal-length message, mostly synthetic independent transformation families. No independent validation set or combined corruption study.
* Recovery rates are empirical fractions for a given parameter grid and masks; repeated rows, seeds, oracle paths and methods are not independent images. No population-level inference or universal threshold is claimed.
* PSNR/SSIM measure image similarity, not message integrity. The pilot did not record SSIM. Manual edits are anecdotal, not controlled causal tests.
* Original source JPEG is not included here; its recorded hash is preserved. The large submitted full archive was truncated in the publication environment and could not be opened as a complete ZIP. The numerical files individually submitted during the experiments and the intact H archive were used instead. Full example-image inventory and integrity remain unverified.
* The available E intensity script has SHA-256 `ba329f042f7d98bc5e444ff007186e65ada962a2dcb34f230afa67ad38278872`; all three E/E2 run manifests record `403ef50489c2babdf2cd8121cd054f2bead75a760cf89467d60b037feb570f8d`. The exact executed version should be retained locally or recovered before claiming bit-for-bit reproducibility. Other five available scripts match the recorded hashes where reported. No silent modification to source scripts or raw data was made.
* The publication audit recomputed the tables from the supplied CSV files, verified all 17 H SHA-256 entries, unpacked 17,683,272 raw-copy error flags and checked raw, linear and cosine counts against the H CSV for all 941 cases. The hard/production statuses agreed in all 941 cases; all 1,980 recorded F/G comparison fields matched. The paired E masks have identical hashes within each mask group. These are file-level consistency checks, not independent re-execution of the encoder or decoder.
* See [research data](../research/robustness-2026-12-09/), [benchmark scripts](../tools/), and `source_inventory.csv`. The supplied manifests retain original local paths where present; review these and any example image metadata before public release.

## Conclusion

The experiments distinguish three mechanisms: loss of embedded signal, loss of synchronization, and limitations in packet decoding. Their separation is valuable: geometric correction and alternative decisions can recover existing images without changing the embedding format, whereas header protection and photometric invariance may require a new design. The next step is independent validation on additional covers and messages before making general robustness claims.

