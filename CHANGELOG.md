# Changes

## 1.6.3

- Replay each finished queue item while other tracks run. Desktop previews persist in the same browser profile at the same URL until cleared.
- Desktop and Colab use video titles or local filenames, with duplicate numbering and an optional _AirRestore suffix. Colab includes per-track comparison and named ZIP entries.

## 1.6.1

- Keep the restored upper band in 320 kbps MP3 with full-band LAME encoding. Check the decoded result and offer WAV or FLAC when bandwidth is reduced.
- Show playlist counts, missing items, tool sizes and elapsed engine startup time. Avoid sending an error response after a cancelled download.
- Separate Windows installation folders, shortcuts and uninstall records by edition and version.

## 1.6.0

- Windows progress card, parallel package delivery and streamed installation hashes.
- Desktop file and URL queue with playlist expansion, pause, cancellation, retry and folder access. Colab includes a batch queue and ZIP export.
- Quick mode and Colab default to MP3 at 320 kbps. WAV and FLAC remain available. The CLI and classic panel retain WAV defaults.

## 1.5.0 · 2026-12-18

- Added desktop-only paste-to-download, automatic cutoff detection and repair, A/B playback and WAV export. Preserve the original audio stream and first output in a fresh folder.
- Added verified first-use tool downloads, an explicit yt-dlp update button, three-language progress and retry messages, and one-item playlist handling.
- Refuse protected or sign-in-only media. The hosted trial continues to accept short WAV uploads only.
- Verify bundled Overtone and Apollo, runtime packages and cached link tools at startup and repair damaged files from verified downloads. Check derived audio before reuse. Added weight attributions and license links.
- Rebuilt both public Windows editions. No downloader binaries or private checkpoints are bundled.

## 1.4.1
- Classic rendering now reports terminal errors, unlocks controls and bounds connection retries.
- Windows public installers contain two models. Python and pinned runtime wheels come directly from upstream at setup and first launch. Local-only Lew packages are isolated.
- Added retry, decoded export, dependency integrity and offline restart checks.

## 1.4.0 · Local candidate
- Overtone default, optional Apollo checkpoints with digest verification and restricted loading. Existing private source configurations remain local.
- Installable CLI, local quick player, standalone Colab notebook and isolated short-clip trial.
- Reproducible synthetic benchmark, two-language documentation and CPU tests.

## 1.3.0 · 2026-12-16
- Sharper crossover, residual edge fades, top-band correction and seam regression checks.

## 1.2.0 · 2026-12-15
- Automatic bypass, stereo correction and true-peak protection.

## 1.1.0
- Whole-track high-band matching and external-model import.

