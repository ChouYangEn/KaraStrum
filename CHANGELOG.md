# Changelog

本專案所有值得記錄的變更都寫在這裡。

格式依循 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號依循 [語意化版本](https://semver.org/lang/zh-TW/)。
版本號的唯一來源是 `karastrum/__init__.py` 的 `__version__`，每次發版另打 annotated tag `vX.Y.Z`。

## [Unreleased]

## [0.4.0] - 2026-12-15

這一版的重點：
- 修正 0.3.0 的歌詞退步：語音辨識不再用為說話設計的 Silero VAD，改成辨識整段分離出的人聲（29 首敬拜歌，聽到的演唱次數 70% → 96%）。
- 歌詞直接貼 YouTube 說明欄就能用：貼上的歌詞當成「文法」，整首歌一次找出最好的對法（重複段落、沒聽清楚的行、帶領者講話與字幕雜訊都處理）。15 首人工標註：放對的行 98.9%、找到的行 97.8%（0.2.0 用整理好的歌詞是 85%／83%）。
- 最難用的貼法也能整理：每段只寫一次、順序和演唱不同、標籤寫在行內或打錯字、整段寫成一行。
- 中文歌可以加上第二份逐字稿 Qwen3-ASR（選用，需要 8 GB 顯示卡，`python tools/fetch_models.py --qwen` 下載約 6.5 GB）。
- 和弦重調：29 首對原譜 F1 0.474 → 0.578，每行和弦數接近原譜，不再每行少一個和弦。
- 節拍與和弦改在第二個行程，和歌詞同時跑。
- 曲庫裡的舊歌要重新分析才會套用；重新分析會從原文重新整理歌詞，但會覆蓋 timeline（手動改過的和弦要重改）。
- 完整的調查與實驗報告：`docs/reports/2026-12-quality-regression.md`。

### Added
- README 新增「目前狀態：早期版本 0.x（實驗版）」（實際做過／還沒做／有問題請回報，還沒做的項目連到 GitHub issue #1–#7）與「使用前須知」（環境與硬體、不需要雲端 AI、第一次下載的大小、準確度預期、影片說明只留歌詞、資料位置、版權）
- `karastrum/vocal_activity.py`：人聲分軌上的歌唱偵測（能量，相對 97 百分位 −32 dB、絕對 −50 dBFS 以上），給插入行的人聲空間、時間窗與選用的 `ASR_REGIONS = "energy"`；`tests/vocal_activity_unit.py`
- 中文歌詞的第二份逐字稿 Qwen3-ASR-1.7B（`karastrum/qwen_asr_backend.py`、`analyze.py --second-asr auto|off`）：兩份逐字稿各排一次歌詞，
  用歌詞解釋得較多的一份；選了 Qwen 時兩邊都聽到的行用 Whisper 的時間（它的字時間比較貼近歌聲）。15 首人工標註、完整分析：放對的行 98.5% → 98.9%、
  找到的行 96.1% → 97.8%，沒有一首變差（Whisper 在整段主歌上編字的那首 90% → 100%）。只在中文、CUDA 顯示卡 ≥ 7.5 GB、模型已下載
  （`python tools/fetch_models.py --qwen`，約 6.5 GB）時使用，否則照舊只用 Whisper；每首第一次分析多約 1 分鐘。推論程式放在 `vendor/qwen-asr/`
  （Apache-2.0、未修改），不新增 Python 套件。試過但沒用：把歌詞當上下文提示（會寫出沒唱的歌詞）、用 Qwen3-ForcedAligner 取代 wav2vec2 對齊（句首較不準）；
  `tests/qwen_backend_unit.py`
- `analyze.py --jobs auto|1`：A2 節拍與 A3 和弦在第二個行程裡與 A4 歌詞同時跑（預設 `auto`）。兩者只讀 A1 的分軌；需要 htdemucs_6s 時先分離完才分出行程，兩個大 GPU 模型不同時佔記憶體。實測 3 分 17 秒的歌 A4 77 秒、A2＋A3 35 秒完全被蓋過，輸出與依序執行逐位元組相同

### Changed
- 歌詞整理改成一次全域最佳比對：歌詞行當文法（照文字往下免費、回到段首便宜、其他跳法貴），一條最佳路徑解釋整份逐字稿——每行配上一段逐字稿、結構上該唱但 Whisper 漏聽的行在前後句之間有人聲時插入、講話／即興／幻覺當雜訊。沒在路徑上的行才當沒唱（`lyrics_prep.arrange_lines`）。15 首敬拜歌、人工標的實際演唱順序：說明欄原文貼上，放對的行 98.5%、找到 96%（12 首都有結果的歌上：0.3.0 87%／63%；0.2.0 用整理好的歌詞 85%／83%）；字落在沒人唱的地方 4.2% → 0.7%（29 首）
- `--arrange auto` 一律整理（＝`on`）：照順序寫好的歌詞在錄音同意的地方原樣保留，只有唱得不一樣的重複與沒唱的行會改；lyrics.txt 旁有 `<stem>.lyrics.raw.txt`（程式寫的整理結果）時從原文重新整理，所以舊版整理壞的歌（例如漏了橋段）重新分析就會修好。`off` 照給的文字對齊
- 對齊：Whisper 聽到的字限制在它聽到的時間 −1／+2 秒內，也不再被「句首跑太遠」的修正搬到句尾前（句中長音）。比人工標的晚 1.5 秒以上的句首 17 → 14
- 和弦（builtin）：在 29 首敬拜歌（原譜每行和弦）上重新調參。`BASS_W`（低音證據的權重）0.15 → 0.6；`simple` 換和弦懲罰 3.0 → 1.0、拆半小節 60% → 45%、短於約 0.37 秒的和弦併入鄰居，slash／七和弦／sus 的先驗跟著加重（sus −0.03 → −0.40）。majmin F1 0.481 → 0.548（0.2.0：0.499），22 首變好、2 首變差；調性／和弦表獎勵維持 0.12（試過減半：真歌 F1 0.546、合成測試歌和弦 exact／majmin 91／96% → 78／83%）；整條分析（說明欄原文、新的歌詞時間）26 首：0.473 → 0.575（0.2.0 0.500），每行偵測到的和弦 2.8 → 4.2（原譜 5.2）；每行少一個和弦的問題沒了，slash／七和弦／sus 的比例回到原譜的程度（11%／13%／1%，原譜 11%／7%／1%）。和弦來源（去人聲 vs. 6s／4s 分軌、去鼓）量過差異在 ±0.01 內，不變
- 整理結果和給的歌詞只差空行或空白時，不改寫 lyrics.txt、也不產生 `.lyrics.raw.txt`（已經寫好的歌詞分析後保持原樣）
- 「not heard (dropped)」只列整份文字裡真的沒唱到的行（文字把重複寫出來時，用不到的複本不算）
- 最難用的貼法也能整理（`clean_lyrics`）：標籤寫在歌詞前面（`[Verse] 在乾旱…`、`Chorus: …`、打錯字的 `Chour: …`、`副歌：…`、`V1: …`）會拿掉標籤、標籤當段落；
  「男：」「女：」「合：」「(合)」這類演唱者標記在行中任何位置都拿掉；`Repeat Chorus x2`、`副歌重複兩次`、`(重複副歌)`、`x2` 這類指示行丟掉（「我要一次又一次」這種歌詞不會）；
  一整段寫成一行（20 字以上、三段以上以空白／標點分隔的短句）切成每行約 12 字，有錄音時再依演唱的停頓調整斷點（`resplit_rows`）。
  15 首、自動改寫成「每段只寫一次、標籤在行內、順序倒過來、加製作名單與指示行、錄音插入講話與字幕雜訊」：放對的行與找到的行 0.756 → 0.936（＝說明欄原文）；
  再把每段寫成一行：0.03 → 0.84／0.71（字層級 0.99／0.96，與原文相同；差在斷行與原本不同）。報告：`docs/reports/2026-12-quality-regression.md`
- 一行能拉多長改看「有人唱的秒數」（每字 1 秒＋3 秒，句中的間奏不算）：慢歌裡一句唱 22 秒、中間有 5 秒間奏的行不再被當成兩段誤接而丟掉；中間有人唱（Whisper 漏聽一段）時仍不接

### Fixed
- 歌詞嚴重退步（0.3.0）：faster-whisper 內建的 Silero VAD 是為說話訓練的，在分離出的歌聲上大半首被判成沒有人聲，整理歌詞就把真的有唱的行當成沒聽到刪掉、重複段落變少（29 首敬拜歌：19% 的歌詞行、30% 的演唱次數整個沒被聽到；《如鹿切慕溪水》整首只剩 6 個字）。現在 Whisper 解碼整段人聲分軌（`align.ASR_REGIONS`），聽到的演唱次數 70% → 96%（29 首；0.2.0 的 WhisperX 95%）。逐字稿快取改第 4 版，舊的會重做一次
- 逐字稿過濾把重複唱的尾奏整段丟掉：Whisper 的 `compression_ratio` 是每 30 秒一個值，一段「你爱不失败 永不放弃 永远不会离开」唱四次就超過 2.4。改看每段自己文字的壓縮比（29 首裡舊規則丟掉 108 個有唱的字、28 個別的）；另擋掉 Whisper 在靜音上寫的「詞曲／作詞／作曲 李宗盛」「請勿模仿」
- 說明欄裡一行兩句、有逗號和句號的歌詞（「惟有祢是我心所愛，我渴慕來敬拜祢。」）不再被當散文刪掉：只有 20 字以上或像說明文字（歡迎、訂閱、頻道、留言…）才算

## [0.3.0] - 2026-12-11

這一版的重點：
- 專案改名 KaraStrum（原名 AutoStrum），曲庫格式不變，改名不會重新分析任何一首歌。
- .mst 與 MuSheefect 雙向交換：匯出改成 MuSheefect v2 格式，也能匯入 MuSheefect v1／v2 的和弦譜。
- 檢查更新（向 GitHub Releases 查新版本，不會自動下載或安裝）與資料遷移框架（舊資料照常使用，啟動時自動升級格式）。
- 匯出頁（樂譜／音樂／歌詞三分頁），樂譜另有實驗性的主旋律譜、鋼琴譜 PDF、MusicXML 與 MIDI。
- 可以用本機的 mp3、mp4 等檔案新增歌曲，放進曲庫分析。

### Added
- 檢查更新：安裝版啟動時在背景向 GitHub Releases 查最新版本（每 24 小時最多一次、5 秒逾時、不擋啟動、離線安靜略過），只送一個 `GET https://api.github.com/repos/ChouYangEn/KaraStrum/releases/latest`（`User-Agent: KaraStrum-update-check`，沒有任何識別或資料）；語意化版本比較，草稿不看、預發行只有自己是預發行版才看。有新版本時首頁出現可關閉的橫幅（記住「不再提醒」的版本，更新的版本出現才再提醒）、設定頁新增「程式更新」區（「檢查更新」按鈕、自動檢查開關，存在 `settings.json` 的 `update_check`，預設開）、啟動器視窗多一列「開啟下載頁」「下載安裝檔」；附 `KaraStrum-Setup-*.exe` 與 `.sha256` 的連結，不會自動下載或安裝。開發版不自動檢查。`karastrum/update.py`、`GET /api/update`、`POST /api/update/check|dismiss|settings`、`tests/update_unit.py`；送出的內容寫在 `docs/security.md`，發版流程 `docs/release.md`
- 資料遷移框架（adjuster）：每種存檔帶整數格式版本（沒有欄位＝第 1 版，舊資料照常使用），伺服器啟動時（與 `python tools/migrate.py --check|--apply`）把落後的檔案逐版升級：先備份 `<檔名>.bak-v<舊版>`（只留 3 份）、原子寫入、失敗用備份還原並略過（首頁提示）、比程式新的檔案不動且那首歌唯讀（409，提示更新程式）、冪等可中斷、只改表示方式的遷移保留修改時間。第一個遷移：`settings.json`、`meta.json` 補上 `"schema": 2`（其他內容、換行、修改時間不變）；`timeline.json` 本來就有 `"version": 1`，不改寫（改寫會讓匯出快取重做）。**不會重新分析任何一首歌**：分析快取不依賴這些檔，測試在遷移前後比對快取依賴檔的 sha256＋修改時間與匯出指紋。`karastrum/migrate.py`、`tools/migrate.py`、`GET /api/migrations`、`/api/song`／`/api/library` 的 `newer_schema`、`tests/migrate_unit.py`；存檔清單 `docs/migrations.md`，新增遷移的步驟與發版檢查清單在 `CONTRIBUTING.md`
- 匯出頁「樂譜」分頁新增（實驗）：主旋律譜 PDF 與鋼琴譜 PDF（左手簡易／標準／分解三種難度）；進階：兩者的 PNG／HTML、MusicXML（MuseScore 可開、可修改）、MIDI（速度跟著原曲，可同步播放）。
  旋律從分析時分離的人聲推測，是草稿，不確定的音符灰色。五線譜用 OpenSheetMusicDisplay 3.0.0（BSD-3-Clause，內含 VexFlow MIT，`vendor/opensheetmusicdisplay/`）由系統 Edge／Chrome 在背景排成沒有 script 的靜態頁；
  找不到瀏覽器時改用 MusicXML；沒有分離人聲的舊分析顯示「需要重新分析」。`autostrum/exporters/score.py`、`_score_render.py`、`headless.dump_dom`；排版快取在 `<slug>_export/score/`
- 主旋律（實驗，第三輪 M0＋M1）：`autostrum/melody.py` 從分析時分離的人聲與逐字時間推出主旋律（SwiftF0 追音高，沒有時改用 pYIN；一字 1–3 音；格線照真實拍點 8／16 分／三連音；
  低信心的音標灰），存成側車檔 `library/<slug>/<slug>.melody.json`（timeline 不變）；`autostrum/score.py` 自己寫 MusicXML 4.0 主旋律譜（歌詞、和弦記號、段落）與 MIDI（tempo map 跟真實拍點，可與原曲同步）；
  命令列 `python -m autostrum.melody library/<slug>`。合成歌聲 `make_test_song.py --song melody`（純合成＋TTS／PSOLA，含殘響與和聲版）、`tests/melody_unit.py`、`tests/melody_bench.py`、`docs/melody.md`。
  實測：乾聲逐字音高 100%、起點格子 96%；殘響版 81%／72%（記錄為限制）；MusicXML 每小節時值 100%。依賴 `swift-f0==0.3.0`（MIT）。
  `--tracker fcpe` 可選用 FCPE（需自行安裝 torchfcpe，MIT，不在 requirements）；三追蹤器比較見 `docs/melody.md`，FCPE 幾乎沒有八度錯但殘響與和聲上較差，主追蹤器維持 SwiftF0
- 和弦信心：builtin 和弦辨識的每個和弦附 `bars[i].chord_changes[j].conf`（0–1；沒有 `conf` ＝確定），低於 `CHORD_LOW` 0.45 時另附第二名 `alt`；timeline 加 `analysis.chord_confidence: 1`。
  辨識結果本身不變。校正資料 21 首（《主我神》參考解答＋合成歌）合計 6389 拍：低信心組錯誤率是其餘的 6.0 倍、AUC 0.81、標示 6%。`tests/chord_bench.py --source/--conf`、`evaluate.py` 的 `[chord conf]` 段落
- 不確定的和弦標示：timeline 有和弦信心時，`conf < 0.45` 的和弦在播放器小節總覽與目前和弦、歌譜頁與其列印以灰藍 `#8fa3b8`（白底 `#6b6b6b`）加點狀底線標示（對比 ≥ 5.3:1，灰階仍可分辨）；
  正在彈的和弦維持琥珀色只加點線；改過的小節、放映模式（含練習視圖）不標；不加文字或圖例，提示「不太確定（信心 31%）…」。改和弦選單第一個是第二名的 `alt`；
  在改和弦對話框按「套用」（即使沒換）就算確認、不再標示。簡化和弦沿用原和弦的信心。刷法：推測（◐）段落的箭頭、實際刷點信心 < 0.5 的箭頭用同一灰藍色。
  樂譜匯出 HTML／PDF／PNG 新選項「標示不確定的和弦」（進階，預設開；只有帶信心的歌才出現）；ChordPro、OpenLyrics、PPTX、.mst 不標。舊 timeline 畫面與匯出內容不變
- 首頁步驟 3「🎸 吉他刷法分析」開關：預設關；分析過且有刷法的歌自動打開，否則記住上次選擇（localStorage）；已分析但沒刷法時按鈕變「▶ 補上刷法分析」，只補跑需要的步驟。
  4 分鐘的歌 GPU 約多 20 秒（無顯卡約多 1–3 分鐘）。`download.html`（舊單頁）一律不做刷法分析，記錄會提示到首頁工作區
- 分析開關後端：`POST /api/analyze {"strum": true|false}`（預設 false，非布林 400）；`GET /api/song/<slug>` 回 `has_strum`；進度條加 `[A5]` 階段
- Windows 安裝包 `AutoStrum-Setup-x.y.z.exe`（約 16 MB，Inno Setup＋內嵌 Python 3.11，免系統管理員）：啟動器小視窗（`launcher.pyw`，寫 `logs\launcher.log`、可開記錄檔）、
  首次設定頁 `setup.html`（依顯示卡選 CPU 或 NVIDIA 版，下載約 4／7 GB，可續傳取消；缺 Microsoft Visual C++ 執行階段時先停下並附官方連結）、
  安裝後自我檢查 `tools/selfcheck.py`（逐一 import、ffmpeg、PyTorch／CUDA、每個模型離線載入實跑，沒通過不算安裝完成、設定頁列出原因、可重新檢查）、
  關於／授權頁 `about.html`（版本、模型、第三方授權彙整自 `requirements.lock.txt` 全部套件與 `vendor/`、檢查更新）；解除安裝保留曲庫。
  `autostrum/setup_api.py`、`tools/fetch_models.py`、`packaging/`（`build.ps1`、`autostrum.iss`、`make_requirements.py`、`make_notices.py`、`smoke_test.ps1`）、
  `/api/setup/*`、`/api/about*`、`POST /api/quit`；`tests/packaging_test.py`、`tests/setup_e2e.py`；文件 `docs/packaging.md`
- 安裝包跟上第三輪：swift-f0 照 lock 進 requirements-analysis（含雜湊）與 THIRD-PARTY-NOTICES；安裝檔帶 `vendor/opensheetmusicdisplay/`，NOTICES 多 OSMD（BSD-3，含 VexFlow 等 MIT 全文）一節，vendor 檔與 VERSION.txt 的 sha256 不符時建置失敗；
  **htdemucs_6s 改成選用**：設定頁「吉他刷法分析模型（約 52 MB）」預設不勾、「模型齊全」不算它，第一次打開刷法分析時記錄先說明再自動下載，離線時只寫一行說明、這次不做刷法分析、其餘照常完成；
  自我檢查加 import swift_f0、主旋律／樂譜模組、SwiftF0 正弦波實跑、vendor 完整性（torchfcpe 沒裝列「略過」）；冒煙測試 `-Full` 另跑開刷法的分析與主旋律譜 PDF／MusicXML 匯出
- `tools/prepare_lyrics.py --asr-model large-v3|medium`（預設不變）；安裝版「整理歌詞」與「分析」都用設定頁選的 Whisper 大小，無顯卡機器不再多抓 large-v3
- 曲庫卡片、工作區標題列與歌譜頁曲庫清單顯示 YouTube 縮圖（下載時存 `library/<slug>/thumb.jpg`，同一首歌的不同版本一眼能分；舊歌在工作區點 ♪ 補抓）；`/api/library`、`/api/song` 的 `thumb`；`tests/thumb_test.py`
- 專案介紹圖文頁：README 標題下放[線上版](https://claude.ai/artifact/R5TY8k23ncFiBEAvcqsKmy)連結、預覽圖與三步開始；快照在 `docs/artifact/karastrum-intro.html`
- `.mst` 匯入（`autostrum/mst_import.py`）：`parse_mst` 讀 MuSheefect v1／v2 與自家匯出的 `.mst`（header、段落屬性、小節線、和弦歌詞行、可省略和弦 `[(G)]`、`N.C.`、`xN`、`>>`、跨行 `|: :|` 與房號、`capo-mode: raise`），回傳逐拍和弦、歌詞（字位置與和弦）、段落順序、速度、Capo；
  `clean_reference` 認得 `.mst` 就轉給它，所以工作區貼上參考解答、`tools/answer_clean.py` 與準確度比對都能直接用 MuSheefect 的和弦譜。測試 `tests/mst_unit.py`
- 播放器「簡化和弦」（`#simpleBtn`，快捷鍵 J，記在播放器設定）：與歌譜頁同一套規則（每小節最多換 2 次、只用基本和弦：七和弦／sus → 大三、m7 → 小三、不要分割和弦）；
  目前和弦、下一個、和弦圖、和弦譜、小節資訊、合成吉他與 `.mst` 匯出都用簡化後的和弦（不改原本的 timeline，匯出 timeline.json 不受影響）；開啟時鎖住「編輯和弦」
- 用本機檔案新增歌曲：工作區步驟 1「📁 使用本機檔案」選 mp3、mp4（或 m4a、wav、flac、mov…），上傳到本機伺服器、用內建 ffmpeg 轉成 mp3（mp3 不重新壓縮）放進曲庫；
  讀檔案的歌名、歌手與內嵌歌詞（步驟 2 可「帶入」）。之後自動用標籤或檔名在 YouTube 找原曲，列出候選（長度相符、最可能），可「改用這個版本」或直接用自己的檔案分析。
  選用的 AcoustID 聲紋辨識（預設關閉）；不使用 Shazam（沒有公開 API、非官方套件含 GPL 程式碼）。`POST /api/upload`、`POST /api/identify`、`GET /api/limits`、`server.py --max-upload`，
  `autostrum/media_import.py`、`autostrum/identify.py`
- 多國語言歌詞：`autostrum/languages.py` 列出能逐字對齊的語言與模型授權（中、英、日、韓、西、法、德、義、葡、荷、俄、波蘭、匈牙利、芬蘭、希臘、阿拉伯、波斯、烏克蘭、捷克、羅馬尼亞、瑞典、挪威、印尼、他加祿、土耳其）；
  依歌詞文字自動判斷語言（不用模型）；工作區步驟 2 的語言選單（整理歌詞與分析都用，每首歌記住）；「整理歌詞」可從多語說明擷取任一語言（同為拉丁字母的翻譯行用常見字分辨）。`GET /api/languages`
- 測試：`tests/import_test.py`、`tests/lang_unit.py`、`tests/import_e2e.py`（Playwright）
- 播放器、歌譜頁標題列「匯出」（從曲庫開啟時帶入目前的音檔 Key／指型／Capo）；播放器「存回曲庫」：存回改過的和弦、原調與段落刷法，
  第一次存時保留原分析結果（可在匯出頁還原），存回後歌譜頁與匯出頁都用修正版，未存就離開會先詢問
- 刷法留出集 `make_test_song.py --song holdout`、`strum_bench.py --holdout`（調參前寫好、定版後才跑）
- 移調／Capo 重新設計：播放器與歌譜頁改成「音檔 Key」（真的變調，−6～+6，速度不變，可和 0.5× 一起用）、「指型」（推薦 C／G／D／A／E、Am／Em／Dm）
  與自動算出的 Capo（0～11，8 以上標「太高」並建議指型）；設定每首歌記住、兩頁共用。音檔即時變調用 Signalsmith Stretch 1.3.2（MIT，`vendor/`）。
  有 Capo 時和弦譜與修改和弦用指型；合成吉他以指型＋Capo 發聲；`.mst` 有 Capo 時寫指型；匯出頁可由 `?transpose=&capo=&chords=` 帶入設定
- 樂譜匯出：PDF、PNG（一張長圖）、HTML（單檔）、ChordPro；可移調、Capo、指型／實際音、字級、欄數、紙張、和弦圖、頁尾版權文字。
  PDF／PNG 用電腦內建的 Edge／Chrome 在背景產生，找不到時改用瀏覽器列印
- 歌詞匯出：OpenLyrics XML（OpenLP／FreeShow；段落、演唱順序、可選和弦）、PowerPoint PPTX（16:9 黑底大字、每頁 2 行、純靜態）、SRT 字幕；「交給放映同工」組合
- 播放器刷法面板：三種模式（段落／實際刷點（實驗）／固定）、16 分與三連音格線（手機自動折行）、來源與信心標籤、提示與段落交界預告、
  「✎ 改這段」段落覆寫（可套用到同名段落、可還原、隨 timeline 匯出）、快捷鍵 M／S；合成吉他照實際刷點發聲。
  歌譜頁段名旁顯示段落刷法（「刷法」開關、列印照開關；放映模式不顯示），頁首改稱「預設刷法」
- 匯出「音樂／影片」：MP3 伴奏／人聲（分析時的分軌）；MP4 字幕影片（純色背景＋逐字變色歌詞＋原曲或伴奏，1080p／720p，4.5 分鐘的歌約 12 秒）；
  MP4 原影片（從 YouTube 重新下載，沿用下載的長度與大小上限，頁面提醒確認使用權）
- 刷法測試平台：刷法合成歌三首（`make_test_song.py --song strum`，htdemucs_6s 認得的吉他音色、逐刷點標準答案）、`tests/strum_bench.py`（L1 乾吉他／L2 完整混音跑分）、
  `strum_eval` 多首彙總與段落樣式指標、GuitarSet 評估（`tests/strum_datasets.py`，資料只放本機）、真歌離線標註工具 `tools/strum_label.py`
- 段落代表刷法改用樣式庫歸納（`pattern_backend: "library"`）：55 個常見敬拜／民謠刷法（含 3/4、6/8、16 分、三連音、切音 X、低音 B，與播放器預設一致）；
  段落內穩健投票（前奏、過門、最後一小節不會帶偏）、同名段落互相佐證；信心以合成資料校準（高信心逐格 99.8%、中 93.4%）。`autostrum/strum_presets.py`、`tests/pattern_unit.py`
- 匯出頁 `export.html`（樂譜／音樂／歌詞三分頁、即時預覽、ZIP 打包、常用組合、換上修正過的 timeline.json、匯出用歌名）與匯出 API；
  首頁曲庫卡片與工作區步驟 5 的匯出入口；使用教學最上方的四步驟與特點
- 匯出框架 `autostrum/exporters/`（新增格式＝新增一個模組）、`autostrum/sheet.py`（和弦放置與移調／Capo）、`autostrum/paths.py`（開發版 `./library`，安裝版 `文件\AutoStrum\library`）
- `docs/scope.md`（產品邊界）、`docs/export.md`；`tests/export_test.py`、`tests/export_e2e.py`
- 刷法分析 A5（`analyze.py --strum-analysis on|off`，預設 on）：另跑 htdemucs_6s 取吉他軌並快取，判斷吉他存在度（沒有可用吉他就退回預設刷法），
  逐小節刷點與段落代表刷法寫入 timeline（新增欄位，舊播放器忽略）。目前偵測是最簡 DSP 版，後續軌道改進。
  新增 `autostrum/grid.py`、`strum.py`、`strum_pattern.py`、`docs/strum.md`、`tests/strum_eval.py`、`tests/make_strum_fixture.py`
- `requirements.lock.txt`（可重現安裝）與 `tests/deps_check.py`
- `tests/bars_unit.py`（真歌拍點 fixture）；`evaluate.py` 新增不規則小節與長度異常指標；`player_e2e.py` 增至 27 項
- 授權：PolyForm Noncommercial 1.0.0（`LICENSE.md`，非商業免費使用／修改／分享，商業授權另洽）、
  `CONTRIBUTING.md`（貢獻者保留著作權並授權作者可再授權）、白話說明 `docs/licensing.md`
- `server.py`（只用標準庫、只綁 127.0.0.1）+ `download.html`：貼 YouTube 網址下載成 mp3（yt-dlp + imageio-ffmpeg，免系統 ffmpeg）、
  貼歌詞在背景跑 `analyze.py`（即時 log）、曲庫清單 `/api/library`，歌曲放在 `library/<影片 id>/`
- `show.html`：歌譜總覽（和弦標在換和弦的字上方，與 `.mst` 同規則；移調 / Capo / 列印）與放映模式
  （16:9 大字、樂團 / 會眾、黑 / 深 / 淺主題、跟音檔自動換頁或簡報筆手動換頁、黑幕、觀眾視窗同步）
- `player.html`：支援 `?audio=&timeline=` 直接載入；標題列連到下載頁與歌譜／放映（帶著目前的歌曲）
- `tests/show_e2e.py`
- 首頁 `index.html`（`/`）：「怎麼運作」流程、可收合的使用教學、曲庫卡片（狀態徽章、準確率、開播放器／歌譜放映／工作區）、
  單首歌的工作區五步驟（下載 → 歌詞〔從影片說明帶入、整理歌詞〕→ 分析 → 參考解答比對 → 練習／放映）；用 file:// 開啟時提示用 start.bat
- `start.bat`：雙擊啟動伺服器並開瀏覽器（已在執行就只開瀏覽器；沒有 `.venv` 時顯示安裝步驟）
- `server.py`：`/api/song/<slug>`、`/api/lyrics/prepare`、`/api/reference`、`/api/compare/<slug>`；`meta.json` 存影片說明；
  曲庫多 `has_reference`／`accuracy`；`--library`、`--open` 選項；job 多 `result` 欄位
- player / show / download 標題列加「首頁」連結；`tests/home_e2e.py`
- 解答清理 `autostrum/reference.py` + `tools/answer_clean.py`：Chordify 和弦格 HTML 或 `| C | G |` 小節文字 → 每拍和弦、調性、小節表
- 解答比對 `autostrum/compare.py` + `tools/compare_reference.py`：DTW 對齊拍點（容許參考答案某些段落拍格加倍／減半），
  回報 exact / majmin / root 每拍正確率與逐小節對照
- 歌詞整理 `autostrum/lyrics_prep.py` + `tools/prepare_lyrics.py`：從多語影片說明只取中文行，用 Whisper 逐字稿找出各段實際演唱順序
  （含重複、連續兩遍、只唱部分行），自動命名 Verse / Chorus / Bridge；ASR 結果快取在 `<song>_work/asr.json` 給分析共用

### Changed
- 專案改名 **KaraStrum**（原名 AutoStrum；已有其他專案叫 Autostrum）。標語：貼上連結和歌詞，跟著原曲刷。／KaraStrum: strum with karaoke lyrics.
  Python 套件 `autostrum/` → `karastrum/`（`python -m karastrum.melody`），安裝檔 `KaraStrum-Setup-x.y.z.exe`，環境變數 `KARASTRUM_*`，伺服器 Server 標頭 `KaraStrum/1`，
  網址 https://github.com/ChouYangEn/KaraStrum 。這一節以下的舊條目保留當時的名稱與路徑。
  使用者資料相容：曲庫 `library/` 格式不變（timeline 的 `analysis.generator` 只是說明，舊的 'AutoStrum 0.1.0' 照常讀）；
  分析快取以原始碼雜湊判斷，相關檔案（chords／strum／grid／beats／align／melody.py）與改名前逐位元組相同，改名不會重新分析任何一首歌；
  舊的 `AUTOSTRUM_*` 環境變數仍有效（新名優先）；已安裝版的 `文件\AutoStrum`、`%LOCALAPPDATA%\AutoStrum`（env、模型、設定）、`%ProgramData%\AutoStrum` 在沒有新名資料夾時照舊使用、不搬移；
  安裝程式 AppId 不變（就地升級）並移除舊名捷徑；瀏覽器 localStorage 鍵名（`autostrum.settings`、`autostrum.keys`、`autostrum.export.*`、`autostrum.show.*`、`autostrum.home.strum`）不改，播放器設定與每首歌的調性記憶都保留。
  改名前寫的 `.lrc` 標頭是 `[re:AutoStrum]`、旋律側車檔 `melody.json` 的 generator 仍寫舊名（為了讓快取雜湊不變），都不影響使用；歌譜 PDF 與樂譜匯出的快取會重做一次（幾秒，不用 GPU）
- `analyze.py --strum-analysis` 預設改 `off`（伺服器一律明確帶旗標）：off 時和弦讀 no_vocals、timeline 沒有任何刷法欄位，`.lrc`／`.ass`／`.mst` 與加入 A5 前逐位元組相同；`tests/strum_bench.py` 明確帶 on
- 和弦快取依來源分檔：`chords.json`（no_vocals）／`chords.stems.json`（分軌），開關來回切換不重算（chords.py 改了，舊快取會失效一次）
- `.mst` 匯出改成 MuSheefect v2（Python `build_mst` 與播放器、歌譜頁的匯出逐字相同）：header 加 `mst: 2`、`swing`、`id`、`source`，和弦寫成 Capo 指型時加 `capo-mode: raise`；前奏／間奏／尾奏改寫成小節線 `| [B] | [F#m] [G#] |`（原本單獨一行的 `[E]` 會被 MuSheefect 讀成段落）；
  歌詞中的 `|`、` #` 換全形、`[ ]` 拿掉；沒有換和弦的句子以 `[(X)]` 開頭；段名不重複（`Chorus 2`）；段落刷法、速度與 header 不同時寫 `@strum=`／`@tempo=`；整首寫出（不用 `>>`／`xN`）。舊的 `.mst` 讀者若只認 v1 寫法需注意（見 [docs/export.md](docs/export.md#mst-格式與-musheefect-雙向交換)）
- 和弦譜預設改為「好讀」：`analyze.py --chord-complexity simple|full`（預設 `simple`，只影響內建 `builtin`；timeline 記在 `analysis.chord_complexity`，`chords.json` 快取鍵包含它）。
  原本一首四個和弦的敬拜歌會出現 30–60 種和弦（`F#7/E`、`Bmaj7/F#`、`D#sus4/A`…）且每小節換好幾次；`simple` 換和弦懲罰加大（不再有短於一拍的和弦）、
  maj7／m7（七音常是三度的三次諧波殘留）、屬七、sus 與 slash 要有明確證據（大三和弦的第一轉位 D/F# 例外）、偏好局部調性（約 40 秒滑動視窗，轉調段落用自己的調）
  與整首歌已經常用的和弦，半小節換和弦要該半小節的和弦夠明確。五首真歌相異和弦 52／28／42／53／55 → 18／14／12／14／15、平均每小節換和弦 1.31 → 0.80；
  合成歌 exact／majmin 開發集 79.7／90.7% → 93.2／99.2%、留出集（未用來調參）61.4／89.3% → 85.7／96.4%。`full` 與改動前逐段相同。
  量測工具 `tests/chord_bench.py`
- 分析會先整理歌詞（`analyze.py --arrange auto|on|off`，預設 `auto`）：貼上的文字可以直接是 YouTube 說明欄——歌名、詞曲／製作名單、©／CCLI、英文翻譯行、
  連結與旁邊的說明文字、`Verse1`／`副歌` 這類光禿的段名都會清掉；每一行在人聲的語音辨識逐字稿裡找出所有唱到的地方，依實際演唱順序排列（說明欄每段只列一次、
  歌裡重複三次就列三次），沒聽到的行刪掉並在記錄寫出，不再硬配。整理後的歌詞寫回 `<slug>.lyrics.txt`（原文留在 `<slug>.lyrics.raw.txt`），工作區分析完看到的就是排好的歌詞；
  已有 `[段落]` 標頭且沒有要清的行時不再整理（重跑不會改動）。對齊改用每行在逐字稿裡的時間範圍當時間窗。`tools/prepare_lyrics.py --title`、`tests/lyrics_prep_unit.py`
- 歌詞語音辨識改直接用 faster-whisper（內建 Silero VAD 權重、逐字時間、`condition_on_previous_text=False`），不再經 WhisperX 的 ASR 路徑；
  逐字稿快取 `asr.json` 改版（第 3 版：每段多存 Whisper 的 no_speech／logprob／壓縮比），舊快取會自動重跑一次 ASR
- 段落標籤：名字本身已有數字的段落（Chorus 1、Verse 2）重複出現時不再加序號（原本會變成「Chorus 1 2」）
- 法、德、西、義的歌詞對齊改用 Apache-2.0 的 `jonatasgrosman/wav2vec2-large-xlsr-53-*`（WhisperX 預設的 VoxPopuli 模型是 CC BY-NC 4.0）；沒有寬鬆授權模型的語言（越南、丹麥、希伯來、克羅埃西亞、印地、泰）在分離人聲前就停下並說明原因
- 斷詞支援越南語聲調字母、希臘、西里爾、希伯來、阿拉伯、印度系文字；韓文同一個詞的音節之間不再放詞分隔符號；不在模型字彙裡的字母改用分解後的字母（é → e、한 → 字母）
- 匯出頁樂譜分頁預設 PDF；存回或上傳的 timeline 會檢查刷法與段落欄位，不合格回 400
- 和弦辨識改讀 htdemucs_6s 分軌（`--chord-source stems`，預設）：和弦音取自 guitar＋piano＋other、低音取自 bass 分軌（未調任何參數，只換輸入）。
  《主我神》majmin 88.0→89.1%、exact 53.7→59.4%；刷法合成歌與留出集 majmin 81–86%→89–94%。沒有可用吉他分軌或 `--strum-analysis off` 時自動改讀 no_vocals；
  `--chord-source mix` 可回到舊行為。A3 時間約為原本 1.9 倍（6s 分離移到 A3，A5 直接用快取）
- 刷法第二輪：格線依歌詞段落選（`detect_strums(sections=)`）；上刷門檻調低；方向只採用校準過的證據；悶音區算刷奏；樣式庫同分以鐘擺（下上交替）決定。
  合成 L1 段落 100%、樣式 100%；L2 段落 82.1%（全下刷在分離後的吉他軌上沒有方向證據、分離會失去悶音與尾奏，見 docs/strum.md）
- 匯出 Capo 上限從 9 改為 11；player／show 的 CSP 加 `'wasm-unsafe-eval'`（音檔變調的 WASM）
- 刷法偵測改為逐格打分：段落格線（8／16／三連音、swing，不再全曲單一格線）；方向以鐘擺＋「有沒有重打低音弦」的聲音證據，有明確交替參考段時可抓全下刷；
  新增悶音（實驗性）與分解 vs 刷奏判斷；刷點時間對齊第一條弦；吉他只是鋪底時給低信心。
  合成歌 L1 刷點 F1 76→98%、方向 86→95%；L2 F1 52→87%、段落逐格 51→87%；GuitarSet 刷奏 F1 67→79%
- 依賴加入 python-pptx（MIT）
- `.mst`／`.lrc`／`.ass` 改由匯出頁即時產生（`analyze.py` 照舊寫檔、內容不變）；有 Capo 且選指型時，`.mst` 的 `key:` 寫指型的調
- 有 A5 時第一次分析在 GPU 上多約 8–15 秒（CPU 約 45 秒；和弦改讀分軌後 12/07 重測：GPU 約多 20 秒、CPU 約多 1–3 分鐘）；工作資料夾多 4 個單聲道分軌 wav（約 95–160 MB）
- 文件拆分：README 只留介紹、安裝、使用與已知限制；技術細節移到 `docs/`（`architecture.md` 運作方式／是否用雲端 AI／依賴／模型／執行時間、
  `api.md`、`testing.md`、`development.md`、新增 `transpose-capo.md` 記錄移調／Capo 現況與待決提案），README 底部「技術文件」表連過去
- 內建和弦辨識的先驗：七和弦不再扣分、sus 扣分加重（-0.10）。以使用者提供的《主我神》Chordify 解答（709 拍）與合成測試歌掃 54 組參數：
  真歌 majmin 79% → 87%、exact 42% → 53%；合成歌 exact 83% → 87%
- beat-this 改從 PyPI 安裝並固定 1.1.0；主要依賴加上版本範圍

### Security
- timeline 刷法欄位在播放器與歌譜頁都先驗證再顯示；歌譜頁補檢查頂層 `strum`
- 前端 XSS：timeline／曲庫欄位一律跳脫、數值欄位先驗證；`?timeline=`／`?audio=` 只接受同源；觀眾視窗只收同源且配對視窗的訊息；外部連結只接受 http(s)
- `server.py`：CSP（以雜湊放行 inline script）、frame-ancestors、nosniff、Referrer-Policy、COOP／CORP；`Server` 標頭不帶版本
- 靜態檔改白名單（原本整個 repo 都讀得到，Windows 短檔名 `GIT~1` 可繞過隱藏檔過濾）
- 請求處理：Content-Length／Content-Type／Transfer-Encoding／Origin 嚴格檢查，連線逾時與連線數上限；錯誤訊息一般化
- yt-dlp：只用 youtube extractor、拒絕直播與播放清單、長度與大小上限、工作佇列上限、job TTL；
  新增 `--timeout --max-duration --max-filesize --max-queue --max-downloads --job-ttl`
- 影片標題以 `-` 開頭時改用 `--title=` 傳參；新增 `tests/security_e2e.py`

### Fixed
- `tests/mst_unit.py` 不再寫死 MuSheefect 範例檔的和弦與檔名（對方改範例就失敗或悄悄略過）：執行時 glob 它的 `data/examples/*.mst`、`tests/fixtures/*.mst`，每個檔只檢查 `parse_mst` 讀得出和弦、且和弦序列與 MuSheefect 自己的解析器一致（有短於一拍的和弦時以逐拍取樣比對，因為 `parse_mst` 一拍一個和弦），並列出檢查了哪些檔；`|: :|` 與 `<1.>`／`<2.>`、`xN`、`@tempo`、`[(X)]`、`N.C.`、`>>` 改由自備範本 `tests/data/mst_grammar.mst`（佔位歌詞，寫死預期和弦）涵蓋
- **離線分析不再卡好幾分鐘**：需要的模型都已下載時，分析與整理歌詞用 Hugging Face 離線模式直接讀本機模型，不再每個檔案連線重試約 25 秒；55 秒的測試歌在沒網路時從約 6.6 分鐘降到 27 秒，結果與有網路時逐位元組相同。
  缺模型時照舊連線下載（第一次開刷法分析、第一次分析中英以外的語言）。`analyze.py`／`tools/prepare_lyrics.py` 新增 `--offline auto|on|off`（預設 auto）；系統 proxy 設錯時模型齊全的分析也不再於人聲分離就失敗
- ChordPro 匯出：歌詞裡的 `[…]`、`{…}` 與行首 `#`（常見於從影片說明貼來的歌詞，如「[錄音 Recording]」「#讚美之泉」）不再被閱讀器當成和弦、指令或註解，改寫成 `( )` 與全形 `＃`；其他行與 `.mst` 相同（`sheet.cho_lyric`）
- 離線又還沒下載吉他分軌模型時，開刷法分析只試一次下載（A5 沿用 A3 的失敗結果），少等約半分鐘；記錄與結果不變
- demucs 從 Hugging Face 下載失敗、改從 Meta 伺服器下載時模型存在 torch hub 資料夾（`checkpoints/<sig>-<hash>.th`）；設定頁與自我檢查現在也認得這份，不會再顯示「第一次需要下載」
- 測試：`export_sheet_test` 帶曲庫時不再把歌詞裡的網址當成外部資源、不再要求沒有段落標記的真歌要有 ChordPro 段落（原本 40 項失敗）
- 同樣的歌詞再按一次分析時不再重寫 `lyrics.txt`、不刪 `.lyrics.raw.txt`，A4 對齊命中快取（以前每次都重跑，無顯卡約 100 秒）
- 分析記錄不再把沒安裝的選用 backend（madmom／vamp／autochord 的 `ModuleNotFoundError`）顯示成錯誤，改寫成「選用的 X 沒有安裝，改用其他方法；這不是錯誤」（原文進伺服器記錄）
- 語言選「自動判斷」時按分析或整理歌詞回 400「不支援這個語言」
- 歌詞對齊整首亂掉：WhisperX 的 ASR 每次執行都從 GitHub 下載 Silero VAD，連不上時卡約五分鐘後失敗，對齊卻「沒有時間窗」地繼續，加上貼上的說明欄把製作名單當歌詞、
  一句歌詞拉過整段間奏。現在 ASR 不連 GitHub（離線可跑），歌詞先整理再對齊（見 Changed）
- 歌詞整理：每行後都空一行的說明欄不再被當成一大段；與影片標題相同的行、《歌名》行、【歌名 Title】行不是歌詞也不是段落標頭（歌名本身也是歌詞的那一行仍保留）；
  Whisper 把長間奏後第一個字的時間釘在段落開頭（差 30 秒）的情況已修正；Whisper 在間奏／和聲上的幻覺（字幕台詞、幾個字抹過整段間奏）不再拿來定位
- 對齊：ASR 漏掉的行填進前後錨點之間時，時間窗限制在那段空檔裡真的有人聲的範圍（不會被放進前奏）；一行拉超過「每字 2 秒＋3 秒」視為硬配，改內插並標 uncertain
- 歌詞整理第二輪：第一輪沒配到的行只在沒有錨點、唱了超過 8 秒的長空檔裡以較低門檻再找一次（例：Whisper 聽不清的過門段）；配不到的行仍照實列為「沒聽到」
- 載入帶 `edited` 標記的 timeline 不再一開頁就出現離開提示；刷法 UI 的 E2E 改為資料驅動，可直接跑 `analyze.py` 的輸出
- 人聲／吉他分離固定亂數種子：同一首歌重新分析結果相同，`evaluate.py` 可重現（不讓既有快取失效）
- 4/4 拍一小節只出現三個刷法：`autostrum/beats.py` 改以動態規劃整理拍點（補漏拍、刪重複拍與半拍、兩倍速段落拉回主拍）並同時決定小節位置。
  三首真歌拍數不符拍號的小節 12%／13%／20% → 0%／1.2%／0%，小節長度異常 25%／4%／8% → 0%／1.2%／0%；《主我神》majmin 86.6% → 88.3%。
  無法歸入拍號的小節保留實際拍數並標 `irregular`，補出的拍記在 `beats_est`；播放器刷法列留白並標「不規則：本小節 N 拍」。
  既有曲庫要重新分析才會套用（重新分析會蓋掉手改並匯出的和弦）
- 拍子層級選錯：beat_this 跟在八分音符上的段落（局部超過 140 BPM）在強拍落在偶數拍、且伴奏 onset 每兩拍才重複（或保留拍明顯較強）時減半，
  log 寫出 `tempo 176 → 88 (halved: eighth-note beats; …)`；拍號改以局部拍長計數，前後段速度不同的歌也能各自成小節。
  sEqW0BXLX9A（耶穌他愛你 所以有聖誕節）159 個 2 拍小節 → 74 個 4/4 小節（前段 70、後段 90 BPM，73/74 小節線落在偵測到的強拍上）；
  其他四首真歌（81／129／67／146 BPM）小節完全不變。`build_bars(..., onset=onset_envelope(no_vocals))`，`analyze.py`、`tests/chord_bench.py` 已傳入
- 中文（與日文）對齊模型首次只下載一份權重（約 1.28 GB，原本 2.55 GB）；已下載的快取照常使用
- `requirements.txt` 改為純 ASCII，修正 Python 3.11 內附 pip 在繁中 Windows 上的 UnicodeDecodeError
- `server.py`：瀏覽器中斷 `<audio>` range 請求時不再印出錯誤訊息

## [0.1.0] - 2026-11-27

### Added
- `analyze.py` + `autostrum/` 分析管線（階段 A）：
  - demucs 人聲／伴奏分離
  - beat_this（可選 madmom）拍點與 downbeat 偵測，小節保留真實時間與區域 BPM
  - WhisperX 找句子位置 + CTC forced alignment 逐字對齊，低信心行內插並標 `uncertain`
  - 和弦辨識（builtin，可選 Chordino），半小節解析度，含 slash 和弦
  - 匯出 `timeline.json`、`.lrc`（含增強逐字）、`.ass`（`\kf` 卡拉OK）、`.mst`（Mustisheet / ChordPro 草稿）
- `player.html` 單檔播放器（階段 B）：逐字變色歌詞、和弦與和弦圖、依真實拍點亮起的刷法軌、
  移調 / Capo、改和弦並重新匯出 `.mst`、A-B 循環、變速播放、合成吉他、手機版面
- `tests/`：合成測試歌曲產生器（中文 / 英文，含精確標準答案）、`evaluate.py` 量化評估、
  `player_e2e.py` 無頭瀏覽器端對端測試、`chord_diff.py`
- `.gitattributes` 固定文字檔為 LF、音訊／圖片／模型為 binary；`.gitignore` 排除產物與下載歌曲

[Unreleased]: ../../compare/v0.1.0...HEAD
[0.1.0]: ../../releases/tag/v0.1.0
