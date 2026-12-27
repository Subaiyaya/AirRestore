<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <img src="docs/assets/logo-light.svg" alt="AirRestore" width="320">
  </picture>
</p>
<p align="center"><b>The backing track cuts off at 15 kHz. What happens to the cymbal tails if you fill in the top end?</b></p>
<p align="center"><a href="https://scissorsoundaudio.com/air-restorer/"><b>Try Air Restorer online</b></a> · No installation needed. Free GPU time is limited and requests may queue.</p>
<p align="center"><a href="https://raw.githubusercontent.com/Subaiyaya/AirRestore/main/docs/assets/demo-before-after.mp4"><b>▶ Download the 15-second A/B · MP4</b></a> · <a href="docs/assets/demo_audio/SOURCES.md">Demo sources</a></p>
<p align="center"><a href="README.zh-TW.md">繁體中文</a> · <a href="NOTICE.md">Licenses</a> · <a href="LICENSE">MIT</a> · <a href="https://colab.research.google.com/github/Subaiyaya/AirRestore/blob/main/colab/AirRestore.ipynb"><img alt="Colab notebook" src="https://colab.research.google.com/assets/colab-badge.svg"></a></p>

This demo uses a synthetic backing track. Air Restorer (AirRestore) looks for a steep drop in the spectrum and blends in an estimate of the missing highs. It cannot recover the original master.

<p align="center"><a href="https://raw.githubusercontent.com/Subaiyaya/AirRestore/main/docs/assets/demo-before-after.mp4"><img src="docs/assets/demo-before-after.gif" alt="Synthetic backing track switching between filtered and restored. Download for audio." width="620"></a></p>

## Try it

[Windows CPU](https://github.com/Subaiyaya/AirRestore/releases/latest/download/AirRestore-CPU-Setup.exe) · [Windows GPU](https://github.com/Subaiyaya/AirRestore/releases/latest/download/AirRestore-GPU-Setup.exe) · [SHA-256](https://github.com/Subaiyaya/AirRestore/releases/latest)

**First run** · On Windows, start with the CPU build. Drop in a WAV you have permission to use, choose WAV output and press **Start**. Switch on the same beat. Listen for extra fizz as the cymbal fades. Tracks without a clear cutoff may be bypassed.

<details>
<summary>Inspect the spectrum and reproduce the test</summary>

<p align="center"><img src="docs/assets/hero-spectrum.png" alt="Synthetic backing track · 15 kHz low-pass" width="800"></p>

[8-second synthetic test](docs/assets/demo_audio/SOURCES.md) · 15.5–20 kHz power relative to the reference went from −87.1 to −3.7 dB. The 80 Hz–14 kHz error was −129.8 dB. One example cannot predict listening preference.

[MP4 in this checkout](docs/assets/demo-before-after.mp4)

</details>

<p align="center"><a href="https://github.com/Subaiyaya/AirRestore/releases/download/v1.4.1/AirRestore-v1.4.1-CPU-demo.mp4">Download the CPU walkthrough (recorded on v1.4.1, same steps today · 84 s · MP4 · Traditional Chinese)</a></p>

**Windows x64** · Choose CPU for general use or GPU for a compatible NVIDIA driver. Both editions share Overtone and Apollo (128 MB). First launch reuses verified models and compatible runtimes from earlier installations. Uninstall preserves them by default. Opting into removal affects both editions. These installers are unsigned.

A fresh GPU runtime needs about 2.59 GB plus 128 MB for missing models. CPU and GPU reuse verified small wheels and models, but need distinct Torch builds. Retries can increase traffic. Keep your older installation until first launch completes and allow about 5 GB extra for the GPU copy.

Setup downloads Python (11 MB). First launch downloads verified runtime packages directly from the publishers (CPU 193 MB, GPU 2.59 GB). Keep the progress window open and restart to resume interrupted downloads. After setup you can process locally offline. Drop in an authorized WAV, press Start, compare at the same beat and download a new file. [Installation details](docs/workflow.md)

- **Self-hosted browser demo** · [Spaces package](space/README.md) for short, shareable WAV clips. No public instance yet.
- **Colab** · Download [AirRestore.ipynb](colab/AirRestore.ipynb), open [Colab](https://colab.research.google.com/), upload the notebook and choose Run all. Queue files you may upload to Google or authorized links. Press Start, then download individual files or a ZIP. GPU availability varies.
- **Pinokio** · The included launcher provides Install and Start. See the [workflow guide](docs/workflow.md) for limitations.
- **Local** · Use the commands below. No audio upload is needed. The first repair downloads 61.6 MB of verified Overtone weights unless bundled. Analysis and automatic bypass work without a model download.

## How it works

![Detection and high-band mixing](docs/assets/flow.png)

AirRestore looks for a steep spectral drop. Overtone estimates a stereo signal at 48 kHz. AirRestore aligns it, subtracts the original on a shared 44.1 kHz grid and blends the filtered difference above the cutoff. It preserves the input sample count and rate on the native PCM path. A narrow transition, quantization and whole-track gain reduction for true peaks can change lower frequencies. This estimates plausible highs. It cannot recover the original master.

Startup checks SHA-256 for both shared models, runtime packages and cached link tools. If files are damaged, the app downloads replacements. Repair requires a connection. [Model credits and licenses](NOTICE.md)

## Desktop queue

Select any finished track to compare the original and restored audio while the queue continues. Expand Advanced for both spectra. Reload the same local address in the same browser profile to replay completed tracks. Removing a row or clearing the queue deletes its browser previews and leaves exported files intact. Private browsing and storage limits can prevent persistence.

Desktop and Colab exports use the video title or local filename with an optional `_AirRestore` suffix. Duplicates are numbered. In Colab, expand a finished row with **對比** to compare within the current runtime.

1. Choose a folder or use `~/Downloads/AirRestore`. Drop files or paste public URLs. Playlists load metadata first (up to 500 tracks).
2. Pick a batch format, reorder tracks and press Start. Add tracks during processing, pause after a track, cancel or retry individual failures. Folder opens the result. Link imports also keep the original stream in `original.mka`.
3. Quick mode defaults to lossy 320 kbps MP3. In 1.6.1 the encoder low-pass filter is disabled. Lossy encoding can still reduce the highs. Windows fetches a verified 0.6 MB encoder on first MP3 export. Other platforms need libmp3lame. Use WAV or FLAC for lossless handoff. MP3 retains 32, 44.1 or 48 kHz and converts other rates to 48 kHz.

[yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) supports sites including YouTube, YouTube Music, Bilibili, SoundCloud, Bandcamp, X, Twitch VOD and Vimeo. Individual links may fail. Encrypted niconico streams are refused. No browser cookies, sign-in, paid access, DRM or live streams. Spaces accepts files only. Use **Update yt-dlp** and retry if a site changes. [Limits and first-use downloads](docs/workflow.md#desktop-links)

**Only download content you have the right to use and follow each platform’s terms of service.**

### 日本語 · ローカル版で URL から読み込む

音源や公開 URL をキューに追加し、形式を選んで「開始」を押します。プレイリストは最大500曲です。MP3（320 kbps）、WAV、FLAC を選べます。YouTube、YouTube Music、Bilibili、SoundCloud、Bandcamp、X、Twitch VOD、Vimeo などが対象です。ニコニコ動画を含め、暗号化された配信、ログインや購入が必要な音源は利用できません。Spaces 版はファイルのみです。サイトの仕様が変わったら「yt-dlp を更新」をお試しください。

Windows 版は公式の Overtone と Apollo を同梱します。起動時にモデル、実行環境、保存済みのダウンロードツールを SHA-256 で確認し、破損時は通知して再取得します。再取得にはインターネット接続が必要です。

**利用する権利のあるコンテンツだけをダウンロードし、各サービスの利用規約に従ってください。**

## Interface

![AirRestore desktop player and advanced controls](docs/assets/ui/desktop.png)

The main player follows your browser language (English, Japanese or Traditional Chinese). Open Advanced to drag the crossover, change amount, brightness or softening, switch models, queue files and copy a CLI command. Apply changes to render again. [Mobile view](docs/assets/ui/mobile.png) · [Classic controls](docs/workflow.md)

## Install

Use Python 3.11 in a fresh environment from the root of this checkout. For NVIDIA acceleration, first choose the appropriate [PyTorch build](https://pytorch.org/get-started/locally/). WAV and FLAC work without FFmpeg. Install [FFmpeg](https://ffmpeg.org/download.html) on PATH for compressed inputs in the CLI.

```sh
python -m pip install .
```

## Command line

```sh
airrestore-web
```

```sh
python tools/demo.py --input-only
airrestore docs/assets/demo_audio/before.wav - --detect-only
airrestore docs/assets/demo_audio/before.wav restored.wav --format wav32f --json-out stats.json
```

## For engineers

- Output options are 320 kbps MP3 (`--format mp3`), WAV24, float WAV and FLAC24. For DAW handoff, use float WAV at the original start position with automatic stretching off. Cache hits reuse inference when only mixing controls change.
- Use `--model apollo` for an official Apollo comparison. The optional Lew Universal file is limited to non-commercial use and has unresolved provenance. It is excluded from source and pip. See [notices](NOTICE.md).
- [Reproduce the demo](docs/assets/demo_audio/SOURCES.md) · [Metrics](docs/assets/demo_audio/metrics.json) · [Compare full model outputs](docs/assets/demo_audio/comparison.png) · [Tests](CONTRIBUTING.md)

| Tool | Best fit |
|---|---|
| AirRestore | Verify a cutoff, preview the difference and keep the source timeline |
| [Overtone](https://github.com/fakerybakery/overtone) or [Apollo](https://github.com/JusperLee/Apollo) | Use a full model output for codec restoration |
| [AudioSR](https://github.com/haoheliu/versatile_audio_super_resolution) | General-purpose audio super-resolution to 48 kHz |
| [RX Spectral Recovery](https://izotope.com/products/rx-advanced?tab=all-modules) | Restore lost frequencies in dialogue inside a broader repair suite |

## FAQ

**Should I process every track?** Prefer the original lossless instrumental. If no clear cutoff is found, auto mode skips processing. If cymbals sound brittle, lower Amount or keep the original. Results above 20 kHz can be weak.

**Does link import work offline?** The first use fetches verified tools and every link contacts the source site. Local files still work offline.

**Where does my audio go?** Desktop processing is local. The cache holds derived audio in the AirRestore home directory. Online trial and Colab processing send audio to their respective services. Read [privacy and cleanup](docs/workflow.md).

## Credits & license

Overtone base by [fakerybakery](https://github.com/fakerybakery/overtone), Apache-2.0. Apollo by Kai Li and Yi Luo, [Apollo: Band-sequence Modeling for High-Quality Music Restoration in Compressed Audio](https://github.com/JusperLee/Apollo), CC BY-SA 4.0. AirRestore originals use [MIT](LICENSE). See [component licenses](NOTICE.md), [dependencies](docs/dependencies.md) and [Code signing policy](docs/workflow.md#code-signing-policy).
