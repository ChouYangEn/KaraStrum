# Windows 安裝包

> 回到 [README](../README.md#技術文件)

給不想裝 Python 的使用者（教會同工）用的 `KaraStrum-Setup-<版本>.exe`。安裝檔只含 KaraStrum 本身、`vendor/` 與一份可攜式 CPython 3.11（安裝檔約 16 MB；建置時超過 80 MB 就失敗）；PyTorch、分析套件與模型都在**第一次啟動時**由設定頁（`setup.html`）從原始來源下載。
相關程式：`packaging/`（建置）、`launcher.pyw`（啟動器）、`karastrum/setup_api.py`（首次設定）、`tools/fetch_models.py`（模型）、`tools/selfcheck.py`（自我檢查）。API 見 [api.md](api.md#安裝版設定與關於)。

## 建置安裝檔

**前置需求**：Windows 10／11 x64、Windows PowerShell 5.1、網路（github.com、raw.githubusercontent.com、pypi.org、download.pytorch.org）、`vendor/`（`signalsmith-stretch/`、`opensheetmusicdisplay/`）在工作目錄裡。不需要事先裝 Python 或 Inno Setup：建置用的是下載回來的 CPython；找不到 `ISCC.exe`（PATH、登錄的安裝位置、`-Iscc`）時會下載 Inno Setup 6.7.4，核對 SHA-256 與 Authenticode 簽章後以 portable 模式解到 `-WorkDir`（不寫登錄、不建捷徑）。所有下載都固定網址＋SHA-256，不會在這台電腦安裝任何東西。

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -WorkDir D:\tmp\as-build -OutDir D:\tmp\as-dist
```

| 參數 | 預設 | 說明 |
|---|---|---|
| `-Version` | `karastrum/__init__.py` 的 `__version__` | 安裝檔版本 |
| `-WorkDir` | `packaging\_build` | 下載、暫存（stage）、portable Inno Setup |
| `-OutDir` | `packaging\dist` | 產物 |
| `-Iscc` | 自動尋找 | 指定 `ISCC.exe` |
| `-MaxMB` | 80 | 安裝檔超過就讓建置失敗 |
| `-StageOnly` | | 做到第 3 步就停（不編譯安裝檔） |

**步驟**

1. 下載 python-build-standalone 的 CPython 3.11（`install_only`），驗 SHA-256、解壓，刪掉 `*.pdb`、`include\`、`libs\` 與 CPython 自己的測試，確認 `tkinter`、`venv`、`ensurepip`、`ssl` 能 import。
2. 複製程式：`server.py`、`analyze.py`、`launcher.pyw`、`LICENSE.md`、根目錄所有 `*.html`、`karastrum\` 與 `tools\` 的 `*.py`、整個 `vendor\`（播放器變調用的 Signalsmith Stretch、匯出五線譜用的 OpenSheetMusicDisplay；缺 `SignalsmithStretch.mjs` 或 `opensheetmusicdisplay.min.js` 就失敗）。工作目錄有未提交的修改時只警告，照樣打包。
3. `packaging/make_requirements.py`（用剛下載的 CPython 執行）從 `requirements.lock.txt` 產生首次設定要用的檔案，放進 `app\packaging\`：
   - `requirements-base.txt`（yt-dlp、imageio-ffmpeg、python-pptx、Pillow 與其依賴）、`requirements-torch-cpu.txt`／`requirements-torch-cu126.txt`（torch／torchaudio／torchvision，PyTorch 官方索引）、`requirements-analysis.txt`（其餘全部，含主旋律用的 swift-f0）；每一行都帶 Windows x64／CPython 3.11 可能選到的每個檔案的 SHA-256（PyPI JSON API、PyTorch 索引的 `#sha256=`）。選用的 torchfcpe 不在 lock 檔，安裝版不會裝。
   - `components.json`：各元件下載量（設定頁顯示用）；`licenses.json`：lock 檔每個套件的版本、授權（PyPI metadata）與所屬元件。
   - 同時檢查 lock 檔是否完整：任何已鎖定套件需要、但 lock 檔沒有的依賴都會讓建置失敗（結束碼 2，列出要補的套件）。授權是 copyleft、非商業、專有或 PyPI 沒寫的套件會印成 `REVIEW license: …` 給人確認（見 [licensing.md](licensing.md#安裝包)）。

   接著 `packaging/make_notices.py` 產生 `THIRD-PARTY-NOTICES.txt`：`vendor\` 各自的 `LICENSE.txt`＋`VERSION.txt`（資料夾裡其他授權檔也跟著收，例如 OSMD bundle 自己的 `opensheetmusicdisplay.min.js.LICENSE.txt`；OSMD 的 `LICENSE.txt` 已含 VexFlow、JSZip 等內含元件的全文；`VERSION.txt` 列的 sha256 和檔案不符就失敗）、CPython 的 `LICENSE.txt`、編進 CPython 的 OpenSSL／SQLite／zlib／libffi／XZ／mpdecimal／Expat、Tcl/Tk、CPython 內附的 pip，最後一節列出 lock 檔全部套件的版本與授權。帶 `--lock` 時 `licenses.json` 必須和 lock 檔**一字不差**（每個套件都在、版本相同、沒有多的），否則建置失敗（`licenses.json does not match the lock file`）；`build.ps1` 每次都先重跑 `make_requirements.py`，所以只有單獨手動執行 `make_notices.py` 時才會遇到。最後 `compileall` 檢查所有要出貨的 `.py` 都能編譯。
4. 用 `ISCC.exe` 編譯 `packaging/karastrum.iss`（先轉成 UTF-8 BOM＋CRLF 的副本；繁中介面訊息檔 `ChineseTraditional.isl` 同樣固定版本與雜湊）。
5. 寫出 `<安裝檔>.sha256`，檢查大小上限。

**產物**：`packaging\dist\KaraStrum-Setup-<版本>.exe` 與 `.exe.sha256`；中間檔在 `packaging\_build\`。兩者都在 `packaging/.gitignore` 裡。

## 安裝後的資料夾

安裝檔是「目前使用者」安裝（`PrivilegesRequired=lowest`），不需要系統管理員、不寫 HKLM，只有 Windows 一般的解除安裝登錄（HKCU）與開始功能表／桌面捷徑。

| 位置 | 內容 |
|---|---|
| `%LOCALAPPDATA%\Programs\KaraStrum\` | 程式：`python\`（CPython）、`app\`（KaraStrum＋`packaging\` 的 requirements／`components.json`／`licenses.json`＋`vendor\`）、`LICENSE.md`、`THIRD-PARTY-NOTICES.txt`、`unins000.exe`。升級時 `app\`、`python\` 整個換掉 |
| `%LOCALAPPDATA%\KaraStrum\env\` | 首次設定建的 venv（以內附的 CPython 為基底）；程式資料夾搬家時啟動器會改寫 `pyvenv.cfg` 的 `home` |
| `…\KaraStrum\models\` | 模型：`huggingface\`（`HF_HOME`）、`torch\`（`TORCH_HOME`，見下） |
| `…\KaraStrum\cache\` | `XDG_CACHE_HOME`；安裝時的 pip 快取 `cache\pip\`（中斷後接著下載用，安裝成功就刪） |
| `…\KaraStrum\logs\` | `launcher.log`、`server.log`（超過 2 MB 改名 `server.prev.log`）、`setup.log` |
| `…\KaraStrum\run\launcher.json` | 執行中的埠、PID 與結束用的 token（解除安裝與 `launcher.pyw --stop` 用） |
| `…\KaraStrum\settings.json` | `{"schema": 2, "variant": "cpu"\|"cu126", "asr_model": "medium"\|"large-v3", "library": …, "update_check": true\|false}`（`update_check`：啟動時自動檢查新版本，沒有＝開；`schema`：格式版本，見 [migrations.md](migrations.md)；遷移前的備份 `settings.json.bak-v1`） |
| `…\KaraStrum\update.json` | 檢查更新的上次結果與「不再提醒」的版本（[security.md](security.md#檢查更新)） |
| `…\KaraStrum\selfcheck.json` | 上一次自我檢查的結果 |
| `文件\KaraStrum\library\` | 曲庫（用 Windows 的「文件」已知資料夾，搬到 OneDrive 或 D: 也跟著走）；啟動器的「變更曲庫位置…」寫進 `settings.json` |

**使用者名稱有中文時**：`torch.jit.load` 把路徑交給 C 執行階段的 `fopen`，非 ASCII 路徑會失敗，所以 torch hub 的檔案（beat_this、英文對齊模型）改放 `%ProgramData%\KaraStrum\<12 碼>\torch`（12 碼是 `%LOCALAPPDATA%\KaraStrum` 路徑的 SHA-1 前 12 碼；`%ProgramData%` 也不是 ASCII 時改用 `%PUBLIC%`）。位置記在 `%LOCALAPPDATA%\KaraStrum\models-location.txt`，之前已下載在 `models\torch` 的檔案會自動搬過去。Hugging Face 模型不受影響，仍在 `models\huggingface`。

**可覆寫的環境變數**（`karastrum/paths.py`，安裝與解除安裝程式也認得）：`KARASTRUM_LOCAL`（取代 `%LOCALAPPDATA%\KaraStrum`）、`KARASTRUM_DATA`（曲庫在其下的 `library`）、`KARASTRUM_LIBRARY`（曲庫本身）、`KARASTRUM_ASCII_DIR`（取代 `%ProgramData%`）。

**從 AutoStrum（舊名，0.2.x 以前）升級**：每個 `KARASTRUM_<X>` 沒設時讀舊的 `AUTOSTRUM_<X>`；沒有 `…\KaraStrum` 而有舊的 `…\AutoStrum` 資料夾時（文件的曲庫、`%LOCALAPPDATA%` 的 env／模型／設定、`%ProgramData%` 的 torch 模型）照舊使用，不搬移（env 是 venv，裡面是絕對路徑），所以不必重新下載元件或模型。安裝程式 AppId 不變、沿用原安裝資料夾，並刪掉舊名的開始功能表／桌面捷徑；解除安裝也認得舊資料夾名。瀏覽器裡的設定（localStorage 的 `autostrum.*` 鍵）保留原鍵名。

**解除安裝**：先請執行中的 KaraStrum 結束，刪掉程式資料夾；`%LOCALAPPDATA%\KaraStrum` 只刪 KaraStrum 自己建的東西（`env`、`models`、`cache`、`logs`、`run`、`settings.json`（含遷移備份 `settings.json.bak-v*`）、`selfcheck.json`、`update.json`），而且資料夾名稱必須是 `KaraStrum`；ASCII 的 torch 資料夾只刪符合 `…\KaraStrum\<12 碼>` 形狀的那一個。曲庫會問要不要刪（預設「否」）；靜默解除安裝一律保留。

## 啟動器（launcher.pyw）

開始功能表的 **KaraStrum** 以 `pythonw.exe launcher.pyw` 啟動一個小視窗：

- 第一次啟動先用內附的 CPython 建 `env`（約 10–30 秒），再用 env 的 Python 以安裝版模式（`KARASTRUM_MODE=installed`）執行 `server.py`：只綁 127.0.0.1、從 8765 起找第一個空的埠（8765–8799 都被占用時由系統指定），並給它一組隨機 token（`KARASTRUM_CONTROL_TOKEN`，伺服器讀完就從環境變數移除），供 `POST /api/quit` 使用。
- 同一個資料夾只會有一份（具名 mutex）；再按一次捷徑只會打開瀏覽器。
- 第一次啟動時元件還沒裝好（`/api/setup/status` 的 `ready` 不是 true）就直接開設定頁，否則開首頁。
- 按鈕：開啟 KaraStrum、開啟曲庫資料夾、設定與元件、更新 YouTube 下載元件（yt-dlp）、變更曲庫位置、開啟記錄檔（`server.log`）、關於與授權、結束。關閉視窗＝結束 KaraStrum（有下載、分析或安裝在跑時先確認）。伺服器意外停止時視窗會顯示 `server.log` 最後一行錯誤並提供「重新啟動」。
- 新版本：伺服器啟動後在背景檢查 GitHub Releases（每天最多一次，設定頁可關，[security.md](security.md#檢查更新)）；有新版本時視窗下方多一列說明與「開啟下載頁」「下載安裝檔」兩個按鈕（用預設瀏覽器開，不會自動下載或安裝）。下載的安裝檔直接執行就是就地升級（同一個 AppId），下次啟動時伺服器自動把資料遷移到新格式（[migrations.md](migrations.md)）。發版流程見 [release.md](release.md)。
- `python.exe launcher.pyw --stop`：照 `run\launcher.json` 請伺服器結束；超時才用 PID 結束，而且只結束執行檔確實是 KaraStrum 自己的 Python 的行程（防 PID 重用）。安裝與解除安裝程式用這個。

## 首次設定與自我檢查

設定頁依硬體建議（可改）：

| 偵測結果（`nvidia-smi`） | 建議 |
|---|---|
| 沒有 NVIDIA 顯示卡，或驅動程式比 528.33 舊 | CPU 版 PyTorch＋Whisper medium（下載約 4 GB） |
| NVIDIA、驅動 ≥ 528.33、顯示記憶體 < 7000 MB | NVIDIA 版（cu126）＋Whisper medium |
| 同上、顯示記憶體 ≥ 7000 MB | NVIDIA 版（cu126）＋Whisper large-v3（下載約 7 GB） |

沒有可用的 NVIDIA 顯示卡時伺服器拒絕 cu126（400）。另可勾「英文歌詞對齊模型」（約 360 MB）與「吉他刷法分析模型」（htdemucs_6s，約 52 MB），兩個預設都不勾（已經下載的會自動勾上）。按「開始安裝」依序做：建立 env → 基本元件 → PyTorch → 分析元件 → 模型 → 自我檢查，已經裝好的步驟自動略過。

- pip 一律 `--isolated --require-hashes --only-binary :all:`，PyTorch 另加 `--no-deps --index-url https://download.pytorch.org/whl/<cpu|cu126>`：只會裝到建置時鎖定、雜湊相符的檔案。唯一例外是「更新 YouTube 下載元件」（`pip install -U yt-dlp`，刻意取最新版）。
- 模型由 `tools/fetch_models.py` 下載：Whisper medium 或 large-v3、中文對齊 wav2vec2、Demucs `htdemucs`、beat_this（＋有勾的英文對齊、`htdemucs_6s`）。大檔都核對 SHA-256；網路錯誤自動重試，檔案內容不符不重試。
- **Qwen3-ASR（中文歌詞的第二份逐字稿）還沒有放進設定頁**：模型約 6.5 GB、要 7.5 GB 以上的顯示卡，目前只能用 `python tools/fetch_models.py --qwen` 下載（設定頁的模型清單不顯示 `qwen` 組）；下載了而且顯示卡夠大，中文歌的分析與「整理歌詞」就會自動多做一份逐字稿（`karastrum/qwen_asr_backend.py`）。推論程式在 `vendor/qwen-asr/`，安裝包本來就帶整個 `vendor/`，不需要額外的 Python 套件。
- **`htdemucs_6s` 是選用的**：只有首頁打開「🎸 吉他刷法分析」（`/api/analyze` 的 `strum: true`）時才用到，簡單模式用不到，所以「模型齊全」（`models_ok`）不算它。沒勾的話，第一次開刷法分析時分析記錄先寫一行「第一次需要下載吉他分軌模型（約 52 MB），之後就不用再下載」，由 `analyze.py`（demucs）自己從 Hugging Face 下載到同一個模型資料夾（`models\huggingface`，和設定頁下載的位置相同），之後設定頁的模型清單就標成已下載，「重新檢查」也會載入它。Hugging Face 下載失敗時 demucs 4.1 會改從 Meta 伺服器抓（torch.hub），檔案落在 torch hub 資料夾（`TORCH_HOME\hub\checkpointsc90dfd2-34c22ccb.th`；htdemucs 是 `955717e8-8726e21a.th`），這份離線也載得起來，所以 `tools/fetch_models.py` 的 `present()`（設定頁、自我檢查、刷法第一次下載的那行都用它）兩個位置任一份完整就算已下載。**離線時**這次的刷法分析略過、和弦改讀 no_vocals，其餘照常完成，記錄只寫一行「沒辦法下載吉他分軌模型（請確認網路連線）：這次先不做刷法分析…連上網路後再分析一次即可」（huggingface_hub 的重試警告、demucs 改試 Meta 伺服器的那一行與最後的 urllib 錯誤都只進 `server.log`），timeline 的 `strum_analysis` 是 `{"source": "none", "reason": "error", "error": "URLError"}`。離線時只有 A3（和弦讀分軌）試一次下載（約 25–37 秒，多半是 huggingface_hub 的重試）；A5 沿用 A3 的失敗結果（同一行記錄、同樣的 `strum_analysis`），不再試第二次。`--chord-source mix` 時 A3 不分離，就由 A5 試那一次。
- 開始前先估算磁碟空間（不足回 507，不會開始下載）；中斷或取消後按「繼續安裝」會從中斷處接著下載。
- 選的 Whisper 大小存在 `settings.json`，之後「分析」與「整理歌詞」都用 `--asr-model` 帶給 `analyze.py`／`tools/prepare_lyrics.py`，兩者共用同一份 `asr.json` 快取，不會另外下載沒選的那個。

**自我檢查**（`tools/selfcheck.py`，在 env 裡執行；每次安裝的最後一步，也可按「重新檢查」單獨跑）：

| 類別 | 內容 |
|---|---|
| VC++ 執行階段 | 載入 `msvcp140.dll`、`msvcp140_1.dll`（只在裝了分析元件時檢查） |
| 檔案 | `app\vendor\` 的 Signalsmith Stretch、OpenSheetMusicDisplay 都在，sha256 和各自 `VERSION.txt` 列的相同 |
| import | 逐一 import：yt-dlp、imageio-ffmpeg、python-pptx、Pillow；裝了分析元件時另加 NumPy、SciPy、PyTorch 三件、soundfile、librosa、Demucs、beat_this、CTranslate2、ONNX Runtime、faster-whisper、transformers、WhisperX（含對齊模組）、OpenCC、pypinyin、SwiftF0 與 KaraStrum 的分析、主旋律（`melody`）、樂譜（`score`、`exporters.score`）模組；選用的 torchfcpe 有裝才 import，沒裝列為「略過」，不算失敗 |
| 原生元件 | ffmpeg 能執行；寫讀 wav、用 ffmpeg 轉 mp3 再讀回；PyTorch 能計算；torch／torchaudio／torchvision 是同一種版本（不混 +cpu／+cu126）；有顯示卡時 CUDA 能計算；ONNX Runtime 跑 faster-whisper 內建的 VAD；CTranslate2 能載入；SwiftF0 把 1 秒 220 Hz 正弦波認成 220 Hz（誤差半音以內） |
| 模型 | 離線（`HF_HUB_OFFLINE=1`）用分析時同一個載入方式載入並跑幾秒合成音訊：htdemucs、beat_this、選定的 Whisper、中文對齊（＋已下載時的英文對齊、htdemucs_6s）；該有卻沒下載的模型算失敗，選用的沒下載就不檢查 |

結果存在 `selfcheck.json`。首頁要等「元件齊全＋模型齊全＋自我檢查通過且是針對目前這組套件（換過套件就算過期，只更新 yt-dlp 不算）＋有檢查分析與模型」才算可以分析，否則顯示前往設定頁的提示。

**沒通過時怎麼看**：設定頁「自我檢查」區塊逐項列出沒通過的項目與一行原因（例如 `import torch（PyTorch）：OSError: [WinError 126] …`）；完整 traceback 在 `logs\setup.log` 的 `---- self-check failed: <項目>` 之後。顯示卡版失敗時會提示改選「CPU 版」再安裝一次；裝了顯示卡版但 PyTorch 抓不到顯示卡（多半是驅動太舊）只會警告，分析仍可用 CPU。

**記錄檔**（設定頁「開啟記錄資料夾」、啟動器「開啟記錄檔」）：

| 檔案 | 內容 |
|---|---|
| `logs\launcher.log` | 啟動器自己的輸出與錯誤（`pythonw.exe` 沒有主控台）：伺服器啟動失敗、視窗程式的例外 |
| `logs\server.log` | 伺服器的輸出；分析、整理歌詞、匯出失敗的完整 traceback（網頁上只顯示一般性訊息） |
| `logs\setup.log` | 首次設定的每一個指令與完整輸出（pip、模型下載）、自我檢查的 traceback |

## Visual C++ 執行階段

PyTorch、CTranslate2、ONNX Runtime 等需要 `msvcp140.dll`／`msvcp140_1.dll`，這兩個不屬於 Windows，也不在內附的 CPython 裡（它只有 `vcruntime140*.dll`）。設定頁讀 `System32` 的這兩個檔與版本：

- 缺少：設定頁顯示微軟官方安裝程式連結 <https://aka.ms/vs/17/release/vc_redist.x64.exe>；要裝分析元件時**在下載任何東西之前**就停下並說明。基本元件（YouTube 下載、轉檔）照常可裝。
- 版本低於 14.40：設定頁標示「較舊」並附同一個連結、安裝記錄也提醒更新，但不擋安裝。
- 測試用：`KARASTRUM_FAKE_VCRT=missing|old` 模擬（`KARASTRUM_FAKE_GPU=none` 或 `名稱|驅動版本|顯示記憶體MB` 模擬顯示卡）。

## 會連到哪些網址

| 時機 | 網址 | 內容 |
|---|---|---|
| 首次設定：基本／分析元件 | pypi.org、files.pythonhosted.org | 鎖定版本＋雜湊的套件 |
| 首次設定：PyTorch | download.pytorch.org/whl/cpu、/whl/cu126 | torch／torchaudio／torchvision（cu126 含 NVIDIA CUDA 執行庫） |
| 首次設定：模型 | huggingface.co（Systran/faster-whisper-medium 或 -large-v3、jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn、adefossez/HTDemucs；adefossez/HTDemucs-6s 有勾才下載）、cloud.cp.jku.at（beat_this）、download.pytorch.org/torchaudio/models（英文對齊，有勾才下載） | 模型檔 |
| 第一次開「吉他刷法分析」（首次設定沒勾時） | huggingface.co（adefossez/HTDemucs-6s；Hugging Face 失敗時 demucs 會改試 dl.fbaipublicfiles.com） | htdemucs_6s（約 52 MB） |
| 第一次分析中、英以外的語言 | huggingface.co | 該語言的對齊模型（清單在 `karastrum/languages.py`） |
| 更新 YouTube 下載元件 | pypi.org | 最新版 yt-dlp |
| 關於頁「檢查更新」（按了才連） | api.github.com/repos/ChouYangEn/KaraStrum/releases/latest | 最新版本號，不送出任何使用者資料 |
| 平常使用 | YouTube（yt-dlp）、i.ytimg.com（縮圖）；設定了金鑰才用 AcoustID | 下載與找原曲，見 [security.md](security.md) |

**沒有網路也能分析**：模型都下載好之後，分析與整理歌詞完全不連 Hugging Face。huggingface_hub 平常每次載入都會先向 Hub 確認版本，沒有網路時每個檔案要重試約 25 秒才改用快取（教會筆電離線分析一首歌會多好幾分鐘）；`analyze.py`／`tools/prepare_lyrics.py` 的 `--offline auto`（預設，伺服器不另外傳）在這次要用的模型（htdemucs、beat_this、設定的 Whisper、歌詞語言的對齊模型、開刷法時的 htdemucs_6s）都在 `models\` 時設 `HF_HUB_OFFLINE=1` 直接讀快取，缺一個就照舊連線下載（例如第一次開刷法、第一次分析中英以外的語言）。細節見 [architecture.md](architecture.md#模型下載第一次執行自動下載)。

Hugging Face 的遙測已關閉（`HF_HUB_DISABLE_TELEMETRY=1`）。VC++ 的連結只顯示給使用者，程式不會自己下載。建置時另外連 github.com（CPython、Inno Setup）與 raw.githubusercontent.com（繁中訊息檔）。

## 冒煙測試（packaging/smoke_test.ps1）

```powershell
powershell -ExecutionPolicy Bypass -File packaging\smoke_test.ps1                      # dist\ 最新的安裝檔，只裝基本元件（約 40 MB）
powershell -ExecutionPolicy Bypass -File packaging\smoke_test.ps1 -Full -SongMp3 library\test_song\test_song.mp3
```

靜默安裝到 `-WorkDir`（預設 `%TEMP%\karastrum-smoke`）下**含中文與空格**的資料夾（程式、`KARASTRUM_LOCAL`、`KARASTRUM_DATA`、`KARASTRUM_ASCII_DIR` 都在裡面，不碰真正的「文件」與 `%LOCALAPPDATA%`，`/NOICONS` 不建捷徑）→ 啟動器（隱藏視窗、不開瀏覽器）→ API 與頁面檢查（含 `/api/quit` 沒有或錯的 token 回 403、跨站安裝回 403）→ 首次設定 → 逐項列出自我檢查 → 用 `tests/setup_e2e.py --url` 在瀏覽器檢查頁面 → `launcher.pyw --stop` → 靜默解除安裝，確認程式資料夾、本機資料、ASCII 模型資料夾、登錄與開始功能表捷徑都清掉、曲庫還在。

| 參數 | 說明 |
|---|---|
| `-Installer` | 預設 `packaging\dist` 裡最新的 `KaraStrum-Setup-*.exe` |
| `-Full` | 另裝分析元件與模型（CPU 約 4 GB；不含選用的 htdemucs_6s），跑 `tests/deps_check.py --align zh`、透過 API 分析合成測試歌並確認分析時沒有再下載任何東西、沒用到沒選的 Whisper、用 `tests/evaluate.py` 評分；再開刷法開關分析一次（記錄要有「第一次需要下載吉他分軌模型」、timeline 要有 `strum_analysis`、之後 htdemucs_6s 算已下載，重新檢查會載入它），最後用系統的 Edge／Chrome 匯出主旋律譜 PDF 與 MusicXML |
| `-SongMp3` | `-Full` 用的測試歌（預設 `library\test_song\test_song.mp3`） |
| `-RealGpu` | 不假裝沒有顯示卡，改裝設定頁對這台電腦的建議（NVIDIA 約 7 GB） |
| `-Keep` | 測完不解除安裝 |
| `-Python` | 跑瀏覽器檢查的 Python（預設 repo 的 `.venv`，需要 selenium＋Chrome） |

這台電腦真的裝了 KaraStrum 時會拒絕執行（安裝與解除安裝用的是同一個 AppId）。結束碼＝失敗項目數，全過印 `ALL PASS`。不需要安裝檔的部分由 `tests/packaging_test.py`、`tests/setup_e2e.py` 涵蓋（見 [testing.md](testing.md)）。

## 已知限制

- **安裝檔沒有程式碼簽章**：下載與執行時 Windows SmartScreen 會顯示「Windows 已保護您的電腦」，要按「其他資訊」→「仍要執行」。
- **VC++ 執行階段要使用者自己裝**，而且需要系統管理員；安裝檔本身不帶、也不代為安裝。
- **中、英以外語言的對齊模型**在第一次分析該語言時才從 Hugging Face 下載（那次需要網路）；首次設定沒勾英文對齊模型的話，第一首英文歌也一樣；沒勾吉他刷法分析模型的話，第一次打開刷法開關也一樣（離線時那次只是沒有刷法分析）。
- **五線譜匯出**（實驗）要用電腦上的 Edge 或 Chrome 排版（安裝包只帶 OpenSheetMusicDisplay，不帶瀏覽器）；兩個都沒有時匯出頁改提供 MusicXML。
- 只支援 Windows 10／11 x64；內附 CPython 3.11，lock 檔要能在 Windows x64／CPython 3.11 找到 wheel 才建得出來。
- 「更新 YouTube 下載元件」裝的是 PyPI 上最新的 yt-dlp，不在雜湊鎖定範圍內。
