# Attribution and scope

AirRestore's original software and documentation are MIT licensed. Exceptions follow.

* **Apollo** by Kai Li and Yi Luo, [JusperLee/Apollo](https://github.com/JusperLee/Apollo), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The adapted airrestore/apollo_model.py remains under that license. AirRestore inlines a minimal base class, removes hub and training dependencies, reuses a Hann window and adjusts inference. See airrestore/APOLLO_LICENSE.txt. Retain attribution, change notices, license and disclaimer when sharing. Share adaptations under the same or a compatible license.
* [Official checkpoint](https://huggingface.co/JusperLee/Apollo/tree/c68bd80fdd9c0d93d2f4a833cb154624f660a561) by the same authors, CC BY-SA 4.0 per the model card. Downloaded separately or imported from a previous installation, unchanged on disk. Only the inference tensors are read. The source tree and pip wheel contain no checkpoints. See below for separate Windows binary terms.
* Original synthetic demonstration audio and plots in docs/assets/demo_audio are released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) by AirRestore contributors. See docs/assets/demo_audio/SOURCES.md.

No endorsement by the authors or platforms is implied. These licenses confer no rights to third-party recordings, datasets or compositions. Check rights to your inputs and intended uses independently.


## Visual assets

AirRestore contributors release the original artwork and synthetic demonstrations in docs/assets and airrestore/web/art under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Credit the project, link to this notice and identify changes. The wordmark uses outlined Noto Sans JP Bold ([SIL OFL 1.1](https://github.com/google/fonts/blob/main/ofl/notosansjp/OFL.txt)). No reference photographs or original font binaries are distributed.

## Windows distribution

Setup includes application sources, artwork and models. Setup fetches the unmodified CPython runtime from python.org. On first launch, your computer retrieves pinned wheels directly from PyPI and, for CUDA, PyTorch. NVIDIA and libsndfile libraries are not distributed in the AirRestore installers. Their own terms apply. See dependencies.md and the notices provided by those wheels. Installed libraries under AirRestoreRuntime can be replaced. The private Lew variant is never part of public artifacts.

### Unmodified model files in both public installers

* **Apollo** · Kai Li and Yi Luo, *Apollo: Band-sequence Modeling for High-Quality Music Restoration in Compressed Audio*. [pytorch_model.bin, revision c68bd80](https://huggingface.co/JusperLee/Apollo/blob/c68bd80fdd9c0d93d2f4a833cb154624f660a561/pytorch_model.bin), installed as `apollo-c68bd80.bin`. [CC BY-SA 4.0 legal text](https://creativecommons.org/licenses/by-sa/4.0/legalcode) included in `airrestore/APOLLO_LICENSE.txt`. SHA-256 `99d9af7f1ff20e63c393035513a655392818d66b4d7fc23d658175c1f15e8d76`.
* **Overtone base** · Overtone contributors ([fakerybakery](https://github.com/fakerybakery/overtone), model published by [mrfakename](https://huggingface.co/mrfakename/overtone)). [overtone-base.safetensors, revision 332819d](https://huggingface.co/mrfakename/overtone/blob/332819db0abdbb45bfcbf24c2b83fd90cc3891d9/overtone-base.safetensors). [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) included in `airrestore/OVERTONE_LICENSE.txt`. SHA-256 `bddbe8fb925fbce7f14025acc6b1fee1a866a19a753e3f6aa68e6af3ffba0ad2`.

Both files are byte-for-byte copies of the cited upstream weights. AirRestore changes the inference code as described in this notice. It does not train, fine-tune or modify the distributed weights. The source ZIP and Python wheel omit both models.

### Optional link tools

The desktop app separately downloads [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense) and [yt-dlp-ejs](https://github.com/yt-dlp/ejs) (Unlicense, MIT and ISC) on first link use or explicit update. On Windows first use also retrieves the Gyan GPLv3 build of [FFmpeg](https://ffmpeg.org/legal.html) from imageio-ffmpeg, and YouTube links use [Deno](https://github.com/denoland/deno) (MIT). These tools are not bundled. See [optional link tools](docs/dependencies.md#optional-link-tools) or dependencies.md in the installation folder.

## Overtone (default)

The ot_blocks, ot_models, ot_spectral and ot_inference modules and overtone-base.json are adapted from [fakerybakery/overtone](https://github.com/fakerybakery/overtone/tree/61fa5b7069d7b17a7230debda6c37b4e92a8534e) and [mrfakename/overtone](https://huggingface.co/mrfakename/overtone/tree/332819db0abdbb45bfcbf24c2b83fd90cc3891d9), Apache License 2.0. See airrestore/OVERTONE_LICENSE.txt. Imports and local loading were adapted, hub and file I/O removed, and progress/cancellation added. The original base weights are unchanged. The runtime uses safetensors (Apache-2.0).

## Lew Universal · non-commercial only

Only a separate private build can contain Lew's Universal model, credited to Lew on [deton24's release page](https://github.com/deton24/Lew-s-vocal-enhancer-for-Apollo-by-JusperLee/releases/tag/uni). Identical SHA-256 11433256eca90143d32f1108d156ac756fd0201fbc69e5f736def4062fb52186. The [Sucial/MSST-WebUI mirror](https://huggingface.co/Sucial/MSST-WebUI/blob/90b617b15bd0dc0b784f3d361faca1b51173fe44/All_Models/single_stem_models/apollo_model_uni.ckpt) labels the collection [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), attribution, non-commercial, share alike. An [older collection card](https://huggingface.co/Sucial/MSST-WebUI/raw/55155c4e2f99d0ca94d24fce88d6dc25711a9252/README.md) said MIT. No independent license from Lew has been verified. The mirror's authority to license this specific file remains unresolved. Do not redistribute this build pending clarification. For paid or monetized work, use a cleared alternative. Rights holders may request immediate removal through the repository issue tracker. Builds without this file remain available via the build option.
