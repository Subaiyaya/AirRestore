# Distribution inventory · Windows x64

2026-12-18. Snapshot of installed distribution metadata, including build tools and optional demo packages. Platform wheel contents vary. Read each distribution’s included license, notices and bundled-library exceptions before redistribution. Third-party binaries retain their own terms.

## Python 3.11 · CPU, plotting and packaging

| Package | Version | License |
|---|---|---|
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 |
| [contourpy](https://pypi.org/project/contourpy/1.3.3/) | 1.3.3 | BSD 3-Clause License |
| [cycler](https://pypi.org/project/cycler/0.12.1/) | 0.12.1 | BSD-3-Clause |
| [filelock](https://pypi.org/project/filelock/4.6.2/) | 4.6.2 | MIT |
| [fonttools](https://pypi.org/project/fonttools/4.69.1/) | 4.69.1 | MIT |
| [fsspec](https://pypi.org/project/fsspec/2026.9.0/) | 2026.9.0 | BSD-3-Clause |
| [Jinja2](https://pypi.org/project/Jinja2/3.1.6/) | 3.1.6 | BSD-3-Clause |
| [kiwisolver](https://pypi.org/project/kiwisolver/1.5.1/) | 1.5.1 | BSD-3-Clause |
| [MarkupSafe](https://pypi.org/project/MarkupSafe/3.0.4/) | 3.0.4 | BSD-3-Clause |
| [matplotlib](https://pypi.org/project/matplotlib/3.11.2/) | 3.11.2 | Matplotlib (PSF-based) |
| [mpmath](https://pypi.org/project/mpmath/1.3.0/) | 1.3.0 | BSD-3-Clause |
| [networkx](https://pypi.org/project/networkx/3.6.1/) | 3.6.1 | BSD-3-Clause |
| [numpy](https://pypi.org/project/numpy/2.4.6/) | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| [packaging](https://pypi.org/project/packaging/26.4/) | 26.4 | Apache-2.0 OR BSD-2-Clause |
| [pillow](https://pypi.org/project/pillow/13.0.0/) | 13.0.0 | MIT-CMU |
| [pip](https://pypi.org/project/pip/26.3.1/) | 26.3.1 | MIT |
| [pycparser](https://pypi.org/project/pycparser/3.12/) | 3.12 | BSD-3-Clause |
| [pyparsing](https://pypi.org/project/pyparsing/3.3.4/) | 3.3.4 | MIT |
| [python-dateutil](https://pypi.org/project/python-dateutil/4.0.0/) | 4.0.0 | BSD-3-Clause |
| [scipy](https://pypi.org/project/scipy/1.17.1/) | 1.17.1 | BSD-3-Clause + bundled notices |
| [setuptools](https://pypi.org/project/setuptools/84.2.1/) | 84.2.1 | MIT |
| [soundfile](https://pypi.org/project/soundfile/0.14.0/) | 0.14.0 | BSD 3-Clause License |
| [sympy](https://pypi.org/project/sympy/1.14.0/) | 1.14.0 | BSD-3-Clause |
| [torch](https://pypi.org/project/torch/2.16.0/) | 2.16.0 | Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND ISC AND MIT AND Zlib |
| [typing_extensions](https://pypi.org/project/typing_extensions/4.16.0/) | 4.16.0 | PSF-2.0 |
| [tzdata](https://pypi.org/project/tzdata/2026.6/) | 2026.6 | Apache-2.0 |
| [wheel](https://pypi.org/project/wheel/0.48.0/) | 0.48.0 | MIT |

The Windows installer downloads the [CPython embeddable distribution](https://www.python.org/downloads/release/python-3119/) under the PSF license and bundled notices (including OpenSSL). Its Apollo weights and adaptation are CC BY-SA 4.0, see [attribution](../NOTICE.md). PyTorch CUDA wheels additionally include NVIDIA runtime libraries subject to their [separate terms](https://docs.nvidia.com/cuda/eula/index.html). Do not infer a redistribution grant for every binary from the framework license alone.

[SoundFile](https://python-soundfile.readthedocs.io/) ships [libsndfile 1.2.2](https://github.com/libsndfile/libsndfile/releases/tag/1.2.2) under LGPL-2.1-or-later. Preserve COPYING and the ability to replace the DLL. Include matching source and build material when redistributing. NumPy and SciPy wheels contain additional libraries including OpenBLAS and runtime components. Keep all license directories. [FFmpeg](https://ffmpeg.org/legal.html) is an optional external executable under LGPL or GPL depending on build and is not bundled.

## Optional legacy Windows bridge · Python 3.13

This separate interpreter is neither installed by pip install . nor included in installers. It contains GPL software (html2text). Do not bundle the environment.

| Package | Version | License |
|---|---|---|
| [annotated-doc](https://pypi.org/project/annotated-doc/0.0.7/) | 0.0.7 | MIT |
| [annotated-types](https://pypi.org/project/annotated-types/0.8.0/) | 0.8.0 | MIT |
| [attrs](https://pypi.org/project/attrs/26.1.0/) | 26.1.0 | MIT |
| [certifi](https://pypi.org/project/certifi/2026.11.20/) | 2026.11.20 | MPL-2.0 |
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 |
| [charset-normalizer](https://pypi.org/project/charset-normalizer/3.5.3/) | 3.5.3 | MIT |
| [click](https://pypi.org/project/click/8.5.1/) | 8.5.1 | BSD-3-Clause |
| [colorama](https://pypi.org/project/colorama/0.4.6/) | 0.4.6 | BSD-3-Clause |
| [cryptography](https://pypi.org/project/cryptography/50.0.2/) | 50.0.2 | Apache-2.0 OR BSD-3-Clause |
| [fastjsonschema](https://pypi.org/project/fastjsonschema/2.22.3/) | 2.22.3 | BSD-3-Clause |
| [filelock](https://pypi.org/project/filelock/4.3.2/) | 4.3.2 | MIT |
| [google-auth](https://pypi.org/project/google-auth/2.63.1/) | 2.63.1 | Apache 2.0 |
| [google-auth-oauthlib](https://pypi.org/project/google-auth-oauthlib/1.6.0/) | 1.6.0 | Apache 2.0 |
| [google-colab-cli](https://pypi.org/project/google-colab-cli/0.8.0/) | 0.8.0 | Apache-2.0 |
| [html2text](https://pypi.org/project/html2text/2025.4.15/) | 2025.4.15 | GPL-3.0-or-later |
| [idna](https://pypi.org/project/idna/3.20/) | 3.20 | BSD-3-Clause |
| [jaraco.classes](https://pypi.org/project/jaraco.classes/3.4.0/) | 3.4.0 | MIT License |
| [jaraco.context](https://pypi.org/project/jaraco.context/6.1.2/) | 6.1.2 | MIT |
| [jaraco.functools](https://pypi.org/project/jaraco.functools/4.6.0/) | 4.6.0 | MIT |
| [jsonschema](https://pypi.org/project/jsonschema/4.26.0/) | 4.26.0 | MIT |
| [jsonschema-specifications](https://pypi.org/project/jsonschema-specifications/2025.9.1/) | 2025.9.1 | MIT |
| [jupyter-mimetypes](https://pypi.org/project/jupyter-mimetypes/0.2.0/) | 0.2.0 | BSD 3-Clause License |
| [jupyter_client](https://pypi.org/project/jupyter_client/8.10.0/) | 8.10.0 | BSD 3-Clause License |
| [jupyter_core](https://pypi.org/project/jupyter_core/5.9.1/) | 5.9.1 | BSD-3-Clause |
| [jupyter_kernel_client](https://pypi.org/project/jupyter_kernel_client/0.9.0/) | 0.9.0 | BSD 3-Clause License |
| [keyring](https://pypi.org/project/keyring/25.7.0/) | 25.7.0 | MIT |
| [markdown-it-py](https://pypi.org/project/markdown-it-py/4.3.0/) | 4.3.0 | MIT License |
| [mdurl](https://pypi.org/project/mdurl/0.1.2/) | 0.1.2 | MIT License |
| [more-itertools](https://pypi.org/project/more-itertools/11.2.1/) | 11.2.1 | MIT |
| [nbformat](https://pypi.org/project/nbformat/5.11.1/) | 5.11.1 | BSD 3-Clause License |
| [oauthlib](https://pypi.org/project/oauthlib/4.0.1/) | 4.0.1 | BSD-3-Clause |
| [packaging](https://pypi.org/project/packaging/26.4/) | 26.4 | Apache-2.0 OR BSD-2-Clause |
| [platformdirs](https://pypi.org/project/platformdirs/4.14.9/) | 4.14.9 | MIT |
| [prompt_toolkit](https://pypi.org/project/prompt_toolkit/3.0.53/) | 3.0.53 | BSD-3-Clause |
| [pyarrow](https://pypi.org/project/pyarrow/26.0.1/) | 26.0.1 | Apache-2.0 |
| [pyasn1](https://pypi.org/project/pyasn1/0.6.5/) | 0.6.5 | BSD-2-Clause |
| [pyasn1_modules](https://pypi.org/project/pyasn1_modules/0.4.2/) | 0.4.2 | BSD-2-Clause |
| [pycparser](https://pypi.org/project/pycparser/3.12/) | 3.12 | BSD-3-Clause |
| [pydantic](https://pypi.org/project/pydantic/2.14.4/) | 2.14.4 | MIT |
| [pydantic_core](https://pypi.org/project/pydantic_core/2.50.5/) | 2.50.5 | MIT |
| [Pygments](https://pypi.org/project/Pygments/2.21.0/) | 2.21.0 | BSD-2-Clause |
| [python-dateutil](https://pypi.org/project/python-dateutil/4.0.0/) | 4.0.0 | BSD-3-Clause |
| [pywin32-ctypes](https://pypi.org/project/pywin32-ctypes/0.2.3/) | 0.2.3 | BSD-3-Clause |
| [pyzmq](https://pypi.org/project/pyzmq/27.3.0/) | 27.3.0 | BSD-3-Clause |
| [referencing](https://pypi.org/project/referencing/0.37.0/) | 0.37.0 | MIT |
| [requests](https://pypi.org/project/requests/2.34.2/) | 2.34.2 | Apache-2.0 |
| [requests-oauthlib](https://pypi.org/project/requests-oauthlib/2.0.0/) | 2.0.0 | ISC |
| [rich](https://pypi.org/project/rich/15.0.0/) | 15.0.0 | MIT |
| [rpds-py](https://pypi.org/project/rpds-py/2026.9.1/) | 2026.9.1 | MIT |
| [shellingham](https://pypi.org/project/shellingham/1.5.4/) | 1.5.4 | ISC License |
| [tornado](https://pypi.org/project/tornado/6.6.1/) | 6.6.1 | Apache-2.0 |
| [traitlets](https://pypi.org/project/traitlets/5.16.1/) | 5.16.1 | BSD 3-Clause License |
| [typer](https://pypi.org/project/typer/0.29.3/) | 0.29.3 | MIT |
| [typing-inspection](https://pypi.org/project/typing-inspection/0.4.5/) | 0.4.5 | MIT |
| [typing_extensions](https://pypi.org/project/typing_extensions/4.16.0/) | 4.16.0 | PSF-2.0 |
| [tzdata](https://pypi.org/project/tzdata/2026.6/) | 2026.6 | Apache-2.0 |
| [urllib3](https://pypi.org/project/urllib3/2.8.0/) | 2.8.0 | MIT |
| [wcwidth](https://pypi.org/project/wcwidth/0.9.5/) | 0.9.5 | MIT License |
| [websocket-client](https://pypi.org/project/websocket-client/1.9.2/) | 1.9.2 | Apache-2.0 |

## Development

Playwright (Apache-2.0) and Edge are external UI test tools. Both editions use Inno Setup 6.4.3 under the Inno Setup [license](https://github.com/jrsoftware/issrc/blob/is-6_4_3/license.txt). GitHub Actions, Pinokio, Colab and Spaces remain independent services or tools with their own terms. Overtone code and base weights are Apache-2.0.

GPU package differences include torch 2.6.0+cu124, SymPy 1.13.1 and no setuptools requirement. See vendor license files before redistribution.

[safetensors 0.8.0](https://pypi.org/project/safetensors/0.8.0/) is Apache-2.0. Overtone base code and weights are now required by default. See NOTICE.md for the optional non-commercial Lew build.

## MP3 encoding

Use libmp3lame 3.100 with lowpass disabled, experimental Y disabled, 320 kbps CBR and explicit gapless metadata. Windows downloads the [conda-forge package](https://conda.anaconda.org/conda-forge/win-64/lame-3.100-hcfcfb64_1003.tar.bz2) on first MP3 use (~0.6 MB). The archive and DLL are SHA-256 pinned in mp3.py. The library and its LGPL notice are cached in the codecs directory. On Linux or macOS install libmp3lame separately. No third-party encoder is bundled.

## Windows 1.6.1

The installer contains no third-party runtime binaries. During setup the embedded CPython ZIP is fetched from python.org. At first launch the selected wheels are downloaded directly from files.pythonhosted.org and, for the GPU edition, download-r2.pytorch.org. Check windows/wheels.json (wheels.json after installation) for exact URLs, versions and SHA-256 values. The user's extracted wheels retain upstream license files, including libsndfile COPYING. The installer never republishes the download cache. GPU users should review the [CUDA 12.4.1 terms](https://docs.nvidia.com/cuda/archive/12.4.1/eula/index.html) and [cuDNN 9.1 terms](https://docs.nvidia.com/deeplearning/cudnn/backend/v9.1.0/reference/eula.html). Choose CPU if you do not want those components. Local files work offline after first launch while shared models and runtime files are intact. Link imports require additional network access.

## Startup checks

Both public editions fetch or reuse the unmodified official models listed in [NOTICE](../NOTICE.md). On startup the desktop checks the SHA-256 of the two shared files, the installed runtime tree and cached link tools. Model files and the initial tools are checked against application pins. For the runtime and future tool updates, a local tree digest is recorded after unpacking verified upstream downloads. This detects corruption, not an attacker who replaces both data and local verification records. A fresh runtime records SHA-256 from the extracted bytes while writing each file, checks the installed paths and sizes, and verifies the full tree from disk on later starts. The program retrieves replacements for damaged files before use. If repair fails, check connectivity and free space and restart. Optional tool failures leave local file processing available. Derived audio is verified on demand, then recomputed from the input if needed.

## Optional link tools

Desktop link support fetches the upstream [yt-dlp](https://pypi.org/project/yt-dlp/) 2026.12.12 wheel (Unlicense) and [yt-dlp-ejs](https://github.com/yt-dlp/ejs) 0.9.0 (Unlicense, MIT and ISC). Windows also retrieves [imageio-ffmpeg](https://pypi.org/project/imageio-ffmpeg/) 0.8.2 for its Gyan FFmpeg 9.0.2 GPLv3 build and [Deno](https://github.com/denoland/deno) 2.9.9 (MIT, npm @deno/win32-x64) for YouTube. These programs run separately on the user's machine. No binaries from these packages ship in the installers. See [FFmpeg licensing](https://ffmpeg.org/legal.html) before redistribution.

Initial downloads are pinned by SHA-256 (Deno by SHA-512) in airrestore/link_tools.py. The Update yt-dlp button explicitly trusts the latest stable PyPI yt-dlp metadata and the matching EJS dependency. It checks wheel hashes against PyPI and tests imports before switching versions. This is integrity checking, not an independent signature. The tool cache lives under AIRRESTORE_HOME/link-tools. Remove it with the program closed to reset. On non-Windows systems install FFmpeg and Deno on PATH separately.
