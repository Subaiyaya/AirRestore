"""Build a standalone Colab notebook with inspectable source and notices."""
import json
from pathlib import Path

cells = []


def add(kind, source):
    extra = dict(execution_count=None, outputs=[]) if kind == "code" else {}
    cells.append(dict(cell_type=kind, metadata={}, source=source.splitlines(True), **extra))


add("markdown", """# AirRestore · 伴奏高頻修復 · 伴奏の高域補完
**Run all** → select one authorized audio file. A GPU runtime is recommended.
Your file is uploaded to Google Colab. The files remain on the runtime until cleanup. Disconnect and delete the runtime when done.
The 61.6 MB Overtone checkpoint downloads from Hugging Face and is SHA-256 checked.
Use a fresh runtime. Review the source cells below before running.

**全部執行** → 選一個有權處理的音檔。檔案會上傳到 Google Colab。完成後請中斷並刪除執行階段。

**すべて実行** → 使用許可のある音源を選択。Google Colab にアップロードされます。終了後はランタイムを削除してください。
""")
add("code", """#@title Install dependencies · 安裝套件 · セットアップ
import sys, tempfile, subprocess, os
from pathlib import Path
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "torch>=2.6", "safetensors>=0.5",
                       "soundfile>=0.12.1", "scipy>=1.12", "numpy>=1.26"])
work = tempfile.TemporaryDirectory()
root = Path(work.name)
pkg = root / "airrestore"
pkg.mkdir()
""")
for f in ["__init__.py", "__main__.py", "pipeline.py", "audio_io.py", "detect.py", "post.py",
          "infer.py", "apollo_model.py", "defaults.json", "APOLLO_LICENSE.txt", "ot_blocks.py", "ot_spectral.py",
          "ot_models.py", "ot_inference.py", "ot_runner.py", "overtone-base.json", "OVERTONE_LICENSE.txt"]:
    data = (Path("airrestore")/f).read_text(encoding="utf8")
    add("code", f'#@title Source · {f}\n(pkg / "{f}").write_text(\n' +
        "".join("    "+repr(line)+"\n" for line in data.splitlines(True)) + '    , encoding="utf8")\n')
add("code", """#@title Choose audio · 選取音檔 · ファイルを選択
from google.colab import files
from IPython.display import Audio, display
previous = os.getcwd()
try:
    os.chdir(root)
    uploads = files.upload()
    if len(uploads) != 1:
        raise ValueError("Choose one audio file")
    name, data = next(iter(uploads.items()))
    source = root / ("track" + Path(name).suffix)
    source.write_bytes(data)
    output = root / "AirRestore.wav"
    subprocess.run([sys.executable, "-m", "airrestore", str(source), str(output),
                    "--format", "wav24"], check=True,
                   env=dict(os.environ, AIRRESTORE_HOME=str(root/"data")))
    display(Audio(filename=str(output)))
    files.download(str(output))
finally:
    os.chdir(previous)
""")
add("markdown", Path("NOTICE.md").read_text(encoding="utf8")+"\n\n"+Path("LICENSE").read_text(encoding="utf8"))
nb = dict(cells=cells, metadata=dict(kernelspec=dict(name="python3", display_name="Python 3"),
          accelerator="GPU", colab=dict(name="AirRestore.ipynb")), nbformat=4, nbformat_minor=4)
Path("colab/AirRestore.ipynb").write_text(json.dumps(nb, indent=1, ensure_ascii=False)+"\n", encoding="utf8", newline="\n")

