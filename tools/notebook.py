"""Build a standalone Colab notebook with inspectable source and notices."""
import base64
import json
from pathlib import Path

cells = []


def add(kind, source):
    extra = dict(execution_count=None, outputs=[]) if kind == "code" else {}
    cells.append(dict(cell_type=kind, metadata={}, source=source.splitlines(True), **extra))


add("markdown", """# AirRestore · 伴奏高頻修復 · 伴奏の高域補完
**Run all** → queue authorized files or URLs and press Start. A GPU runtime is recommended.
Your file is uploaded to Google Colab. The files remain on the runtime until cleanup. Disconnect and delete the runtime when done.
The 61.6 MB Overtone checkpoint downloads from Hugging Face and is SHA-256 checked.
Use a fresh runtime. Review the source cells below before running.

**全部執行** → 加入有權處理的檔案或網址，按「開始」。連結需公開可下載，YouTube 需 Deno，平台可能限制雲端 IP。檔案會上傳到 Google Colab。完成後請中斷並刪除執行階段。

**すべて実行** → 使用許可のある音源を選択。Google Colab にアップロードされます。終了後はランタイムを削除してください。
""")
add("code", """#@title Install dependencies · 安裝套件 · セットアップ
import sys, tempfile, subprocess, os
from ctypes.util import find_library
if not find_library("mp3lame"):
    subprocess.check_call(["apt-get", "install", "-y", "libmp3lame0"])
from pathlib import Path
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "torch>=2.6", "safetensors>=0.5",
                       "soundfile>=0.14.0","ipywidgets>=8", "scipy>=1.12", "numpy>=1.26"])
work = tempfile.TemporaryDirectory()
root = Path(work.name)
pkg = root / "airrestore"
pkg.mkdir()
""")
for f in ["__init__.py", "__main__.py", "link_worker.py", "links.py", "link_tools.py", "integrity.py", "pipeline.py", "audio_io.py", "mp3.py", "detect.py", "post.py",
          "infer.py", "apollo_model.py", "defaults.json", "APOLLO_LICENSE.txt", "ot_blocks.py", "ot_spectral.py",
          "ot_models.py", "ot_inference.py", "ot_runner.py", "overtone-base.json", "OVERTONE_LICENSE.txt"]:
    data = (Path("airrestore")/f).read_text(encoding="utf8")
    add("code", f'#@title Source · {f}\n(pkg / "{f}").write_text(\n' +
        "".join("    "+repr(line)+"\n" for line in data.splitlines(True)) + '    , encoding="utf8")\n')
ui = Path("tools/colab_queue.py").read_text(encoding="utf-8-sig")
for key, name in [("LOGO_DATA", "logo-light.svg"), ("CLOUD_DATA", "cloud_watercolor_1.png")]:
    ui = ui.replace(key, base64.b64encode((Path("airrestore/web/art")/name).read_bytes()).decode())
add("code", ui)
add("markdown", Path("NOTICE.md").read_text(encoding="utf8")+"\n\n"+Path("LICENSE").read_text(encoding="utf8"))
nb = dict(cells=cells, metadata=dict(kernelspec=dict(name="python3", display_name="Python 3"),
          accelerator="GPU", colab=dict(name="AirRestore.ipynb")), nbformat=4, nbformat_minor=4)
Path("colab/AirRestore.ipynb").write_text(json.dumps(nb, indent=1, ensure_ascii=False)+"\n", encoding="utf8", newline="\n")

