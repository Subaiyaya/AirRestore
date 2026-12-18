"""Generate a stereo loop from scratch, run Overtone and Apollo and compare."""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from scipy.signal import welch, butter, sosfilt, firwin, fftconvolve
from airrestore import pipeline as p
from airrestore.infer import ApolloRunner, OFFICIAL_SHA, measure_delay

SR = 44100
OUT = Path("docs/assets/demo_audio")
CUT = 15000


def compose():
    rng = np.random.default_rng(173)
    y = np.zeros((2, 8 * SR))

    def add(at, z, pan=0):
        i = int(SR * at)
        n = min(len(z), y.shape[1] - i)
        y[:, i:i+n] += z[:n] * np.sqrt([[1-pan], [1+pan]])

    t = np.arange(SR) / SR
    for bar, chord in enumerate([(50, 57, 60, 64), (46, 53, 57, 62),
                                 (53, 60, 64, 67), (48, 55, 62, 64)]):
        start = 2 * bar
        for beat in range(4):
            b = start + beat / 2
            kick = np.sin(2*np.pi*(52*t + 3.8*(1-np.exp(-40*t))))
            add(b, .68*kick*np.exp(-12*t))
            bass = 440*2**((chord[0]-81)/12)
            add(b+.12, .31*np.sin(2*np.pi*bass*t)*np.exp(-6*t)*(1-np.exp(-130*t)))
            if beat % 2:
                add(b, (.17*rng.normal(size=SR)+.28*np.sin(1190*t))*np.exp(-19*t))
            for k in range(2):
                noise = sosfilt(butter(3, 7100, 'highpass', fs=SR, output='sos'), rng.normal(size=SR))
                add(b+.25*k, .105*noise*np.exp(-(55 if k == 0 else 13)*t), .38*(-1)**k)
                note = chord[(beat*2+k+bar) % 4]
                f = 440*2**((note-69)/12)
                pad = sum(np.sin(2*np.pi*f*h*t)/h**1.5 for h in range(1, 10))
                add(b+.25*k, .22*pad*np.exp(-5*t)*(1-np.exp(-250*t)), .5*(-1)**beat)
    y[:, -4410:] *= np.linspace(1, 0, 4410)
    return (y * .76 / abs(y).max()).astype('f')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-only", action="store_true",
                        help="Generate reference.wav and before.wav without downloading weights")
    args = parser.parse_args()
    torch.set_num_threads(min(torch.get_num_threads(), 4))
    OUT.mkdir(parents=True, exist_ok=True)
    ref = compose()
    x = fftconvolve(ref, firwin(4097, CUT, fs=SR)[None], mode='same', axes=-1)
    for name, a in [('reference', ref), ('before', x)]:
        sf.write(OUT/f'{name}.wav', a.T, SR, subtype='PCM_24')
    if args.input_only:
        return
    import matplotlib.pyplot as plt
    x, _ = p.audio_io.decode(OUT/'before.wav')
    cfg = p.load_config()
    runner = p.make_runner(cfg)
    ai, meta = p.ai_stage(x, SR, runner)
    sf.write(OUT/'overtone.wav', ai.T, SR, subtype='PCM_24')
    apollo = p.make_runner(p.load_config('apollo'))
    y, _ = p.ai_stage(x, SR, apollo)
    sf.write(OUT/'apollo.wav', y.T, SR, subtype='PCM_24')
    t = time.perf_counter()
    stats = p.render_file(OUT/'before.wav', OUT/'after.wav', {}, None, cfg, model_out=(ai, meta))
    result = dict(sha256=p.OT_SHA, baseline_sha256=OFFICIAL_SHA, device=torch.cuda.get_device_name(0) if runner.device=='cuda' else 'CPU',
                  torch=str(torch.__version__), ai_s=meta['ai_seconds'], extra_render_s=round(time.perf_counter()-t, 3),
                  cutoff_hz=stats['cutoff_hz'], crossover_hz=stats['crossover_hz'], gain_db=stats['gain_db'])
    f, base = welch(ref, SR, nperseg=8192)
    high = (f>=15500) & (f<20000)
    low = (f>=80) & (f<14000)
    fig, ax = plt.subplots(1, 4, figsize=(15, 3.8), sharey=True, layout="constrained")
    fig.set_facecolor('#101722')
    for panel, name in zip(ax, ('before', 'apollo', 'overtone', 'after')):
        a, _ = p.audio_io.decode(OUT/f'{name}.wav')
        from scipy.signal import spectrogram
        freq, sec, spec = spectrogram(a[0], SR, nperseg=1024, noverlap=768)
        im = panel.pcolormesh(sec, freq/1000, 10*np.log10(spec + 1e-16), cmap="magma",
                              shading="auto", vmin=-115, vmax=-55, rasterized=True)
        panel.axhline(15, color="#78edda", ls="--", lw=1)
        panel.set(title={"before":"Input / 15 kHz", "apollo":"Apollo / full output",
                         "overtone":"Overtone / aligned", "after":"AirRestore / residual"}[name], xlabel="Time (s)", ylim=(0,22.05))
        panel.tick_params(colors="white")
        panel.title.set_color("white")
        panel.xaxis.label.set_color("white")
        power = welch(a, SR, nperseg=8192)[1]
        error = welch(a-x, SR, nperseg=8192)[1]
        ratio = lambda v: round(float(10*np.log10(max(v, 1e-16))), 2)
        result[name] = dict(high_db_vs_reference=ratio(power[:,high].sum()/base[:,high].sum()),
                            low_error_db_vs_input=ratio(error[:,low].sum()/base[:,low].sum()),
                            lag_samples=int(measure_delay(x,a)[0]))
    ax[0].set_ylabel("Frequency (kHz)", color="white")
    cb = fig.colorbar(im, ax=ax, shrink=.9)
    cb.ax.tick_params(colors="white")
    cb.set_label("PSD (dB/Hz)", color="white")
    fig.savefig(OUT/"comparison.png", dpi=130)
    report = json.dumps(result, indent=2, default=float)
    print(report)
    (OUT/'metrics.json').write_text(report+'\n', encoding='utf8')


if __name__ == '__main__':
    main()

