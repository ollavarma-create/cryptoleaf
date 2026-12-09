# Cryptoleaf

**Cryptoleaf v0.3 alpha / ongoing v0.3 development** — an open-source image and audio steganography application for Linux and Windows, written in Python with a PyQt6 interface.

**Status:** experimental alpha. [v0.3.0a1](https://github.com/ollavarma-create/cryptoleaf/releases/tag/v0.3.0a1) is published with a Windows build; the Linux AppImage has passed CI and manual Fedora testing, and is available as a development artifact until it is attached to a release. Neither build should be considered independently security-audited. The older v0.2.1 release predates the robust image and batch features described below.

**Version 0.4** research is now on hold. Read [blog](https://ollavarma-create.github.io/blog/en/posts/cryptoleaf-kehitys/)

Cryptoleaf hides short messages in images or audio. Some modes support password-based encryption. **Steganography is not a guarantee of secrecy or undetectability**, and a successful save does not guarantee survival of subsequent editing, recompression, or resizing.

[![MIT License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> Use Cryptoleaf only for lawful purposes. It is intended for privacy, experimentation, and research. Do not rely on it for high-risk secrecy without independent security review.

## Downloads and development builds

- **Latest alpha release (Windows):** [v0.3.0a1 on GitHub Releases](https://github.com/ollavarma-create/cryptoleaf/releases/tag/v0.3.0a1). Download the Windows standalone ZIP and its checksum information from the release page.
- **Source code:** [GitHub repository](https://github.com/ollavarma-create/cryptoleaf).
- **Linux x86-64 development AppImage:** open the [AppImage GitHub Actions workflow](https://github.com/ollavarma-create/cryptoleaf/actions/workflows/appimage.yml), choose a successful run, and download the `cryptoleaf-v0.3-dev-linux-x86_64` artifact. Extract the ZIP downloaded from Actions; it contains the `.AppImage` and `SHA256SUMS.txt` checksum file. Verify the checksum before running.
- **Other releases:** see [GitHub Releases](https://github.com/ollavarma-create/cryptoleaf/releases). A successful development workflow run does **not** create a release; Linux release assets may be added separately.

Run a downloaded AppImage on Linux:

```bash
sha256sum -c SHA256SUMS.txt
chmod +x Cryptoleaf-v0.3-dev-x86_64.AppImage
./Cryptoleaf-v0.3-dev-x86_64.AppImage
```

The development AppImage is built on Ubuntu 22.04 with Python 3.11 and packaged using Nuitka and appimagetool. It is tested automatically under Xvfb and has also been manually exercised on Fedora KDE. Compatibility with every Linux distribution has not been established.

The former `Distit/` binary directory is no longer maintained in the development tree. Build artifacts belong in GitHub Actions or, when a release is ready, GitHub Releases.

## Screenshots

### Robust image steganography

![CryptoLeaf Robust DWT image steganography](docs/images/cryptoleaf-robust.png)

*Robust image mode and image metadata display. Note that encryption of a hidden message does not remove EXIF location data from the image.*

### Batch processing

![CryptoLeaf batch image processing](docs/images/cryptoleaf-batch.png)

*Batch dry-run preview: seven files eligible for processing and one skipped because of insufficient robust capacity. No output files were written in this example.*

### Audio steganography

![CryptoLeaf audio steganography](docs/images/cryptoleaf-audio.png)

*Audio message embedding with an example text payload.*

### Message extraction

![CryptoLeaf successful message extraction](docs/images/cryptoleaf-extraction.png)

*Successful extraction of a hidden message from an image.*

## Features

| Mode | Inputs / outputs | Description |
| --- | --- | --- |
| **Image → Robust** | Images; output PNG, JPEG, WebP or BMP | Short **password-required** messages using authenticated AES-256-GCM, a Fourier synchronization pilot, Haar DWT/QIM embedding, repetition and Reed–Solomon protection. Saved output is verified before being accepted. |
| **Image → Capacity** | PNG, BMP, lossless WebP | Higher-capacity LSB embedding; optional legacy AES-CBC encryption. Legacy image extraction remains available. |
| **JPEG compatibility / optimization** | JPEG | Legacy block-based JPEG extraction and the JPEG v0.3 strength-optimization path. A saved JPEG candidate must decode successfully before it is accepted. JPEG capacity and reliability depend on the image. |
| **Batch** | JPEG, PNG, BMP, WebP | Encode a message into multiple images, verify each saved result, report OK / SKIPPED / FAIL, and export a CSV report. |
| **Audio** | WAV / FLAC, with MP3 input support through conversion | LSB embedding in PCM audio, optional legacy password encryption, and WAV/FLAC output. |

The GUI has **Image**, **Batch**, **Audio**, and **About** tabs. It also provides file selection, previews and background workers for lengthy operations.

### Important limits

- Robust mode is designed for **short** messages; its payload limit and usable capacity are image-dependent. It is experimental and is not a claim of resistance to steganalysis.
- Robust decoding includes a search for image-size changes; success on a particular resized image does not establish reliability under arbitrary cropping, filters, social-media recompression or transformations.
- The Capacity/LSB mode is not designed to survive lossy recompression.
- The JPEG optimizer checks the JPEG it actually saves. Editing the resulting JPEG later may destroy its payload.
- For important data, retain the original message and verify extraction from the final carrier before sharing it.
- **Metadata warning:** image EXIF data may disclose location, device and capture time. Encryption of the embedded message does not encrypt or sanitize metadata. Inspect or strip metadata separately before sharing.
- See [Robust mode testing guide](docs/ROBUST_TESTING.md) for reproducible tests and reporting.

## Real-world robustness: Facebook and WhatsApp field test

A field test documented on 4 December 2026 demonstrated that an encrypted Christmas poem embedded with Cryptoleaf survived JPEG encoding and subsequent image processing by Facebook and WhatsApp. The image was uploaded to Facebook, downloaded to a mobile phone, sent via WhatsApp, and successfully decoded in Cryptoleaf.

| Processing stage | Resolution | File size |
| --- | --- | ---: |
| Original PNG | 1122 × 1402 | 2,517,167 bytes |
| Cryptoleaf JPEG | 1024 × 1280 | 423,022 bytes |
| After Facebook and WhatsApp | 1024 × 1280 | 176,926 bytes |

The final file was approximately 93.0% smaller than the original PNG and 58.2% smaller than the Cryptoleaf JPEG. **The complete encrypted message remained recoverable.**

| Image comparison | PSNR | SSIM (RGB) |
| --- | ---: | ---: |
| Original → Cryptoleaf | 33.57 dB | 0.89736 |
| Cryptoleaf → Facebook + WhatsApp | 31.29 dB | 0.92091 |
| Original → final image | 30.31 dB | 0.86872 |

The original PNG was resized using Lanczos resampling for the quality comparisons. File-size reduction is not equivalent to information loss: format conversion and initial resizing also contributed. The measurements reflect combined processing effects, not embedding distortion alone; the individual effects of the two platforms were not isolated.

This is empirical evidence that encrypted payloads **can survive substantial lossy image processing in real-world conditions**, not a guarantee of extraction for every carrier, message, platform, or compression setting. It does not establish resistance to steganalysis or apply to the lossless Capacity/LSB mode. Always verify extraction from the final received image.

Read the full case study, including example images and measurement methodology: [A Touch of Paw Magic – When a Christmas Card Became a Steganography Field Test](https://ollavarma-create.github.io/blog/en/posts/cryptoleaf-kertty/).

## Video robustness: December 2026 experiment

The [video robustness study](docs/VIDEO_ROBUSTNESS_STUDY.md) documents a 26-scene music video with separately encrypted Robust-mode messages. All 26 messages were reported recoverable after local H.264 rendering and subsequent local VP9 transcoding (lowest measured container bitrate approximately 1003 kbit/s). Facebook's downloaded 720 × 1280 VP9 stream (453 kbit/s measured video bitrate) yielded 12/26 recoveries; smaller versions yielded none.

A matched cover-video control and image-residual analysis showed greater distortion and higher bitrate for the stego video under the tested conditions. These observations do not establish universal robustness, undetectability, or platform watermarking. Cryptoleaf remains an image-based tool: this experiment extracts still frames from a video rather than embedding directly into a video stream.

See the [study report](docs/VIDEO_ROBUSTNESS_STUDY.md) for the full recovery matrix, methods and limitations.

## Image robustness: December 2026 experimental study

A follow-up [empirical and mathematical study](https://github.com/ollavarma-create/cryptoleaf/blob/research-robustness-2026-12-09/docs/SPATIAL_DAMAGE_STUDY.md), completed on 9 December 2026, investigated spatial damage, Haar DWT grid alignment, QIM parity, photometric and geometric transformations, and decoder error propagation. The published dataset contains 6,629 measurement records (including repeated conditions and controls), with over 17.6 million QIM bit copies analyzed during decoder diagnostics.

| Experiment | Key finding |
| --- | --- |
| Random black 32 × 32 block overwrites | Estimated 50% recovery threshold (RD50): 13.78% of image area |
| Random black single-pixel overwrites | Estimated RD50: 2.18% of image area |
| Grid alignment | At 10% coverage, aligned 4 × 4 overwrites recovered 30/30 messages; two-axis offsets recovered 0/270 |
| Additive brightness | A mathematically predicted 16-gray-level periodic response was observed |
| Geometric transformations | Baseline blind decoding: 21/121; known inverse correction: 117/121 |
| Alternative decoding methods | Hard voting: 443/941; combined authenticated methods: 520/941 (+17.38% relative) |

These results distinguish signal damage, synchronization loss and limitations of the decoder. They suggest opportunities for a backward-compatible decoder improvement (potential v0.3.1) and future embedding and packet-design research (v0.4). **Neither improvement is implemented by this research release.**

The experiments used one reference image and one fixed 199-byte message. Independent cross-image validation is deferred. Known-size and known-inverse-transform experiments are diagnostic, not measurements of automatic blind recovery. The results are not universal recovery guarantees or evidence of steganographic undetectability.

- [Full technical report](https://github.com/ollavarma-create/cryptoleaf/blob/research-robustness-2026-12-09/docs/SPATIAL_DAMAGE_STUDY.md)
- [Research figures](https://github.com/ollavarma-create/cryptoleaf/tree/research-robustness-2026-12-09/docs/figures/robustness-2026-12)
- [Measurement datasets and research release (downloadable archives)](https://github.com/ollavarma-create/cryptoleaf/releases/tag/research-robustness-2026-12-09)

## Install from source

Use a supported Python version; **Python 3.11** is the version used by the Linux CI build.

```bash
git clone https://github.com/ollavarma-create/cryptoleaf.git
cd cryptoleaf
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python Cryptoleaf.py
```

On Windows, activate the environment with `.venv\Scripts\activate` and run `python Cryptoleaf.py`. Some audio conversion workflows may additionally require FFmpeg. On Python 3.13+, older pydub installations may need the `audioop-lts` compatibility package.

Runtime dependencies are listed in [requirements.txt](requirements.txt), including PyQt6, Pillow, PyCryptodome, NumPy, SciPy, PyWavelets, reedsolo, pydub and soundfile.

## Using the application

### Image: robust mode

1. Open **Image** and select **Robust – short encrypted messages**.
2. Choose the source image, enter a short message and a nonempty password.
3. Select an output format and save to a **different filename**.
4. Allow the application to verify the saved image. For extraction, open the resulting file, select the corresponding mode, enter the password and extract the message.

### Image: capacity mode

Select **Capacity – lossless LSB / legacy decode** for a higher-capacity, lossless carrier. Password encryption is optional in this mode. Use a lossless output format to avoid destroying LSB payload bits.

### Batch GUI

Choose separate input and output folders, enter the message and password, and start batch encoding. You can also request a dry run or skip files that already have outputs. The GUI displays per-file results and saves a CSV report.

**Verification is part of batch processing:** for PNG/BMP/WebP, the program decodes the saved temporary file and compares the result byte-for-byte with the original message. For JPEG, the optimizer saves and decodes candidate JPEGs, trying another strength when needed. A result marked **OK** therefore means the saved candidate passed its round-trip check. Published JPEG outputs are hard links to the verified temporary files.

### Batch command line

```bash
python batch_encode.py input_images output_images \
  --message "Example message" \
  --password "choose-a-strong-password"
```

Options include `--quality N` (default 85 for JPEG), `--dry-run` and `--skip-existing`. The CLI reports per-image results and normally writes `batch_report.csv`. It performs encoding, not bulk extraction. Output files are not silently overwritten.

### Audio

Select the **Audio** tab, choose an input file, enter the message and optional password, then save a supported lossless output. Use the extraction controls to read it back. The audio codec uses one channel's PCM least-significant bits and Reed–Solomon protection.

## Encryption and compatibility

Cryptoleaf currently contains **two distinct encryption formats**:

- **Legacy Capacity/image and audio encryption:** AES-256-CBC with a 16-byte salt, 16-byte IV and PBKDF2-HMAC-**SHA1**, 200,000 iterations. This derivation is deliberately retained for compatibility with existing files. CBC encryption does not provide authenticated encryption.
- **Robust image encryption:** AES-256-GCM with PBKDF2-HMAC-**SHA256**, 200,000 iterations, a 16-byte salt, 12-byte nonce and 16-byte authentication tag. The payload is authenticated, so an incorrect password or altered ciphertext is rejected.

Do not confuse these formats or assume all old stego files can be decoded with every new mode. Neither the application nor these parameters constitute an independent cryptographic security audit.

## Tests and continuous integration

Install development dependencies and run:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/ -q
```

The suite covers image/audio codecs, JPEG optimization, batch behavior, encryption and robust image transport. Test counts change as development continues; refer to the current CI run rather than a fixed historical number.

The [AppImage workflow](.github/workflows/appimage.yml) runs pytest before building the Linux package, checks Qt XCB dependencies, smoke-tests GUI startup under Xvfb, and uploads an AppImage artifact when successful.

The packaging script is [packaging/build-appimage.sh](packaging/build-appimage.sh). It uses [assets/icon.png](assets/icon.png) for the Linux application icon; [assets/icon.ico](assets/icon.ico) is available for Windows packaging.

## Repository layout

```text
Cryptoleaf.py             GUI entry point
batch_encode.py           Batch CLI
src/                      Image, audio, encryption and robust codecs; GUI
tests/                    Automated tests
benchmarks/               Performance and reliability experiments
scripts/, tools/          Development diagnostics and benchmarks
assets/                   Application icons
packaging/                Linux AppImage build script
.github/workflows/        CI and AppImage build workflow
requirements.txt          Runtime Python dependencies
requirements-dev.txt      Test/development dependencies
```

The old `Distit/` and `testitiedostoja/` directories are removed from the development tree. Local test images and generated binaries should not be committed. Test fixtures needed by automated tests belong under `tests/`.

## Project status and history

- **v0.1.1 (2025):** initial image/audio steganography GUI.
- **v0.2.1 (2026):** legacy JPEG and audio/image feature development.
- **v0.3.0a1 (2026, alpha):** Windows standalone prerelease, JPEG optimization, batch processing, experimental Fourier/DWT robust mode, authenticated encryption for robust messages, and Linux AppImage development builds.

The README describes the current main branch and v0.3 alpha work. Some main-branch packaging changes were made after the v0.3.0a1 tag; consult the release notes and build provenance for the exact contents of each binary.

## Roadmap (tentative)

- **v0.4 — reliability and validation:** measure extraction success after real-world recompression, format conversion and resizing; improve reproducible benchmarks, error reporting and usability based on tester feedback.
- **v0.5+ — research and exploration:** investigate adaptive embedding, synchronization and error-correction improvements, and possibly multi-image payload distribution. These are research directions, **not** committed features or release dates.

See [Robust testing and reporting](docs/ROBUST_TESTING.md) to help evaluate the experimental transport mode.

## Development and AI assistance

Cryptoleaf is an independently maintained open-source project developed with substantial assistance from **OpenAI's ChatGPT (GPT-6)**, including Python/PyQt6 implementation, debugging, test development, packaging and documentation. Project direction, design decisions and acceptance testing are human-led. AI-assisted code is reviewed and tested, but the use of AI does not imply a security audit or guarantee of correctness.

## License

Cryptoleaf is distributed under the **MIT License**. See the repository's license notice and source-file headers for the applicable terms.
