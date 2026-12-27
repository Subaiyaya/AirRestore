<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <img src="docs/assets/logo-light.svg" alt="AirRestore" width="320">
  </picture>
</p>
<p align="center"><b>伴奏在 15 kHz 被切了一刀。補上高頻，鈸尾會怎麼變？</b></p>
<p align="center"><a href="https://scissorsoundaudio.com/air-restorer/"><b>線上試用 Air Restorer</b></a> · 免安裝，免費 GPU 有額度，忙碌時需排隊。</p>
<p align="center"><a href="https://raw.githubusercontent.com/Subaiyaya/AirRestore/main/docs/assets/demo-before-after.mp4"><b>▶ 下載 15 秒有聲比較 · MP4</b></a> · <a href="docs/assets/demo_audio/SOURCES.md">示範來源</a></p>
<p align="center"><a href="README.md">English</a> · <a href="NOTICE.md">授權</a> · <a href="LICENSE">MIT</a> · <a href="https://colab.research.google.com/github/Subaiyaya/AirRestore/blob/main/colab/AirRestore.ipynb"><img alt="Colab notebook" src="https://colab.research.google.com/assets/colab-badge.svg"></a></p>

這段是合成伴奏。Air Restorer（AirRestore）找出頻譜陡降的位置，再把模型估出的高頻混回去。它無法還原原始母帶。

<p align="center"><a href="https://raw.githubusercontent.com/Subaiyaya/AirRestore/main/docs/assets/demo-before-after.mp4"><img src="docs/assets/demo-before-after.gif" alt="合成伴奏在截頻與補頻之間切換，點圖下載有聲影片" width="620"></a></p>

## 立即試用

[Windows CPU](https://github.com/Subaiyaya/AirRestore/releases/latest/download/AirRestore-CPU-Setup.exe) · [Windows GPU](https://github.com/Subaiyaya/AirRestore/releases/latest/download/AirRestore-GPU-Setup.exe) · [SHA-256](https://github.com/Subaiyaya/AirRestore/releases/latest)

**第一次用**　一般 Windows 電腦先選 CPU 版。拖入一段有權使用的 WAV，選 WAV 輸出，按「開始」。在同一拍切換原音和結果，聽鈸尾有沒有多出刺耳的沙聲。沒有明顯截頻時，程式可能直接略過。

<details>
<summary>看頻譜與重做實驗</summary>

<p align="center"><img src="docs/assets/hero-spectrum.png" alt="Synthetic backing track · 15 kHz low-pass" width="800"></p>

[8 秒自製伴奏](docs/assets/demo_audio/SOURCES.md) 的 15.5–20 kHz 能量相對合成原音由 −87.1 提升至 −3.7 dB，80 Hz–14 kHz 誤差 −129.8 dB。單一範例無法代表所有曲風的聽感。

[本機有聲影片](docs/assets/demo-before-after.mp4)

</details>

<p align="center"><a href="https://github.com/Subaiyaya/AirRestore/releases/download/v1.4.1/AirRestore-v1.4.1-CPU-demo.mp4">下載 CPU 版操作示範（v1.4.1 錄製，操作步驟相同 · 84 秒 · MP4）</a></p>

**Windows x64**　一般電腦選 CPU，有相容 NVIDIA 顯示卡可選 GPU。兩版共用 Overtone 和 Apollo（共 128 MB）。首次啟動先核對舊版模型和相容的 PyTorch，缺少或損毀才下載。預設解除安裝會保留共用檔案，勾選「一併刪除模型與執行套件」會影響兩版。安裝檔尚未簽章。

GPU 全新安裝約需下載 2.59 GB 套件，若缺少兩個模型再加 128 MB。CPU／GPU 可沿用共用的小型套件與模型，兩版的 PyTorch 不同，重試也會增加流量。請保留舊版到新版首次啟動完成，GPU 搬移另預留約 5 GB。

安裝時連網下載 Python（11 MB），首次啟動再從原廠下載並核對執行套件（CPU 約 193 MB、GPU 約 2.59 GB）。保留紙雲進度視窗，若中斷可重開續傳。準備完成後即可離線使用。拖進有權使用的 WAV，按「開始」，在同一拍切換「修復前／修復後」，喜歡再下載。[安裝細節](docs/workflow.md)

- **自行架站**　[Spaces 試用版](space/README.md) 接受可分享的短 WAV，尚未上線。
- **Colab**　下載[獨立筆記本](colab/AirRestore.ipynb)，在 [Colab](https://colab.research.google.com/) 上傳筆記本，按「全部執行」，加入可上傳給 Google 的檔案或公開網址，再按「開始」。可下載整批 ZIP。免費 GPU 依供應狀況而定。
- **Pinokio**　附安裝及啟動腳本，限制見[工作流程](docs/workflow.md)。
- **本機**　音檔留在電腦。未隨附權重時，第一次修復會下載 61.6 MB 的 Overtone 模型並核對雜湊。只分析或自動略過時不下載。

## 運作方式

![截斷偵測與高頻混合](docs/assets/flow.png)

先找頻譜突然掉落的位置。Overtone 在 48 kHz 預測立體聲，程式對齊後在 44.1 kHz 上扣掉原音，只把濾過的高頻差值混回去。原生 PCM 流程保留取樣率和長度。濾波過渡、量化及防超峰的整體降音量仍可能影響低頻。新增的高頻是模型推估，無法還原母帶。

啟動時會核對兩個官方模型、執行套件與已下載工具的 SHA-256。檔案損毀時會重新下載，需要連網。[模型來源與授權](NOTICE.md)

## 本機版等待列

點已完成的曲名就能切換原音與修復音，展開進階設定可看前後頻譜。其他曲目會繼續處理。完成的音檔與頻譜保存在目前瀏覽器的本機網站資料中。用同一個瀏覽器設定檔與網址重開即可回看。移除曲目或清空等待列會刪除對應的回看資料，保留輸出資料夾。無痕模式或儲存空間不足可能無法保留資料。

桌面版和 Colab 都沿用影片標題或本機檔名，可勾選加上 `_AirRestore`。重名會加序號。Colab 點「對比」即可展開，資料只保留在目前執行階段。

1. 先選儲存資料夾，預設是 `~/Downloads/AirRestore`。拖入多個檔案或貼上多個公開網址。歌單會先讀取曲目，最多 500 首。
2. 選整批輸出格式、調整順序，按「開始」。可途中追加、暫停下一首、取消當前項目或重試失敗項目。每首各存一個資料夾，連結另保留原音軌 `original.mka`。
3. 點「資料夾」開啟成品。快速頁預設 MP3 320 kbps，1.6.1 已關閉編碼器低通，但有損壓縮仍可能削弱高頻。Windows 首次輸出 MP3 另下載約 0.6 MB 的編碼器，其他平台需安裝 libmp3lame。混音或保留最高頻請選 WAV／FLAC。32、44.1、48 kHz 可直接編碼，其他取樣率的 MP3 會轉成 48 kHz。

可嘗試 YouTube、YouTube Music、Bilibili、SoundCloud、Bandcamp、X、Twitch 隨選影片、Vimeo 等 [yt-dlp 支援的平台](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)。個別網址仍可能失敗，包含 niconico 的加密串流。工具不讀取瀏覽器 Cookie，不處理需登入、付費、受 DRM 保護的內容或直播。Spaces 只收檔案。平台改版時可按「更新 yt-dlp」再重試。[首次下載與使用限制](docs/workflow.md#desktop-links)

**只下載你有權使用的內容，並遵守各平台服務條款。**

### 日本語 · ローカル版で URL から読み込む

音源や公開 URL をキューに追加し、形式を選んで「開始」を押します。プレイリストは最大500曲です。MP3（320 kbps）、WAV、FLAC を選べます。YouTube、YouTube Music、Bilibili、SoundCloud、Bandcamp、X、Twitch VOD、Vimeo などが対象です。ニコニコ動画を含め、暗号化された配信、ログインや購入が必要な音源は利用できません。Spaces 版はファイルのみです。サイトの仕様が変わったら「yt-dlp を更新」をお試しください。

Windows 版は公式の Overtone と Apollo を同梱します。起動時にモデル、実行環境、保存済みのダウンロードツールを SHA-256 で確認し、破損時は通知して再取得します。再取得にはインターネット接続が必要です。

**利用する権利のあるコンテンツだけをダウンロードし、各サービスの利用規約に従ってください。**

## 介面

![桌機實測與進階面板](docs/assets/ui/desktop.png)

主播放器跟隨瀏覽器切換繁中、日文、英文。打開「進階」可拖動分頻線、調整補回量、亮度與柔化、選模型、批次排隊或複製指令。調整後按「重新套用」。[手機畫面](docs/assets/ui/mobile.png) · [完整舊版](docs/workflow.md)

## 安裝

請在專案根目錄使用乾淨的 Python 3.11 環境。NVIDIA 加速可先依 [PyTorch 官網](https://pytorch.org/get-started/locally/) 選擇版本。WAV 和 FLAC 可直接讀取，命令列讀其他壓縮格式需將 [FFmpeg](https://ffmpeg.org/download.html) 加入 PATH。

```sh
python -m pip install .
```

## 命令列

```sh
airrestore-web
```

```sh
python tools/demo.py --input-only
airrestore docs/assets/demo_audio/before.wav - --detect-only
airrestore docs/assets/demo_audio/before.wav restored.wav --format wav32f --json-out stats.json
```

## 給工程師

- 支援 MP3 320 kbps（`--format mp3`）、WAV 24-bit、WAV 32-bit float、FLAC 24-bit。交件建議用 float WAV，匯回原起點，關閉自動伸縮。只調混合參數可重用推論快取。
- 以 `--model apollo` 比較官方 Apollo。選配的 Lew Universal 僅限非商用，授權來源尚有疑義，原始碼與 pip 不含權重。詳見[授權說明](NOTICE.md)。
- [重做示範](docs/assets/demo_audio/SOURCES.md) · [數據](docs/assets/demo_audio/metrics.json) · [全頻與差值比較](docs/assets/demo_audio/comparison.png) · [測試](CONTRIBUTING.md)

| 工具 | 適合情境 |
|---|---|
| AirRestore | 查截斷、聽差異、保留伴奏時間軸 |
| [Overtone](https://github.com/fakerybakery/overtone)／[Apollo](https://github.com/JusperLee/Apollo) | 使用模型的完整輸出修復壓縮音訊 |
| [AudioSR](https://github.com/haoheliu/versatile_audio_super_resolution) | 一般音訊升頻到 48 kHz |
| [RX Spectral Recovery](https://izotope.com/products/rx-advanced?tab=all-modules) | 音訊修復套件內的對話頻段補償 |

## 常見問題

**每首都要修嗎？** 優先使用官方無損伴奏。自動模式找不到明顯截斷就會保留原音。鈸尾有沙聲時先降低補回量，或直接用原檔。部分歌曲的 20 kHz 以上仍可能偏弱。

**貼網址需要連網嗎？** 需要。首次會核對並下載工具，之後仍需連到來源網站。本機檔案可離線修復。

**檔案會上傳嗎？** 本機運算會留存模型輸出快取。選擇線上試用或 Colab 才會把音檔交給對應服務。詳見[隱私與清理](docs/workflow.md)。

## 致謝與授權

Overtone base 由 [fakerybakery](https://github.com/fakerybakery/overtone) 開發，採 Apache-2.0。Kai Li 與 Yi Luo 的 [Apollo 論文與程式](https://github.com/JusperLee/Apollo) 採 CC BY-SA 4.0。AirRestore 原創部分採 [MIT](LICENSE)。詳見[各元件授權](NOTICE.md)、[相依套件](docs/dependencies.md)及[簽章政策](docs/workflow.md#code-signing-policy)。
