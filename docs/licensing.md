# 授權

> 回到 [README](../README.md#技術文件)

KaraStrum 以 **[PolyForm Noncommercial 1.0.0](../LICENSE.md)** 授權：原始碼公開，非商業用途可以免費使用、修改、分享；商業使用需另外取得作者授權。

```
Required Notice: Copyright 2026 ChouYangEn0401 (https://github.com/ChouYangEn/KaraStrum)
```

> 這是「原始碼公開（source-available）」而不是 OSI 定義的「開源」：開源授權不能限制商業用途。

## 可以／不可以

| 情境 | 可以嗎 |
|---|---|
| 個人練琴、練唱、學習 | ✅ |
| 教會、團契、詩班、敬拜團隊在聚會中使用（條文明列 *religious observance* 與慈善組織） | ✅ |
| 學校、社團課程教學 | ✅ |
| 修改程式、把修改版分享給其他人（同樣限非商業用途） | ✅ 需附上授權條文或網址，以及上面那行 `Required Notice` |
| 把本工具或修改版拿去賣、做成收費服務／App、放進商業產品 | ❌ 需另外取得商業授權 |
| 公司內部營利用途 | ❌ 需另外取得商業授權 |

不確定算不算商業用途，就開 Issue 問。

## 商業授權

著作權人保留商業使用的權利（雙授權）。想商用請到
[GitHub Issues](https://github.com/ChouYangEn/KaraStrum/issues) 開一個標題含「商業授權」的 Issue，作者會再私下聯絡。

## 別人修改的程式碼怎麼算

- 修改版的使用者仍然受 PolyForm Noncommercial 約束：不論改了多少，都不能商用。
- 送回本專案的貢獻依 [CONTRIBUTING.md](../CONTRIBUTING.md) 的條款處理：**貢獻者保留著作權，並授權作者可再授權（包含商業授權）**。
  這樣作者談商業授權時，不需要逐一取得每位貢獻者同意；貢獻者的名字保留在 git 歷史。
- `Required Notice` 的年份不必每年更新；要更新可寫成 `2026–2027`。

## 第三方套件

Python 套件由使用者自己 `pip install`，模型第一次執行時自動下載（授權見下方「語音模型」），本專案不轉散布；放在 repo 內的第三方程式碼只有下面「放在 repo 內」那幾列。
主要依賴都是寬鬆授權，與本專案的非商業授權不衝突：

| 套件 | 授權 |
|---|---|
| demucs、faster-whisper、beat_this、pypinyin、ctranslate2 | MIT |
| whisperx、imageio-ffmpeg | BSD-2-Clause |
| PyTorch、soundfile、numpy、scipy | BSD |
| librosa | ISC |
| transformers、opencc-python-reimplemented | Apache-2.0 |
| yt-dlp | Unlicense |
| madmom（選用）的預訓練模型 | CC BY-NC-SA（同樣是非商業） |
| Chromaprint `fpcalc`（選用，使用者自行安裝，只以子行程呼叫） | MIT 程式碼；官方執行檔含 FFmpeg，整體 LGPL-2.1 |

**放在 repo 內**（隨本專案散布，附授權檔；不在 PolyForm 授權範圍內，以各自的授權為準）：

| 程式碼 | 授權 | 位置 | 用途 |
|---|---|---|---|
| [Signalsmith Stretch](https://github.com/Signalsmith-Audio/signalsmith-stretch) 1.3.2（npm `signalsmith-stretch`，Web Audio／WASM 版；內含 Signalsmith Linear 與 Emscripten 產生的載入程式，皆 MIT） | MIT | `vendor/signalsmith-stretch/`（`LICENSE.txt` 全文、`VERSION.txt` 來源與 sha256，檔案未修改） | 播放器與歌譜頁的音檔即時變調（[transpose-capo.md](transpose-capo.md)） |
| [OpenSheetMusicDisplay](https://github.com/opensheetmusicdisplay/opensheetmusicdisplay) 3.0.0（npm `opensheetmusicdisplay` 的瀏覽器 build `opensheetmusicdisplay.min.js`）；bundle 內含 [VexFlow](https://github.com/0xfe/vexflow) 1.2.93（MIT）與 JSZip 3.10.2（MIT／GPL-3.0 雙授權，**依 MIT 使用**）、pako、loglevel、typescript-collections、lie、immediate、setImmediate（皆 MIT） | BSD-3-Clause（OSMD）＋ MIT | `vendor/opensheetmusicdisplay/`（`LICENSE.txt`＝各部分授權全文、上游的 `opensheetmusicdisplay.min.js.LICENSE.txt`、`VERSION.txt` 來源／integrity／sha256，檔案未修改） | 匯出頁的主旋律譜／鋼琴譜：匯出工作讓系統 Edge／Chrome 以 file:// 載入它，把 MusicXML 排成 SVG（[export.md](export.md)「五線譜」）；伺服器不對外提供 |

| [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) 推論程式 0.0.6（PyPI `qwen-asr` wheel 內的 `qwen_asr/` 資料夾） | Apache-2.0 | `vendor/qwen-asr/`（`LICENSE.txt` 全文、`VERSION.txt` 來源／wheel sha256／各檔 sha256，檔案未修改；不用 pip 安裝，因為它的依賴宣告會帶進 gradio、flask 等 38 個用不到的套件） | 中文歌詞的第二份逐字稿（`karastrum/qwen_asr_backend.py`，只有下載了 Qwen 模型且顯示卡 ≥ 7.5 GB 時才用；伺服器不對外提供） |

再放第三方程式碼進 repo 時同樣要附授權檔與來源版本，且不可放入 GPL 等會要求整個專案改授權的程式碼。安裝包要帶 `vendor/` 整個資料夾。

### 安裝包

Windows 安裝包（[packaging.md](packaging.md)）實際轉散布的只有 KaraStrum 本身、`vendor/`（未修改）與 python-build-standalone 的 CPython 3.11（未修改，PSF 授權，內含 OpenSSL、SQLite、zlib、libffi、XZ、mpdecimal、Expat、Tcl/Tk 與 pip）。PyTorch、其他 Python 套件（含 imageio-ffmpeg 帶的 GPLv3 ffmpeg 執行檔，只以子行程呼叫）、NVIDIA CUDA 執行庫（只有選 NVIDIA 版時）與模型都由使用者電腦上的首次設定直接從原始來源下載，不在安裝檔裡。

- **`THIRD-PARTY-NOTICES.txt`**：建置時由 `packaging/make_notices.py` 產生，放在安裝目錄，關於頁（`about.html`，`GET /api/about/notices`）也看得到。內容是上面這些轉散布元件的授權全文，最後一節列出 `requirements.lock.txt` 的**全部套件**（目前 127 個，含主旋律用的 swift-f0 0.3.0，MIT）的版本與授權，標明它們不在安裝檔內、由首次設定下載。這份清單來自 `packaging/make_requirements.py` 依 PyPI metadata 寫的 `licenses.json`；lock 檔與 `licenses.json` 對不上（少套件、版本不同、多出來）時建置失敗，所以 lock 檔加了套件，下次建置就會自動列進去。關於頁另外列出使用者電腦上實際裝好的每個套件與其 metadata 上的授權。
- **建置時列出待人工確認的授權**：`make_requirements.py` 會把 copyleft、非商業、專有或 PyPI 上沒寫授權的套件印成 `REVIEW license: 名稱==版本: 授權`。目前的結論（2026-12，lock 檔版本）：

| 套件 | PyPI metadata | 結論 |
|---|---|---|
| lameenc 1.9.0（demucs 用來寫 mp3） | LGPL-3.0-or-later | 以未修改的 pip 套件形式安裝、動態載入，不在安裝檔內；套件自帶授權文字（`dist-info`），可用 |
| soxr 1.1.0（librosa、beat_this 重新取樣） | LGPL-2.1-or-later | 同上 |
| pyannote-core、pyannote-database、pyannote-metrics、pyannote-pipeline、pyannoteai-sdk | 沒有標示 | 套件內的 `LICENSE` 是 MIT（pyannote-audio 本身標 MIT） |
| sphn 0.2.1（demucs） | 沒有標示 | 套件內的 `LICENSE` 是 Apache-2.0 |
| torchcodec 0.7.0（whisperx、pyannote-audio） | 沒有標示 | 套件內的 `LICENSE` 是 BSD-3-Clause |

swift-f0（MIT）不在上表：PyPI metadata 就寫 MIT，建置不會列出（2026-12-07 建置確認）；選用的 torchfcpe 不在 lock 檔，安裝版不裝。`vendor/opensheetmusicdisplay/` 的授權（OSMD BSD-3-Clause、內含 VexFlow 等 MIT 元件，與 bundle 自己的 `opensheetmusicdisplay.min.js.LICENSE.txt`）也收進 `THIRD-PARTY-NOTICES.txt`。

`licenses.json` 是每次建置自動產生的，**沒有手動填寫的欄位**：PyPI 沒標授權的套件在 `THIRD-PARTY-NOTICES.txt` 裡顯示為 `(see PyPI)`，實際授權以各套件自己安裝的授權檔（`env\Lib\site-packages\<套件>-<版本>.dist-info\`）為準，上表就是照那些檔案確認的。lock 檔升級版本後要重新確認一次。certifi（MPL-2.0）與 tqdm（MPL-2.0 AND MIT）不會被列出，但同樣是未修改、附授權的獨立套件。

## 語音模型

模型權重第一次用到時從 Hugging Face／torch hub 下載，本專案不轉散布，但用了哪個模型會影響「能不能商用」。為了保留商業授權的可能，
**歌詞對齊只用寬鬆授權（Apache-2.0、MIT、CC0、CC BY）的模型**；清單寫在 `karastrum/languages.py`（程式與文件同一份來源）。2026-12 查證：

| 用途 | 模型 | 授權 |
|---|---|---|
| 語音辨識（找每句大概位置，所有語言） | OpenAI Whisper large-v3（faster-whisper 轉換版 Systran/faster-whisper-large-v3）；安裝版沒有大顯示卡時用 medium（Systran/faster-whisper-medium） | MIT |
| 歌聲辨識（中文歌詞的第二份逐字稿，選用：`tools/fetch_models.py --qwen`） | Qwen/Qwen3-ASR-1.7B、Qwen/Qwen3-ForcedAligner-0.6B | Apache-2.0 |
| 人聲偵測（faster-whisper 內建，KaraStrum 不再使用） | Silero VAD | MIT |
| 英文對齊 | torchaudio `WAV2VEC2_ASR_BASE_960H`（WhisperX 預設） | MIT |
| 中、日、西、法、德、義、葡、荷、俄、波蘭、匈牙利、芬蘭、希臘、阿拉伯、波斯文對齊 | `jonatasgrosman/wav2vec2-large-xlsr-53-*` | Apache-2.0 |
| 韓文 | `kresnik/wav2vec2-large-xlsr-korean` | Apache-2.0 |
| 烏克蘭、捷克、羅馬尼亞、挪威、印尼、他加祿文 | `Yehor/wav2vec2-xls-r-300m-uk-with-small-lm`、`comodoro/wav2vec2-xls-r-300m-cs-250`、`gigant/romanian-wav2vec2`、`NbAiLab/nb-wav2vec2-1b-bokmaal-v2`、`cahya/wav2vec2-large-xlsr-indonesian`、`Khalsuu/filipino-wav2vec2-l-xls-r-300m-official` | Apache-2.0 |
| 瑞典文 | `KBLab/wav2vec2-large-voxrex-swedish` | CC0-1.0 |
| 土耳其文 | `mpoyraz/wav2vec2-xls-r-300m-cv7-turkish` | CC BY 4.0（商用可，需標示出處：本表即標示） |

**刻意不用**（WhisperX 的預設，但授權不合）：

| 語言 | WhisperX 預設模型 | 原因 | KaraStrum 的做法 |
|---|---|---|---|
| 法、德、西、義 | torchaudio `VOXPOPULI_ASR_BASE_10K_*` | CC BY-NC 4.0（只限非商業） | 改用上表的 Apache-2.0 模型 |
| 越南文 | `nguyenvulebinh/wav2vec2-base-vi-vlsp2020` | CC BY-NC 4.0 | 不提供 |
| 丹麥文 | `saattrupdan/wav2vec2-xls-r-300m-ftspeech` | FTSpeech 限制性授權 | 不提供 |
| 希伯來、克羅埃西亞文 | `imvladikon/…-hebrew`、`classla/…-parlaspeech-hr` | 模型頁沒有授權 | 不提供 |
| 印地文 | `theainerd/Wav2Vec2-large-xlsr-hindi` | 授權資訊互相矛盾 | 不提供 |

Hugging Face 模型頁的授權是透過搜尋結果與模型頁摘要查到的（當時無法直接開啟模型頁）；之後要加語言，先在模型頁確認 `license` 欄位再加進 `languages.py`。
madmom（選用）的預訓練模型是 CC BY-NC-SA，同樣只限非商業：商業版請不要安裝 madmom。

## 歌曲辨識（找 YouTube 原曲）

匯入本機 mp3／mp4 後，KaraStrum 會試著在 YouTube 找原曲，讓使用者自己決定要不要改用 YouTube 版本。

- **不使用 Shazam**：Shazam／Apple 沒有給 Windows 或 Python 桌面程式用的公開 API（ShazamKit 只有 Apple 平台與 Android SDK，需要 Apple 開發者帳號）；
  非官方的 `shazamio` 是反向工程 Shazam 的私有 API（有違反服務條款的風險），而且它目前依賴的 `shazamio-core` 2.0.0 含 GPL-3.0 的程式碼，不能放進本專案。
- **預設做法**：用檔案的歌名／歌手標籤或檔名，透過 yt-dlp（Unlicense）做一次 YouTube 搜尋。只送出搜尋文字，不送出音檔。
- **選用：AcoustID 聲紋辨識**（預設關閉，`karastrum/identify.py`）
  - 啟用條件：環境變數 `KARASTRUM_ACOUSTID_KEY` 設成你在 acoustid.org 註冊的應用程式金鑰，並安裝 Chromaprint 的 `fpcalc`（放在 PATH 或用 `KARASTRUM_FPCALC` 指定）。本專案不內附金鑰，也不內附 `fpcalc`。
  - 送出去的是聲紋（fingerprint）與長度，不是音檔；查到的歌名再拿去 YouTube 搜尋。
  - **AcoustID 服務只限非商業使用免費**；取得 KaraStrum 商業授權的使用者要另外向 AcoustID（acoustid.biz）取得商用方案，或不要啟用。
  - AcoustID 公告 2027-01-01 起查詢需要「使用者金鑰」；目前程式還沒有這個欄位，屆時要更新（未啟用 AcoustID 的人不受影響）。
  - Chromaprint 本身是 MIT，但官方執行檔含 FFmpeg（整體視為 LGPL-2.1）；KaraStrum 只以獨立程式（子行程）呼叫，不連結、不散布。若日後要隨安裝包附上 `fpcalc`，需附 LGPL-2.1 條文與原始碼位置，且不可用以 FFTW3 或 GPL FFmpeg 編譯的版本。
  - 查到的歌名來自 MusicBrainz：核心資料是 CC0；KaraStrum 不使用它的標籤、類型等 CC BY-NC-SA 補充資料。
- 付費服務（AudD、ACRCloud）與需要自建資料庫的離線比對（Panako、Olaf 是 AGPL，不能用；dejavu、audfprint 是 MIT，但無法辨識任意歌曲）都沒有採用。

## 歌曲本身不在授權範圍內

本授權只涵蓋 KaraStrum 的程式碼與文件。用它處理的**歌曲、歌詞、和弦譜**仍屬原著作權人：

- 只下載、分析你有權使用的內容。
- 教會在聚會中投影或印發歌詞，通常需要 CCLI 等版權授權，請自行確認。
- 從 Chordify 等網站貼來的參考答案（`music_answer`、`*.reference.json`）不要提交到公開 repo；`.gitignore` 已排除 `music_answer` 與 `library/`。

---

*本文件是說明，不是法律意見；條文以 [LICENSE.md](../LICENSE.md) 為準。涉及金額的商業授權建議請律師審閱合約。*
