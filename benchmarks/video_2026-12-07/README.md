# Video robustness experiment — 2026-12-07

See the [study report](../../docs/VIDEO_ROBUSTNESS_STUDY.md).

This directory archives the two original analysis scripts and their reported numerical outputs. The recovery labels are manually supplied observations, not automated decoding results. Scripts are specific to this experiment. They do not download media or decode payloads.

## Reproduction

Install the analysis dependencies in a separate environment:

```sh
python3 -m venv ~/venvs/cryptoleaf-analysis
source ~/venvs/cryptoleaf-analysis/bin/activate
pip install numpy scipy scikit-image pillow matplotlib
```

Dependency versions from the original run were not recorded. Extract one PNG per scene from each video using the timestamps in the study report. Place the resulting frame_01.png through frame_26.png in the corresponding directories:

| Directory | Source |
|---|---|
| frames | stego H.264 |
| frames_local_vp9_180 | stego local VP9 |
| frames_facebook_720 | stego Facebook VP9 |
| frames_control | cover H.264 |
| frames_facebook_control_720 | cover Facebook VP9 |

Run the scripts from the parent directory of these folders, or use --root to specify that directory. Use --help for output options. The scripts generate CSV, JSON, plots and numerical arrays.

- initial/: first comparison, local VP9 and Facebook against stego H.264.
- control/: matched cover/stego experiment, including paired residual metrics.

The archived tables are supplied by the experimenter; the full source images, downloaded videos and NPZ arrays are not included. Thus the archived statistics can be audited, but complete image-level reproduction requires the separately retained media. Neither the original image payloads nor the demonstration password are published here.

**Rate correction:** Facebook HD's measured video bitrate was 453.242 kbit/s, not the initial yt-dlp estimate of 1001 kbit/s. The local VP9 container rate was about 1003 kbit/s. Do not treat these as matched-rate tests. The scripts compare decoded images, not bitrate.

The Haar residual diagnostic is exploratory; it is not a validated classifier and does not establish watermarking.
