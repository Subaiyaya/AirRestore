# Demo provenance

AirRestore contributors · 2026 · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Credit AirRestore contributors, link this file and the license, and mark changes.

All sounds originate in [tools/demo.py](../../../tools/demo.py), from oscillators, seeded noise and envelopes. No samples, recordings, video downloads or commercial music were used. The eight-second stereo reference is synthesized at 44.1 kHz. A 4097-tap 15 kHz FIR produces before.wav. apollo.wav and overtone.wav are the aligned model baselines. after.wav uses the filtered Overtone difference with default processing. All clips are PCM24. See [credits](../../../NOTICE.md).

The comparison uses Welch power spectra (8192 samples) summed over both channels. High-band power in 15.5–20 kHz is relative to the synthetic reference. Low-band error in 80 Hz–14 kHz uses the difference from the filtered input divided by the reference band power. Display floor is −160 dB. The spectrogram shows the left channel with common scaling. Timings cover a single shared inference pass and the additional AirRestore render, excluding model loading. Hardware and framework versions affect results.

WAV files are deliberately excluded from version control. From an installed checkout, run `python tools/demo.py --input-only` to generate the reference and filtered input offline. To reproduce all outputs with the demo extra, run `python tools/demo.py` from the project root. This rewrites the five WAVs, comparison.png and metrics.json. Avoid overwriting files you want to keep.

