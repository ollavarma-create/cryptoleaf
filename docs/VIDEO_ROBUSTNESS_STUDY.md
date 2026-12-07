# The Story Between the Frames: video robustness study

**Date:** 2026-12-07  
**Status:** Exploratory, single-video-pair experiment  
**Software:** Cryptoleaf v0.3-dev, Robust image mode; Kdenlive; FFmpeg; yt-dlp.

## Abstract

A holiday music video containing 26 individually encrypted narrative segments was used to investigate image steganography through video encoding and social-media distribution. All 26 messages were reported recoverable after local H.264 and three local VP9 transcodes. Facebook's downloaded 720 × 1280 VP9 version yielded 12/26 recoveries (46.15%); lower-resolution versions yielded none. A matched cover-video control showed greater compression distortion in the stego material despite its higher bitrate. These results establish robustness under specific tested conditions, not universal video robustness or statistical undetectability.

## Material and protocol

The song *Happy Holidays* was created on 2024-12-20. The video combines 26 AI-generated portrait images, a numbered English narrative (each payload within 199 UTF-8 bytes), and the song's original audio. Cryptoleaf Robust mode was used. The images were assembled at 720 × 1280, 25 fps, with rhythm-aligned cuts. A control project was created using Kdenlive's Replace operation with corresponding non-embedded source images, keeping other project settings unchanged as reported by the experimenter.

Local H.264 videos used yuv420p and were 166.528 s long. FFmpeg extracted one representative PNG frame per scene using these timestamps in seconds:

```
3.32 9.92 16.40 22.88 29.36 35.84 42.32 48.80 55.24
61.76 68.24 74.72 81.24 87.72 94.20 100.68 107.16
113.64 120.16 126.64 133.12 139.60 146.00 152.40 158.88 164.32
```

Example: `ffmpeg -ss 3.32 -i video.mp4 -frames:v 1 -update 1 frame_01.png`.

Messages were manually decoded and checked. Full automated byte-for-byte verification and exact build commit identification were not recorded. The original H.264 26/26 result was initially reported as preliminary; screenshots confirmed the first and last messages. Later local VP9 tests recovered all 26 messages.

## Recovery results

| Processing | Dimensions | Bitrate (kbit/s) | Recovered |
|---|---|---:|---:|
| Local H.264 | 720 × 1280 | 3236.287 (video stream) | 26/26 reported |
| Local VP9, target 1000 | 720 × 1280 | 1969.006 (container) | 26/26 |
| Local VP9, target 550 | 720 × 1280 | 1923.817 (container) | 26/26 |
| Local VP9, target 180 | 720 × 1280 | 1003.432 (container) | 26/26 |
| Facebook VP9 | 720 × 1280 | 453.242 (video stream) | 12/26 |
| Facebook VP9 | 540 × 960 | ~551 (yt-dlp estimate only) | 0/26 |
| Facebook VP9 | 360 × 640 | ~182 (yt-dlp estimate only) | 0/26 |
| Facebook 540 → 720 Lanczos restoration | 720 × 1280 | — | 0/26 |
| Facebook 360 → 720 Lanczos restoration | 720 × 1280 | — | 0/26 |
| Local H.264 PNG down/up 540 → 720 | 720 × 1280 | — | 26/26 |
| Local H.264 PNG down/up 360 → 720 | 720 × 1280 | — | 13/26 |

Facebook 720 successes: 3, 4, 7, 11, 12, 14, 17, 18, 20, 21, 22, 24. Local 360 down/up failures: 3, 4, 11, 12, 18, 19, 20, 21, 22, 23, 24, 25, 26. The scaling tests started from H.264-extracted PNGs and used Lanczos both ways with no additional lossy video encoding.

Local VP9 used `ffmpeg -i input.mp4 -c:v libvpx-vp9 -b:v RATEk -pix_fmt yuv420p -deadline good -cpu-used 4 -an output.webm`. Actual rates exceeded targets. The final low-rate test was reported as vp9_190, interpreted as the previously measured vp9_180 run.

**Important correction:** yt-dlp initially estimated Facebook HD at 1001 kbit/s. FFprobe later reported 453.242 kbit/s for the actual downloaded file. The previously proposed equal-bitrate comparison is therefore invalid; no matched-rate local VP9 comparison at 453 kbit/s was performed. Other Facebook quality estimates remain unverified.

## Matched cover control

| Parameter | Stego | Cover control |
|---|---:|---:|
| H.264 video stream bitrate (bit/s) | 3236287 | 2820712 |
| H.264 container size (bytes) | 70858672 | 62208483 |
| Facebook VP9 video stream bitrate (bit/s) | 453242 | 337875 |
| Facebook container size (bytes) | 12808364 | 11170572 |

Stego video stream rates were 14.73% and 34.14% higher respectively. This is a paired observation, not a validated steganalysis classifier. The Facebook files may differ in encoding decisions; their actual bitrates are not matched.

## Image metrics

For each group, extracted Facebook frames were compared to the corresponding local H.264 frames. Local VP9 frames were also compared to the stego H.264 reference. Values are means across scenes, not comparisons against untouched original source images.

| Metric | Local VP9 stego (1003 kbit/s container) | Facebook stego | Facebook cover |
|---|---:|---:|---:|
| PSNR (dB) | 44.7713 | 39.0090 | 40.2825 |
| SSIM | 0.991509 | 0.968696 | 0.976883 |
| RGB MAE | 0.991285 | 2.113201 | 1.719104 |
| Luma RMSE | 1.027027 | 2.156097 | 1.735240 |
| Haar HH1 residual energy | 0.799684 | 3.201144 | 1.934765 |
| Haar HH2 residual energy | 1.298670 | 5.606647 | 3.803256 |
| Haar HH3 residual energy | 1.503383 | 13.044668 | 4.778941 |

Facebook stego PASS (n=12) vs FAIL (n=14): mean PSNR 39.5363 vs 38.5569 dB; SSIM 0.974691 vs 0.963557; HH3 9.360560 vs 16.202475. Median PSNR values are nearly identical (39.7545 vs 39.7959). HH3 is a candidate diagnostic feature, not a validated predictor.

For the matched control, HH3 residual energy is 2.73 times higher in stego material. All 26 pairs show greater HH3 and luma RMSE for stego. The supplied paired analysis reports unadjusted Wilcoxon p=2.98e-8 for PSNR, RMSE and HH3; SSIM p=8.94e-8. These are exploratory within-video statistics: scenes are not independent upload replicates, and multiple comparisons were made.

Define Rs = Facebook_stego − H264_stego and Rc = Facebook_cover − H264_cover. The difference Rs − Rc is a differential processing residual, not an isolated watermark. Mean per-scene correlation between Rs and Rc is 0.150332; correlation between the stego-minus-cover differences before and after Facebook is 0.867402. This latter value is not a bit recovery percentage and includes any differences introduced by local encoding. Mean input-pair PSNR is 33.3006 dB and SSIM 0.911454; output-pair PSNR is 32.8932 dB and SSIM 0.910336. The up-to-downstream differences therefore remain substantial even before Facebook processing.

## Platform processing and watermark hypothesis

Facebook is treated as a black box. Different rate control, quantization, filtering, temporal prediction, and preprocessing can explain the observed distortions. An invisible platform-added identifier is another possible hypothesis, but this experiment does not establish one. Four-pixel spectral periodicity was observed in both cover and stego residuals, consistent with common block-based codec processing. No visually obvious shared watermark was observed. Neither the presence nor absence of a watermark is proven.

## Limitations and future work

- One video pair, one account, one distribution session; no independent upload replicates.
- One frame per scene; results do not establish recovery from all frames.
- Different actual bitrates and unknown platform processing; no causal isolation of Facebook-specific operations.
- Manual decoding; exact algorithm commit, encoder versions and dependency versions need recording.
- Haar diagnostic analysis is not proof of the embedding band's identity.
- Preserve original images, stego images, rendered videos, extracted frames, scripts and raw measurements separately for reproducibility. Large binaries are not included here.

## Origin of the experiment

The investigation emerged from an attempt to create a New Year greeting using the author's Hanko fireworks photographs. An AI-assisted creative process led to a music video, a hidden 26-part parallel narrative and ultimately a controlled experiment. Unexpected results prompted additional experiments and correction of the initial bitrate assumption. This illustrates the value of exploratory human–AI collaboration.

## Public demonstrations

- [Stego video](https://www.facebook.com/share/v/1HehKsgvRL/)
- [Cover control](https://www.facebook.com/share/v/1LX8N6npMF/)

The demonstration password is intentionally deferred to the accompanying blog article.

## Reproducibility archive

The original analysis scripts and numerical CSV/JSON outputs are archived in [benchmarks/video_2026-12-07](../benchmarks/video_2026-12-07/README.md).
