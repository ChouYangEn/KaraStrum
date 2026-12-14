# KaraStrum — 卡拉OK字幕 + 吉他和弦自動偵測 + 跟著原曲刷的練習工具

**貼上連結和歌詞，跟著原曲刷。** *KaraStrum: strum with karaoke lyrics.*

原名 AutoStrum（因為已有其他專案叫 Autostrum，2026-12 改名；舊版的曲庫與設定照常沿用）。

> **貼上 YouTube 連結和歌詞，一鍵產出卡拉OK歌詞＋吉他和弦＋刷法。全部在你的電腦上跑：免費、0 AI token 費用、歌曲不上傳。**

**看圖文介紹與使用步驟：[KaraStrum 專案介紹](https://claude.ai/artifact/R5TY8k23ncFiBEAvcqsKmy)**（離線版：[docs/artifact/karastrum-intro.html](docs/artifact/karastrum-intro.html)，下載後用瀏覽器直接開）

[![KaraStrum 專案介紹頁：播放器示意圖，逐字變色歌詞、刷法列、目前和弦與下一個和弦](docs/artifact/preview.png)](https://claude.ai/artifact/R5TY8k23ncFiBEAvcqsKmy)

**三步開始**（第一次要先[安裝](#安裝)）：

1. **雙擊 `start.bat`**，瀏覽器會自動開首頁。
2. 按 **＋ 新增歌曲**，貼 YouTube 連結（或選本機檔案），**貼上歌詞**，按「分析」。
3. 分析完按 **開啟播放器**，跟著原曲練。

完整步驟見下面的[使用](#使用)。

## 目前狀態：早期版本 0.x（實驗版）

**實際做過**
- 作者自己試用過基本流程（貼連結與歌詞、分析、開播放器）可以使用；試用的真實歌曲都是中文，英文只用合成測試歌測過。
- 播放器、歌譜放映、首頁、設定、安全性、匯出頁的瀏覽器自動測試（Selenium＋Edge）有跑並通過。
- 匯出的 `.mst` 與網頁匯出的內容在曲庫歌曲上逐位元組相同；0.4.0 Windows 安裝檔已放上 [Releases（最新版）](https://github.com/ChouYangEn/KaraStrum/releases/latest)，下載後的 SHA-256 與附檔相符。
- 歌詞與和弦在 29 首中文敬拜歌上實測（歌詞人工標註 15 首，直接貼 YouTube 說明欄）：放對的行 98.9%、找到的行 97.8%，和弦對原譜 F1 0.578；測試方法、數據與 0.3.0 退步的原因見[品質報告](docs/reports/2026-12-quality-regression.md)。

**還沒做**
- 難歌（混音厚、速度快、人聲突出）的和弦與刷法準確度較低（[#1](https://github.com/ChouYangEn/KaraStrum/issues/1)）；中文以外的語言沒用真人錄音測過（[#2](https://github.com/ChouYangEn/KaraStrum/issues/2)）。
- macOS、Linux 沒跑過（[#3](https://github.com/ChouYangEn/KaraStrum/issues/3)）；安裝檔沒在沒有 Python 的乾淨 Windows 上完整裝過（[#4](https://github.com/ChouYangEn/KaraStrum/issues/4)）；匯入頁的瀏覽器測試需要 Playwright，沒跑（[#5](https://github.com/ChouYangEn/KaraStrum/issues/5)）。
- 介面只有繁體中文（[#6](https://github.com/ChouYangEn/KaraStrum/issues/6)）；`.mst` 匯入一拍只留一個和弦，半拍的和弦會被略過（[#7](https://github.com/ChouYangEn/KaraStrum/issues/7)）。

**有問題請回報**
- 到 [Issues](https://github.com/ChouYangEn/KaraStrum/issues) 開一則，寫下作業系統、用的是安裝版或原始碼版，以及設定頁自我檢查或記錄檔（安裝版小視窗的「開啟記錄檔」）的內容。請不要附上歌曲音檔。

## 使用前須知

- **環境與硬體**：安裝版只支援 Windows 10／11 64 位元；原始碼版需要 Python 3.10–3.13，不需要 ffmpeg 或 C 編譯器。沒有 NVIDIA 顯示卡也能用 CPU 跑，比較慢：一首 3 分 42 秒的歌實測 GPU 約 33 秒、只用 CPU 約 2.6 分鐘（RTX 4070 那台，見 [執行時間](docs/architecture.md#執行時間)）。
- **需不需要 AI 帳號**：不需要。沒有呼叫雲端 AI、不用 API key、不用登入 Claude 或任何帳號、沒有 token 費用；用的是在你電腦上跑的模型（Demucs 分離人聲、beat_this 抓拍點、Whisper 找句子位置、wav2vec2 對齊逐字時間；中文歌可選用 Qwen3-ASR 做第二份逐字稿）。
- **第一次會下載什麼**：安裝版在設定頁下載分析元件與模型，約 4 GB（CPU）或約 7 GB（NVIDIA 顯示卡）；原始碼版第一次分析下載約 4.5 GB 模型。之後可以離線分析。
- **準確度預期**：和弦辨識是訊號處理的推估，難歌效果有限；播放器和歌譜裡**灰色加點線的和弦就是不確定的**，點一下就能改。
- **YouTube 影片說明請只留歌詞**：「從影片說明帶入」的內容常夾著歌名、詞曲製作名單、翻譯、連結。「整理歌詞」會用語音辨識挑出歌詞行、排成演唱順序（原文另存一份），但它只是輔助、不保證清乾淨；歌詞以外的文字會干擾對齊，分析前請檢查，只留歌詞。
- **資料存在哪裡**：安裝版的曲庫在「文件\KaraStrum\library」（解除安裝時保留），模型與設定在 `%LOCALAPPDATA%\KaraStrum`；從 AutoStrum 升級會沿用舊的 AutoStrum 資料夾。原始碼版的曲庫是 repo 裡的 `library/`，和安裝版的曲庫是分開的。
- **版權**：匯出的歌詞、歌譜與音檔仍屬原著作權人；KaraStrum 不散布任何歌曲，請只下載你有權使用的內容，在聚會中投影或印製請確認教會的 CCLI 等授權（見 [docs/scope.md](docs/scope.md#版權)）。

給一個 mp3/wav 加上正確的歌詞文字檔，自動產出：

| 輸出 | 內容 |
|---|---|
| `song.timeline.json` | 小節（真實 downbeat 時間、每拍時間、區域 BPM）、和弦（半小節解析度）、逐字歌詞時間、段落 |
| `song.lrc` | 行級 + 增強格式逐字 `<mm:ss.xx>` |
| `song.ass` | `\kf` 卡拉OK字幕（兩行交替） |
| `song.mst` | Mustisheet 吉他譜草稿（ChordPro 寫法，和弦塞在對應字前） |
| `player.html` | 單檔播放器：逐字變色歌詞、和弦＋和弦圖、依真實拍點亮起的刷法動畫、改和弦後重新匯出 |

分析（階段 A，Python）與播放（階段 B，純前端）分離：分析一次，之後只要 `player.html` + mp3 + `timeline.json`。

全部在本機執行：不呼叫雲端 AI、不需 API key、不產生 token 費用（細節見 [docs/architecture.md](docs/architecture.md)）。
安裝版唯一會自己連網的是**檢查更新**：每天最多一次向 GitHub 問最新的版本號（`GET https://api.github.com/repos/ChouYangEn/KaraStrum/releases/latest`，只帶 `User-Agent: KaraStrum-update-check`，不送任何資料），不會自動下載或安裝；設定頁可以關掉，關掉或離線時一切照常（見 [docs/security.md](docs/security.md#檢查更新)）。

---

## 安裝

### 方法一：Windows 安裝包（給教會同工，不用裝 Python）

1. 到 [Releases 的最新版](https://github.com/ChouYangEn/KaraStrum/releases/latest) 下載 `KaraStrum-Setup-x.y.z.exe`（Windows 10／11 64 位元），雙擊安裝，不需要系統管理員。出現「Windows 已保護您的電腦」時按「其他資訊」→「仍要執行」（安裝檔沒有簽章）。
2. 從開始功能表或桌面的 **KaraStrum** 啟動。會出現一個小視窗（使用期間不要關），瀏覽器自動打開首頁。
3. 第一次使用到首頁的「**設定**」按「開始安裝」：下載分析元件與模型約 4 GB（NVIDIA 顯示卡約 7 GB），只要做一次，中斷了再按一次會接著下載。裝完會自動自我檢查，沒通過會列出是哪一項。
4. 設定頁提示缺少「Microsoft Visual C++ 執行階段」時，先點頁面上的微軟連結裝好它（這一步需要系統管理員）。
5. 歌曲存在「文件\KaraStrum\library」，解除安裝時會保留。出問題時按小視窗的「開啟記錄檔」。

自己建安裝檔見 [docs/packaging.md](docs/packaging.md)。

### 方法二：Python 開發環境

需要 Python 3.10–3.13。**不需要 ffmpeg、不需要 C 編譯器。**

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate

# 1) 先裝 PyTorch（擇一）
#   NVIDIA GPU (CUDA 12.6)
pip install torch==2.8.0 torchaudio==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cu126
#   只有 CPU
pip install torch==2.8.0 torchaudio==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cpu

# 2) 其餘依賴
pip install -r requirements.txt
```

主要依賴：faster-whisper（ASR）、WhisperX（載入對齊模型）、選用的 Qwen3-ASR（中文歌詞第二份逐字稿）、Demucs（人聲分離）、beat_this（節拍）、librosa 等。完整清單與選用 backend（madmom、Chordino）見 [docs/architecture.md](docs/architecture.md#依賴一覽)。

第一次執行會自動下載約 4.5 GB 模型，之後可離線（見 [模型下載](docs/architecture.md#模型下載第一次執行自動下載)）。

---

## 使用

### 最快上手

1. 照上面「安裝」建好 `.venv`（只要一次；安裝包版直接從捷徑啟動，跳到第 3 步）。
2. **雙擊 `start.bat`**：黑色視窗是伺服器記錄（別關，`Ctrl+C` 結束），瀏覽器會自動開 `http://127.0.0.1:8765/` 首頁。
3. 照首頁的「使用教學」做：**＋ 新增歌曲** → 工作區五個步驟（下載 YouTube，或用本機的 mp3／mp4 → 歌詞〔可「從影片說明帶入」再「整理歌詞」〕→ 分析 → 選用：貼參考解答看準確率 → 開啟播放器／歌譜放映）。曲庫卡片可直接開播放器、歌譜／放映或回到工作區。

以下是命令列與各頁面的細節。

### 階段 A：分析

```bash
python analyze.py song.mp3 lyrics.txt
# 常用選項
#   --out-dir DIR          輸出位置（預設與音檔同資料夾）
#   --device cuda|cpu      預設自動
#   --title "歌名"
#   --strum D-DU-UDU --capo 0     寫進 .mst header 與 timeline
#   --no-chords            先不做和弦（最小可用版：A1→A2→A4）
#   --lang zh|en|ja|ko|es|fr|de|…   預設依歌詞文字自動判斷（支援的語言與授權見 docs/licensing.md#語音模型）
#   --asr-model large-v3   用來找句子位置的 Whisper 模型（可改 medium 省時間）
#   --no-asr               不跑 ASR，直接整首 forced alignment（也不整理歌詞）
#   --arrange auto|on|off  先用語音辨識把貼上的原文（可含歌名、詞曲、翻譯、每段只列一次）清乾淨並排成演唱順序，寫回 lyrics.txt（原文留在 .lyrics.raw.txt）；
#                          auto（預設）＝已有 [段落] 標頭且沒有要清的行時不整理
#   --min-confidence 0.25  行信心（0–1）低於此值 → 內插並標 uncertain
#   --beat-backend / --chord-backend   強制指定 backend
#   --strum-analysis on    吉他刷法分析（預設 off）：多跑一次 htdemucs_6s 分軌，偵測每段刷法，和弦也改讀分軌（較準、較慢）；
#                          off 時 timeline 沒有刷法欄位、和弦讀 no_vocals。首頁步驟 3 的開關就是這個選項
#   --chord-source mix     有分軌時和弦仍只讀 no_vocals（預設 stems：開刷法分析時讀吉他／鋼琴／其他／bass 分軌）
#   --chord-complexity full   列出辨識到的每個和弦（舊行為；預設 simple：換和弦少、少見的七和弦／slash／sus 要有明確證據）
#   --offline auto|on|off  auto（預設）＝這次需要的模型都已下載時不連 Hugging Face，直接讀本機快取（沒網路時從每檔重試 25 秒變成直接開始）；缺模型照舊下載
#   --force                忽略快取全部重算
```

中間產物在 `<out-dir>/<歌名>_work/`（`vocals.wav`、`no_vocals.wav`、各步驟 JSON 快取）。改了歌詞只會重跑對齊；改了程式碼，對應步驟的快取會自動失效。

`lyrics.txt`：每行一句（照實際演唱順序，重複的副歌要重複寫），可加段名行：

```
[Verse]
清晨的風吹過山岡
陽光灑在小路上
[Chorus]
一起唱這首歌
```

### 階段 B：播放器

直接用瀏覽器開 `player.html`（file:// 即可，不需伺服器），把 **mp3 + timeline.json 一起拖進去**（或用按鈕選）。所有處理都在瀏覽器內，不上傳。

- **歌詞**：當前行放大、逐字依時間做卡拉OK刷色、下一行預告；推估時間的字有虛線底線
- **和弦**：當前和弦（大字，可點擊修改）+ 和弦圖 + 下一個和弦與「N 拍後」倒數
- **刷法列**：一小節的 ↓↑ 箭頭（預設 `D-DU-UDU`，可選預設或自訂 `D U B X -`，一拍兩格）。
  正拍格用偵測到的 beat 時間，反拍格在兩個 beat 之間線性內插，游標也依真實拍點分段移動 —— 不是固定 BPM
- **控制**：播放/暫停、速度 0.5–1.0×（preservesPitch 不變調）、依段名的 A→B 循環、移調、Capo（只改顯示的和弦名與指型）、和弦提前提示 ms、畫面延遲補償（藍牙耳機用）
- **合成吉他**（預設關）：Web Audio Karplus-Strong，在每個刷點用原調和弦發聲
- **改和弦**：點大字和弦，或開「✎ 編輯和弦」後點小節。輸入 `G`（整小節）、`G D`（前後半小節）、`G . D .`（每拍）
- **匯出**：修正後的 `timeline.json`（永遠存原調）與 `.mst`（套用目前移調與 Capo）
- 快捷鍵：空白 播放/暫停、←/→ 5 秒、`[` `]` 上/下一小節；手機直式版面可用

---

## YouTube 下載

本機小工具：貼 YouTube 網址 → 下載成 mp3 → 貼歌詞按「分析」→ 直接在播放器開啟。

```bash
python server.py               # 只綁 127.0.0.1，預設埠 8765；--port 9000 可改
#   --open             自動開瀏覽器；埠上已經有 KaraStrum 在跑就只開瀏覽器（start.bat 用這個）
#   --library DIR      曲庫資料夾（預設 ./library）
# 瀏覽器開 http://127.0.0.1:8765/   （首頁：教學 + 曲庫 + 工作區；download.html 是舊的單頁版本）
```

1. 貼上單一影片網址（youtube.com / youtu.be / music.youtube.com；不下載播放清單），可先「預覽」標題、縮圖、長度，再按「下載 mp3」（有進度條）。
   **已經有檔案**：按「📁 使用本機檔案」選 mp3、mp4（或 m4a、wav、flac、mov…，影片只取聲音），會轉成 mp3 放進曲庫（`library/local_<雜湊>/`，`--max-upload` 預設 1 GB）。
   接著用檔案的歌名標籤或檔名在 YouTube 找原曲，列出幾個候選（長度相符、最可能）：要的話按「改用這個版本」下載 YouTube 版；找不到或不想換，直接用你的檔案分析。檔案內嵌的歌詞可在步驟 2「帶入」。
   不用 Shazam（沒有可用的公開 API）；可選用 AcoustID 聲紋辨識（預設關閉，見 [docs/licensing.md](docs/licensing.md#歌曲辨識找-youtube-原曲)）。
2. 下載完成後貼歌詞（格式同上面的 `lyrics.txt`），按「分析」：伺服器在背景執行 `analyze.py`，即時顯示 log。歌詞語言預設自動判斷，也可以在步驟 2 的語言選單指定（中、英、日、韓、西、法、德、義、葡、俄…）。
3. 完成後按「在播放器開啟」→ `player.html?audio=…&timeline=…`，不用再拖檔案。

檔案放在 `library/<影片 id>/`（已加入 `.gitignore`）：`<id>.mp3`、`meta.json`（標題、網址、長度、上傳者、下載時間、影片說明）、`<id>.lyrics.txt`，分析輸出 `<id>.timeline.json / .lrc / .ass / .mst`，以及選用的 `<id>.reference.json`、`<id>.compare.json`。下方「曲庫」列出所有已下載的歌。

- 依賴：`yt-dlp` + `imageio-ffmpeg`（已列在 `requirements.txt`；後者內含 ffmpeg 執行檔，**不需另裝系統 ffmpeg**）。伺服器本身只用 Python 標準庫。
- 一律轉成 mp3（分析流程用 soundfile 讀 mp3，不需 ffmpeg；m4a/webm 讀不了）。
- YouTube 常改版，下載失敗時先 `pip install -U yt-dlp`。yt-dlp 建議安裝 JS runtime（deno）以取得完整格式；沒有也能下載音訊，只會顯示警告。需要登入／年齡限制／會員限定的影片無法下載。
- 請只下載你有權使用的內容。

伺服器的 HTTP API 見 [docs/api.md](docs/api.md)。

## 歌譜檢視與放映（show.html）

同樣是單檔、離線可用（file:// 即可）。拖入 `song.timeline.json`（必要）與音檔（選用）；從 `server.py` 開啟時也可用 `show.html?timeline=<url>&audio=<url>`，並會出現 `/api/library` 曲庫清單（沒有伺服器時自動隱藏）。

- **歌譜總覽**：整首歌依段落排版，和弦標在**實際換和弦的那個字／詞上方**（與 `.mst` 匯出同一套規則：句中換和弦放在該字前、句首還在響的和弦放在第一個字、前奏／間奏／尾奏是只有和弦的行）。可移調、Capo（顯示指型）、字級、和弦開關、和弦圖、寬螢幕兩欄、列印（白底、段落不跨頁）。有音檔時點任一行即跳到該處播放。
- **放映模式**（`▶ 放映模式` 或 `P`）：16:9 大字、自動縮放填滿畫面；每頁 1 或 2 行＋下一行淡色預告、角落顯示段名；**樂團**（歌詞上方含和弦）／**會眾**（只有歌詞）；主題 黑（投影機）／深／淺；控制列閒置 2 秒自動隱藏、游標也隱藏。
  - **自動**：跟著音檔換頁（並可逐字變色）；此時 ←/→ 會跳到上一頁／下一頁的位置、空白鍵＝播放/暫停。
  - **手動**（現場沒有錄音時）：`→` `空白` `PageDown` 下一頁、`←` `PageUp` 上一頁（簡報筆送的就是 PageUp/PageDown）、`Home` `End`、`B`（或 `.`）黑幕、`1`–`9` 跳到第 N 段、`F` 全螢幕、`Esc` 離開。
  - **觀眾視窗**：開出第二個只有投影畫面的視窗（拖到投影機後按全螢幕或雙擊），由操作視窗用 BroadcastChannel／postMessage 同步頁數、主題、和弦開關、黑幕與逐字時間；操作者可在筆電上看歌譜或控制列。
- 測試：`python tests/show_e2e.py tests/data/test_song.wav tests/out/test_song.timeline.json`（歌譜文字逐行比對、和弦位置與 Python `build_mst` 逐字相同、移調/Capo、自動換頁、手動按鍵、黑幕、觀眾視窗同步、1920×1080 版面不溢出、列印 PDF、query 參數與曲庫清單）。

---

## 命令列工具（不開網頁也能用）

```bash
# 多語影片說明 → 依演唱順序排好的歌詞（會順便做人聲分離與語音辨識，結果快取給分析用）
python tools/prepare_lyrics.py library/<id>/<id>.mp3 description.txt -o library/<id>/<id>.lyrics.txt --title "歌名"   # --asr-model medium 給無顯卡機器，與 analyze.py 用同一個
# 參考解答（Chordify 和弦格 HTML 或 "| Bb | Cm7 F |" 小節文字）→ 乾淨的 JSON
python tools/answer_clean.py music_answer -o library/<id>/<id>.reference.json
# 分析結果 vs 參考解答：每拍正確率 + 逐小節對照
python tools/compare_reference.py library/<id>/<id>.timeline.json library/<id>/<id>.reference.json --rows 40
```

參考解答本身也是自動產生的（Chordify 約七到九成準），而且用字較簡單（不寫 sus、slash），所以主要看 **majmin**（根音＋大小調相同）；
exact 會因為 Cm7 / E♭、B♭ / B♭sus4 這類「差一個音」的寫法而偏低。實測《主我神》：majmin 87%、exact 53%、根音 88%。

---

## 已知限制

- 合成測試的人聲是逐字 TTS，比真人演唱「乾淨」；真實歌曲（混響、和聲、拖拍）的對齊誤差會比[測試結果](docs/testing.md)大，請以真歌再抽樣驗證。`uncertain` 標記與播放器內的虛線底線就是為此設計。
- 和弦辨識有錯是預期的（合成測試約 8 成），最常見是大小三和弦、slash 低音判斷；請在播放器內修正後匯出。
- madmom / Chordino 需要編譯器或外部 plugin，未裝時自動改用 beat_this / builtin。
- 非 4/4、3/4 的拍號（如 6/8）會依偵測結果分組，但刷法預設是為 4/4、3/4 設計。

---

## 技術文件

| 文件 | 內容 |
|---|---|
| [docs/architecture.md](docs/architecture.md) | 分析流程怎麼運作、**是否用到雲端 AI（沒有）**、依賴與 backend、模型下載、執行時間 |
| [docs/api.md](docs/api.md) | `server.py` 的 HTTP API |
| [docs/security.md](docs/security.md) | 安全設計、能不能架成網站、部署建議 |
| [docs/packaging.md](docs/packaging.md) | Windows 安裝包：怎麼建置、安裝後的資料夾與記錄檔、首次設定與自我檢查、第三方授權彙整 |
| [docs/release.md](docs/release.md) | 發佈新版本：版本號、CHANGELOG、建置、tag、GitHub release（安裝版的「檢查更新」看的就是它） |
| [docs/migrations.md](docs/migrations.md) | 存檔清單與格式版本、資料遷移的規則（備份、原子寫入、失敗還原、不降版、不讓快取失效） |
| [docs/export.md](docs/export.md) | 匯出架構：格式登錄、如何新增匯出格式 |
| [docs/scope.md](docs/scope.md) | 產品邊界：做什麼、不做什麼（放映功能不進本專案） |
| [docs/strum.md](docs/strum.md) | 刷法分析：流程與 timeline 刷法欄位格式、和弦信心 |
| [docs/melody.md](docs/melody.md) | 主旋律與鋼琴譜（實驗）：音高追蹤器比較、音符化、melody.json、MusicXML／MIDI、限制 |
| [docs/transpose-capo.md](docs/transpose-capo.md) | 播放器／歌譜的移調與 Capo 邏輯 |
| [docs/testing.md](docs/testing.md) | 合成測試歌、準確率驗收、E2E 測試 |
| [docs/development.md](docs/development.md) | 分支模型、版本號、CHANGELOG、發版檢查 |
| [docs/licensing.md](docs/licensing.md) | 授權說明：哪些用途可以、商業授權、貢獻者條款、第三方套件 |
| [docs/handoff.md](docs/handoff.md) | 開發交接單：目前狀態、未完成項目、下次從哪裡接 |
| [docs/artifact/](docs/artifact/) | 專案介紹圖文頁（[線上版](https://claude.ai/artifact/R5TY8k23ncFiBEAvcqsKmy)的快照）：功能、流程圖、使用步驟、匯出格式 |
| [docs/reports/2026-12-quality-regression.md](docs/reports/2026-12-quality-regression.md) | 0.3.0 品質退步的調查與 0.4.0 的修正：測試資料與評分方法、為什麼退步、各項實驗與數據、最難用的歌詞貼法、模型比較（Whisper、Qwen3-ASR） |
| [docs/plans/](docs/plans/)、[docs/research/](docs/research/) | 各功能的規劃書與調查報告（決策脈絡） |

變更紀錄見 [CHANGELOG.md](CHANGELOG.md)。

---

## 授權

**免費給大家用**：個人、教會、團契、學校等非商業用途，都可以自由使用、修改、分享。
商業使用需要另外取得授權，請到 [Issues](https://github.com/ChouYangEn/KaraStrum/issues) 聯絡。

授權條款：[PolyForm Noncommercial 1.0.0](LICENSE.md)，Copyright 2026 ChouYangEn0401。白話說明見 [docs/licensing.md](docs/licensing.md)，想一起改請看 [CONTRIBUTING.md](CONTRIBUTING.md)。
