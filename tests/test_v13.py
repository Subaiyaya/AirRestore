"""以專案既有無損參考與本機 Apollo 結果驗證，不呼叫遠端。"""
import unittest
from pathlib import Path
import numpy as np
from scipy.signal import welch
from airrestore import pipeline as p
from verify_airrestore import check

ROOT = Path(__file__).resolve().parents[1]
R = ROOT/'runs/20261215-astra_opt'


def spectrum(x, sr):
    f, power = welch(x, sr, nperseg=32768)
    return lambda a,b: power[:, (f>=a)&(f<b)].mean(axis=1)


def process(path, model=None, cut=None):
    x,s = p.audio_io.decode(str(path))
    c = cut or p.detect.detect_cutoff(x,s)['cutoff_hz']
    if model:
        ai,_ = p.audio_io.decode(str(model))
    else:
        # Immutable model fixtures, so the UI can purge its inference cache.
        ai,_ = p.audio_io.decode(ROOT/'runs/20261216-v13'/(path.name+'.apollo.wav'))
    y = p.mix_stage(x,s,ai,{},p.detect.auto_crossover(c),cutoff_hz=c)
    return x,y,s,c


class HighBand(unittest.TestCase):
    @unittest.skipUnless((R/'cut1.wav').is_file(), "private v1.3 fixture unavailable")
    def test_seam_bump(self):
        """在 16 kHz 實曲修復檔加上寬 75 Hz 的 +12 dB 凸起。"""
        from scipy.signal.windows import tukey
        x, sr = p.audio_io.decode(R/'cut1.wav')
        y, rate = p.audio_io.decode(ROOT/'runs/20261216-v13/cut1.wav')
        self.assertEqual(sr, rate)
        cut = 16000
        self.assertTrue(check(x, y, sr, cut)['passed'])
        n = y.shape[1]
        f = np.fft.rfftfreq(n, 1/sr)
        mask = (f >= cut+25) & (f < cut+100)
        band = np.fft.irfft(np.fft.rfft(y) * mask, n=n)
        # 只淡化注入量的兩端，避免硬切使其他頻帶也出錯。
        boosted = y + (10**(12/20)-1) * band * tukey(n, .04)
        result = check(x, boosted, sr, cut)
        self.assertFalse(result['passed'])
        self.assertEqual(result['failures'], ['過渡區凸起'])
        self.assertGreater(result['seam_max_db'], 9)
        self.assertEqual(result['seam_bump_width_hz'], 75)

    @unittest.skipUnless((R/'newai0.wav').is_file(), "private v1.3 fixture unavailable")
    def test_seam(self):
        for i,c in enumerate((15000,16000)):
            with self.subTest(cut=c):
                x,y,s,_=process(R/f'cut{i}.wav',R/f'newai{i}.wav',c)
                ref=p.audio_io.decode(str(R/f'dry{i}.wav'))[0][:,5*s:17*s]*.65
                a,b=spectrum(y,s),spectrum(ref,s)
                gap=10*np.log10(a(c+25,c+75)/b(c+25,c+75))
                self.assertLess(np.max(abs(gap)),6,gap)
                self.assertTrue(check(x,y,s,c)['passed'])

    @unittest.skipUnless((ROOT/'runs/20261216-v13/ref_opus128.opus.apollo.wav').is_file(), "private v1.3 fixture unavailable")
    def test_opus_top(self):
        x,y,s,c=process(ROOT/'tests/ref_opus128.opus')
        ref,t=p.audio_io.decode(str(ROOT/'tests/ref_fullband.wav'))
        a,b=spectrum(y,s),spectrum(ref,t)
        e=np.linspace(20300,21900,4)
        gaps=[10*np.log10(a(l,h).mean()/b(l,h).mean()) for l,h in zip(e,e[1:])]
        self.assertLess(max(abs(np.array(gaps))),4,gaps)
        self.assertLess(max(gaps),2)
        result=check(x,y,s,c)
        self.assertTrue(result['passed'])
        self.assertFalse(result['top_warning'])

    def test_default_wav_bypass(self):
        import tempfile
        import soundfile as sf
        x = np.random.default_rng(7).normal(0,.08,(2,44100)).astype('f')
        with tempfile.TemporaryDirectory() as d:
            path,out = Path(d)/'x.wav', Path(d)/'out.wav'
            sf.write(path,x.T,44100,subtype='FLOAT')
            stats=p.render_file(path,out,{},self.fail,p.load_config())
            self.assertTrue(stats['bypassed'])
            np.testing.assert_array_equal(p.audio_io.decode(out)[0],x)

    def test_sweep(self):
        for sr in (44100,48000):
            ref = np.random.default_rng(347).normal(0,.055,(2,sr*3)).astype('f')
            model = p.to_model_sr(ref,sr)
            f = np.fft.rfftfreq(ref.shape[1],1/sr)
            a = spectrum(ref,sr)
            for c in (14250,15500,17253,18600,19500):
                with self.subTest(sr=sr,c=c):
                    x = np.fft.irfft(np.fft.rfft(ref)*(f<c)).astype('f')
                    y = p.mix_stage(x,sr,model,{},p.detect.auto_crossover(c),cutoff_hz=c)
                    result = check(x,y,sr,c)
                    b = spectrum(y,sr)
                    cells = np.array([10*np.log10(b(l,l+25)/a(l,l+25))
                                      for l in range(c,c+400,25)])
                    print(sr,c,round(result['low_null_db'],2),cells.min(),cells[1:].min(),
                          cells.max(),25*(cells < -9).sum(0))
                    self.assertLessEqual(result['low_null_db'],-85)
                    self.assertEqual(result['lag_samples'],0)
                    self.assertGreater(cells.min(),-35)
                    self.assertGreater(cells[1:].min(),-5)
                    self.assertLess(cells.max(),3)
                    self.assertLessEqual(25*(cells < -9).sum(0).max(),25)
                    self.assertTrue(result['passed'],result)

    @unittest.skipUnless((R/'new4.wav').is_file(), "private v1.3 fixture unavailable")
    def test_old_outputs_alert(self):
        for i,c in enumerate((15000,16000)):
            x,s=p.audio_io.decode(R/f'cut{i}.wav')
            y,_=p.audio_io.decode(R/f'newcut{i}.wav')
            self.assertIn("過渡區凹陷",check(x,y,s,c)['failures'])
        x,s=p.audio_io.decode(ROOT/'tests/ref_opus128.opus')
        y,_=p.audio_io.decode(R/'new4.wav')
        self.assertTrue(check(x,y,s)['top_warning'])

    @unittest.skipUnless((ROOT/'runs/20261216-v13/ref_tilt_aac128.m4a.apollo.wav').is_file(), "private v1.3 fixture unavailable")
    def test_tilt(self):
        _,y,s,_=process(ROOT/'tests/ref_tilt_aac128.m4a')
        ref,t=p.audio_io.decode(str(ROOT/'tests/ref_tilt_fullband.wav'))
        a,b=spectrum(y,s),spectrum(ref,t)
        for l in range(17000,22000,1000):
            self.assertLessEqual(10*np.log10(a(l,l+1000).mean()/b(l,l+1000).mean()),2)
