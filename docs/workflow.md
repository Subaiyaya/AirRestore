# Local and hosted workflows

## Windows setup

The two 1.4.1 public editions include models, the UI and a bootstrapper. Setup uses Windows PowerShell and the system ZIP library to extract a SHA-256 checked Python download. First launch downloads versioned wheels directly to the user's machine. Allow at least 2 GB of free disk space for CPU or 12 GB for GPU during provisioning. Download details and upstream license links are in [dependencies](dependencies.md). A failed setup or download can be retried by starting it again. Keep the computer online until the local web page opens. The desktop app can then run offline. Uninstall removes its private AirRestoreRuntime folder. Do not save personal data there.

The public versions install side by side with older local test builds. Uninstall the old test build separately if it is no longer needed. The private Lew builds use distinct app IDs and folders, show a non-commercial restriction and never enter public release staging. Windows releases are unsigned. Verify the matching .sha256 file before starting.

When Classic reports a write failure, choose a writable output filename, remove any failed queue entry if necessary, and press Render again. After three unsuccessful connection retries, check the original job before submitting a replacement.

Use the Windows shortcut, or launch the installed web command. The quick page accepts a single file or a batch (256 MiB per local file). Drop several files together for a batch, then save individual results. Use an authorized WAV for reliable timing. If FFmpeg is absent, desktop browser decoding of compressed formats depends on codec support and may change the sample rate. The classic page at /classic retains path-based previews, residual audition, cache cleanup, the queue and the optional Windows Colab bridge. The legacy panel and CLI help are primarily in Traditional Chinese. Keep the server on loopback. Close the console to exit.

The source and pip editions download the selected Overtone or Apollo model to ~/.airrestore on demand. AIRRESTORE_HOME overrides that directory. The legacy local checkout with a private config can use its existing cache. AI cache entries include derived audio and metadata. Use the classic cache button or clear the cache subfolder after closing the app. Do not delete your originals. Windows uninstallation removes installed components, leaving personal exports and user cache separate.

The CLI accepts --model overtone (default), --model apollo and --model lew. The last requires an independently authorized matching file. Paid and monetized work must avoid the non-commercial option. Select a model and press Apply changes in Advanced after the first pass. On Windows, remove apollo-universal.ckpt while the app is closed to hide Lew. Builds omit it unless AIRRESTORE_INCLUDE_LEW=1. Never publish a non-commercial build as permissive software.

Use --cutoff for a known cutoff or --crossover for manual placement. Manual placement changes the protection around the boundary. Existing external Apollo integrations should specify --model apollo or --model lew consistently during import and render. Only import results for the selected engine. An imported result must match sample rate, channels, length and alignment. Previewing before a full render may use a different chunk context.

The standalone Colab notebook uses Google-hosted compute, uploads the chosen file and downloads weights from Hugging Face. Disconnect and delete the runtime afterwards. The separate legacy bridge needs google-colab-cli 0.8.0 under envs/colab on Windows and its own login. It can use compute units. Do not use this method if you have no approved quota. Public trial servers should use the isolated Space entry point, never the desktop API. See [Google's policy](https://policies.google.com/privacy) and [Hugging Face's policy](https://huggingface.co/privacy).

Pinokio scripts assume a compatible Python environment. Installation and opening inside the Pinokio app are pending validation. macOS packaging and native DAW plug-ins are future work.

## Code signing policy

Current local installers are unsigned. No certificate or signing partner is claimed. Release owners must review dependencies, model rights, installer hashes and build provenance before distribution. Signing is disabled by default. The manual Windows workflow can request approval on a reviewed tag once eligible. Named authors, reviewers and approvers will be published before enabling signing.

