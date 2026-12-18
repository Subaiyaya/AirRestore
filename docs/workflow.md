# Local and hosted workflows

## Windows setup

The two public editions include the UI and a bootstrapper. Missing models (128 MB total) come from Hugging Face. Setup uses Windows PowerShell and the system ZIP library to extract a SHA-256 checked Python download. First launch downloads versioned wheels directly to the user's machine. Allow at least 2 GB of free disk space for CPU or 12 GB for GPU during provisioning. Download details and upstream license links are in [dependencies](dependencies.md). A failed setup or download can be retried by starting it again. Keep the computer online until the local web page opens. The desktop app can then run offline with intact runtime files and models. [Startup checks](dependencies.md#startup-checks) may require fresh downloads after corruption. Uninstall keeps %LOCALAPPDATA%\AirRestore\shared by default. The optional checkbox (silent uninstall: /PURGESHARED=1) removes models and runtimes for both editions. Close all editions first. Keep personal files outside those directories.

Keep the previous 1.5.x or 1.6.x installation until the new one starts once. The app copies verified weights and compatible runtime trees from registered or standard installation folders. Budget extra space for the copy. You can then remove the older installation. CPU and GPU use separate Torch builds and reuse common wheel archives.

The public versions install side by side with older local test builds. Uninstall the old test build separately if it is no longer needed. The private Lew builds use distinct app IDs and folders, show a non-commercial restriction and never enter public release staging. Windows releases are unsigned. Verify the matching .sha256 file before starting.

When Classic reports a write failure, choose a writable output filename, remove any failed queue entry if necessary, and press Render again. After three unsuccessful connection retries, check the original job before submitting a replacement.

Use the Windows shortcut, or launch the installed web command. The quick page accepts a single file or a batch (256 MiB per local file). Drop several files together for a batch, then save individual results. Use an authorized WAV for reliable timing. If FFmpeg is absent, desktop browser decoding of compressed formats depends on codec support and may change the sample rate. The classic page at /classic retains path-based previews, residual audition, cache cleanup, the queue and the optional Windows Colab bridge. The legacy panel and CLI help are primarily in Traditional Chinese. Keep the server on loopback. Close the Windows progress card or terminal to exit.

The source and pip editions download the selected Overtone or Apollo model to ~/.airrestore on demand. AIRRESTORE_HOME overrides that directory. The legacy local checkout with a private config can use its existing cache. AI cache entries include derived audio and metadata. Use the classic cache button or clear the cache subfolder after closing the app. Do not delete your originals. Windows uninstallation removes installed components, leaving personal exports and user cache separate.

The CLI accepts --model overtone (default), --model apollo and --model lew. The last requires an independently authorized matching file. Paid and monetized work must avoid the non-commercial option. Select a model and press Apply changes in Advanced after the first pass. On Windows, remove apollo-universal.ckpt while the app is closed to hide Lew. Builds omit it unless AIRRESTORE_INCLUDE_LEW=1. Never publish a non-commercial build as permissive software.

Use --cutoff for a known cutoff or --crossover for manual placement. Manual placement changes the protection around the boundary. Existing external Apollo integrations should specify --model apollo or --model lew consistently during import and render. Only import results for the selected engine. An imported result must match sample rate, channels, length and alignment. Previewing before a full render may use a different chunk context.

The standalone Colab notebook uses Google-hosted compute, uploads selected files and downloads weights from Hugging Face. Disconnect and delete the runtime afterwards. The separate legacy bridge needs google-colab-cli 0.8.0 under envs/colab on Windows and its own login. It can use compute units. Do not use this method if you have no approved quota. Public trial servers should use the isolated Space entry point, never the desktop API. See [Google's policy](https://policies.google.com/privacy) and [Hugging Face's policy](https://huggingface.co/privacy).

Pinokio scripts assume a compatible Python environment. Installation and opening inside the Pinokio app are pending validation. macOS packaging and native DAW plug-ins are future work.

## Desktop links

**Only download content you have the right to use and follow each platform’s terms of service.**

Choose a destination before pasting a public HTTP(S) URL under the drop zone. The folder choice lasts until the desktop server closes. The default is `~/Downloads/AirRestore`, configurable with `AIRRESTORE_OUTPUT`. Paste one or more URLs or type a URL and press Enter. Files and links enter a queue. Press Start to process them in order. The format is locked during a batch. A pause takes effect between tracks. Cancellation stops the current request at the next progress check. Failed items can be retried individually. Use links from trusted sources. Requests disclose your IP address to the site and its media hosts. The Space has no link endpoints.

Windows displays the size before importing a link. Allow about 42 MB for most providers and 86 MB for YouTube. An MP3 export also needs a 0.6 MB verified LAME package on first use. Each playlist has its own number and shows missing entries if the total is available. Cancelling a request closes the progress stream. Already running tool downloads may finish in the cache.

The first import retrieves [verified tools](dependencies.md#optional-link-tools) into `~/.airrestore/link-tools`. Windows downloads FFmpeg and, for YouTube, Deno. Allow about 300 MB of disk space for tools plus room for audio, temporary files and the model cache. Update yt-dlp checks PyPI for a stable version. Retry keeps the link in place. If access is private, restricted by region, paid, encrypted or requires sign-in, choose a different authorized file. No browser cookies or login prompts are used.

YouTube, YouTube Music, Bilibili, SoundCloud, Bandcamp, X, Twitch VOD, Vimeo and niconico are among the sites recognized by yt-dlp. Success depends on each stream. The niconico sample tested used encrypted HLS and was rejected. Recognized playlists, including YouTube URLs with a list parameter, request metadata before Start. A maximum of 500 entries is supported. Each track uses a separate restricted downloader. The downloader prefers the best audio-only stream. On sites offering only combined media it may temporarily fetch video too. FFmpeg copies the audio bitstream to Matroska Audio without re-encoding. Video and intermediate files are discarded. Multichannel sources are downmixed to stereo for processing. The original audio track retains its channels.

Limits are 20 minutes, 256 MiB for the download and 256 MiB for the decoded float WAV (about 11 min 39 s at 48 kHz stereo), 32–96 kHz and a 10-minute download timeout. Live streams are excluded. No protection bypass is offered. A fresh output folder contains `original.mka` and `AirRestore.mp3` (or WAV or FLAC if selected). The result shows the location. Even when automatic repair is skipped, link imports allow listening and export. Apply changes reuses the decoded audio in the browser. Save the new version with Download. The first export remains intact.

## Code signing policy

Current local installers are unsigned. No certificate or signing partner is claimed. Release owners must review dependencies, model rights, installer hashes and build provenance before distribution. Signing is disabled by default. The manual Windows workflow can request approval on a reviewed tag once eligible. Named authors, reviewers and approvers will be published before enabling signing.

