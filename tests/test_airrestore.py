"""Local regression suite. No network, no cloud credentials, no shared cache."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf
from scipy.signal import firwin, fftconvolve, resample_poly

from airrestore import pipeline as p, audio_io, detect, post, server
from airrestore.infer import ApolloRunner, measure_delay
from verify_airrestore import check


class Regression(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inp = str(self.root/"input.wav")
        self.out = str(self.root/"output.wav")
        self.s = 44100
        self.x = np.random.default_rng(757).normal(0,.08,(2,self.s)).astype('f')
        self.cfg = p.load_config()

    def cut(self, hz):
        taps = firwin(2049,hz,fs=self.s)
        return fftconvolve(self.x,taps[None,:],mode="same",axes=-1).astype("f")

    def bypass(self,x):
        sf.write(self.inp,x.T,self.s,subtype="FLOAT")
        st=p.render_file(self.inp,self.out,{"format":"wav32f"},self.fail,self.cfg)
        self.assertTrue(st["bypassed"])
        np.testing.assert_array_equal(audio_io.decode(self.out)[0],x)
        self.assertEqual(st["ai_seconds"],0)

    def test_fullband(self):
        self.bypass(self.x)
        self.assertTrue(check(self.x,self.x,self.s,fullband=True)["passed"])
        self.assertFalse(check(self.x,self.x*.9,self.s,fullband=True)["passed"])

    def test_silence_and_short(self):
        for z in [self.x[:,:1],self.x[:,:53],np.zeros_like(self.x)]:
            self.bypass(z)

    def test_tone_and_gradual_rolloff(self):
        f=np.fft.rfftfreq(self.s,1/self.s)
        for z in [np.sin(2*np.pi*15300*np.arange(self.s)/self.s),
                  np.fft.irfft(np.fft.rfft(self.x)*np.exp(-(f/14000)**5),n=self.s)]:
            self.assertFalse(detect.detect_cutoff(z,self.s)["detected"])

    def test_cliff_and_spurious_tone(self):
        for sr in (44100,48000):
            self.s=sr
            for hz in (15000,16000):
                dry=self.cut(hz)
                for z in (dry,dry+.01*np.sin(2*np.pi*21000*np.arange(dry.shape[1])/sr)):
                    self.assertAlmostEqual(detect.detect_cutoff(z,sr)["cutoff_hz"],hz,delta=80)

    def test_encoded_real_cliffs(self):
        for i,hz in enumerate((15000,16000)):
            for codec,ext in (("aac","m4a"),("libopus","opus"),("libmp3lame","mp3")):
                source=Path(__file__).resolve().parents[1]/"runs"/"20261215-astra_opt"/f"cut{i}.wav"
                if not source.exists():
                    source=Path(self.inp)
                    sf.write(source,self.cut(hz).T,self.s,subtype="PCM_24")
                path=self.root/f"encoded{i}.{ext}"
                subprocess.run(["ffmpeg","-loglevel","error","-i",source,"-c:a",codec,"-b:a","192k",path],check=True)
                x,s=audio_io.decode(path)
                self.assertAlmostEqual(detect.detect_cutoff(x,s)["cutoff_hz"],hz,delta=150)

    def test_stereo_render(self):
        for hz in (15000,16000):
            dry=self.cut(hz)
            sf.write(self.inp,dry.T,self.s,subtype="FLOAT")
            st=p.render_file(self.inp,self.out,{},self.fail,self.cfg,model_out=(self.x,{}))
            wet,s=audio_io.decode(self.out)
            result=check(dry,wet,s,hz,st["gain_db"])
            self.assertTrue(result["passed"],result)
            self.assertLess(result["low_null_db"],-95)

    def test_manual_override(self):
        sf.write(self.inp,self.x.T,self.s,subtype="FLOAT")
        for param in ({"cutoff_hz":15000},{"cutoff_mode":"manual","crossover_hz":14500}):
            st=p.render_file(self.inp,self.out,param,self.fail,self.cfg,model_out=(self.x,{}))
            self.assertFalse(st["bypassed"])

    def test_cli_vocaltune(self):
        sf.write(self.inp,self.cut(16000).T,self.s,subtype="PCM_24")
        stats=self.root/"stats.json"
        def cli(*args):
            cmd=[sys.executable,"-c",
                 "from airrestore import pipeline as p; p.CACHE_DIR="+repr(str(self.root/"cache"))+
                 "; from airrestore.__main__ import main; main()",self.inp,self.out,"--json-out",str(stats),*args]
            proc=subprocess.run(cmd,capture_output=True,check=True)
            data=json.loads(stats.read_text(encoding="utf8"))
            self.assertEqual(data,json.loads(proc.stdout))
            return data
        d=cli("--detect-only","--export-model-input",str(self.root/"ai.wav"))
        self.assertTrue(Path(d["model_input"]).exists())
        ai=self.root/"apollo.wav"
        sf.write(ai,self.x.T,self.s,subtype="FLOAT")
        meta=self.root/"meta.json"
        meta.write_text('{"store_gain":1.0}')
        t=cli("--cutoff","16000","--model-out",str(ai),"--model-out-meta",str(meta),"--no-airmatch")
        self.assertEqual(t["imported"]["import_check"]["lag"],0)
        self.assertEqual(t["cutoff_source"],"given")
        self.assertTrue(cli("--cutoff","16000")["cached"])
        cmd=[sys.executable,"verify_airrestore.py",self.inp,self.out,"--stats",str(stats),
             "--cutoff","16000","--json-out",str(self.root/"audit.json"),"--markdown",str(self.root/"audit.md")]
        self.assertEqual(subprocess.run(cmd,capture_output=True).returncode,0)

    def test_preview_and_batch_skip(self):
        self.bypass(self.x)
        with patch.object(p,"colab_fill_cache",side_effect=AssertionError):
            job=server.Job([{"in":self.inp,"out":self.out}],{},"colab")
            server.run_job(job)
            self.assertEqual(job.state,"done",job.error)
        pv=p.preview(self.inp,0,{},self.fail,self.cfg)
        self.assertFalse(pv["res"].any())

    def test_bad_results_are_rejected(self):
        x=self.cut(15000)
        mono=np.tile(self.x.mean(0),(2,1))
        for wet in [x,np.roll(self.x,3,axis=1),mono,self.x*6]:
            self.assertFalse(check(x,wet,self.s,15000)["passed"])
        self.assertEqual(check(x,np.roll(x,3,axis=1),self.s,15000)["lag_samples"],3)
        self.assertLess(check(x,mono,self.s,15000)["sm_high_db"],-80)

    def test_intersample_peak(self):
        x=np.tile(np.array([.9,.9,-.9,-.9],dtype="f"),200000)[None]
        y,info=audio_io.protect(x)
        self.assertLess(info["gain_db"],0)
        self.assertLess(audio_io.true_peak(y),1)
        self.assertLess(abs(audio_io.true_peak(x)-np.max(abs(resample_poly(x,4,1,axis=-1,window=firwin(193,.25,window=("kaiser",9)))))),1e-5)

    def test_very_short_forced_inference(self):
        runner=ApolloRunner.__new__(ApolloRunner)
        def model(x):
            self.assertGreaterEqual(x.shape[1],882)
            return x
        runner._run_chunk=model
        out,_=runner._ola(self.x[:,:1],1,0,None,None)
        np.testing.assert_array_equal(out,self.x[:,:1])

    def test_overlap_add(self):
        runner=ApolloRunner.__new__(ApolloRunner)
        runner._run_chunk=lambda x:x
        for n in (5,12700,40000,44100):
            x=self.x[:,:n]
            y,_=runner._ola(x,12000,3000,None,None)
            np.testing.assert_allclose(y,x,atol=1e-7)
        lag,corr=measure_delay(self.x,self.x)
        self.assertEqual(lag,0)
        self.assertAlmostEqual(corr,1.)

    def test_block_equivalence(self):
        x=np.tile(self.x,(1,13))
        np.testing.assert_allclose(post.deharsh(x,self.s,15000,.3),
                                   post.deharsh(x,self.s,15000,.3,_split=False),atol=2e-6)
        h=post.highpass_taps(15100,self.s,200)
        np.testing.assert_allclose(post.zero_phase_fir(x,h),
                                   fftconvolve(x,h[None],mode="same",axes=-1),atol=2e-6)
