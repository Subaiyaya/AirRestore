# Contributing

Use Python 3.11 or 3.12 in a fresh environment with FFmpeg on PATH. Install with `python -m pip install -e ".[demo]"`. Run `python -m unittest discover -s tests -v`. The five local v1.3 checks require private fixtures and skip on a public checkout. Do not change thresholds to make a test pass. For CLI or DSP changes regenerate the standalone notebook with `python tools/notebook.py`.

Use deterministic synthetic audio, describe the source and license, and report cutoff, sample rate, alignment, true peak, hardware, cache status and observed regressions. Never upload songs, stems, private paths, credentials, runtimes or model weights. Keep screenshots anonymous. Test narrow screens, keyboard use and all three languages for UI changes.

Keep PRs focused. Describe the audible trade-off and reproduction steps. Contributions use the applicable license for each file, including CC BY-SA 4.0 for Apollo adaptations. See NOTICE.md. Report security issues privately through GitHub's private vulnerability reporting when enabled. If unavailable, request a private channel without posting details.


For desktop regression tests, run `python tools/demo.py --input-only` first. Install Playwright and Edge and run tests/quick_ui.js, tests/links_ui.js, tests/classic_failure.js and tests/ui_test.js with Node and an isolated local server URL. Pass the absolute path of docs/assets/demo_audio/before.wav as the second argument for the classic tests. Use a new AIRRESTORE_TEST_OUT directory. The failure test deliberately targets a temporary directory named like a WAV, checks polling stops, retries the same job and decodes the output.
