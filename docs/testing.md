# 測試與驗收

> 回到 [README](../README.md#技術文件)

沒有附帶受版權保護的歌曲，所以 `tests/` 用合成歌曲做可量化的驗收（有精確的標準答案）：

```bash
python tests/make_test_song.py tests/data          # 中文：4/4、速度在 88–96 BPM 漂移、含半小節換和弦與 slash 和弦、TTS 逐字人聲
python tests/make_test_song.py tests/data en       # 英文版
python analyze.py tests/data/test_song.wav tests/data/test_song.lyrics.txt --out-dir tests/out
python tests/evaluate.py tests/out/test_song.timeline.json tests/data/test_song.truth.json tests/data/test_song.lyrics.txt
python tests/player_e2e.py tests/data/test_song.wav tests/out/test_song.timeline.json   # 需 pip install selenium + Chrome
python tests/home_e2e.py library        # 首頁/工作區（需要 library/test_song；在暫存副本上跑真的 server.py）
python tests/strum_eval.py PRED.timeline.json TRUTH.json   # 刷法評估：刷點 F1、方向、段落逐格正確率（見 docs/strum.md）
# player_e2e／show_e2e 可直接跑 analyze.py 的輸出；刷法合成歌要配各自的 wav（音檔與 timeline 不同首時以結束碼 2 說明）
python tests/strum_unit.py              # 刷法偵測單元測試
python tests/pattern_unit.py            # 段落代表刷法：單元測試＋合成雜訊曲線與信心校準（--curve N）
python tests/make_test_song.py tests/out_strum --song strum   # 刷法合成歌三首：每段不同刷法、htdemucs_6s 認得的吉他、刷點標準答案（--no-vocals 不要人聲）
python tests/strum_bench.py [--code ../chord_catcher-strum-detect]   # 刷法跑分：L1 乾吉他／L2 完整混音經 A5，印表格與 CP2 門檻（約 15 秒，GPU）
python tests/make_test_song.py tests/out_strum --song holdout   # 刷法留出集 6 首（新樣式／速度／格線變化＋三首換種子），從不拿來調參
python tests/strum_bench.py --holdout   # 留出集跑分（與上一行同樣的 L1／L2 表格）；改了偵測或歸納先看開發集，定版後再跑這個
python tests/strum_datasets.py guitarset DIR [--download]   # GuitarSet（CC BY 4.0，只放本機）真木吉他 L1：刷點與方向（由六弦起音順序推導）
python tools/strum_label.py page library/<id>/<id>.timeline.json   # 真歌刷法標註：離線標註頁 → <id>.strum_label.html → <id>.strum_truth.json
python tests/export_media_test.py [--song library/<slug>] [--no-server]   # 影音匯出：mp3 分軌、mp4 字幕影片（逐字時間、取消）、原影片（mock yt-dlp）
python tests/export_sheet_test.py [--no-browser] [--no-server]   # 樂譜匯出：html/pdf/png/chordpro、找不到瀏覽器的 fallback
python tests/export_lyrics_test.py [--openlyrics-schema DIR]      # 歌詞匯出：OpenLyrics（可用官方 RelaxNG 驗證）、PPTX、SRT
python tests/thumb_test.py              # 縮圖：網址檢查、存檔、?fetch=1、白名單（假 yt-dlp，約 2 秒）
python tests/mst_unit.py [-v]           # .mst（MuSheefect v2）：匯出規則、parse_mst(build_mst(tl)) 和弦 == chord_events（含 capo 2 指型）、匯入邊界、自備文法範本 tests/data/mst_grammar.mst（寫死預期和弦）、MuSheefect 現有的每個範例（執行時 glob，只比 parse_mst 讀得出和弦且與其解析器一致，不寫死對方檔案的和弦）（../MuSheefect 不在就略過；只讀，python -B -I）（約 2 秒）
python tests/bars_unit.py               # 拍點整理／小節分組單元測試（約 1 秒，不需模型）
python tests/chords_unit.py             # 和弦單元測試：stems 讀哪些分軌、其他 backend 讀 no_vocals、退回條件、快取鍵含來源與複雜度、快取依來源分檔；simple／full 的平滑（短暫雜訊、弱七音、弱 slash 低音、局部調性跟著轉調、半小節門檻）；和弦信心（區段 margin、半小節覆蓋 × 信心、整小節取小、alt、不改和弦）（約 5 秒，不需模型）
python tests/chord_bench.py --real library [--synth OUT_DIR TRUTH.json ...]   # 和弦好讀程度（相異和弦數、每小節換和弦數、slash／七和弦／sus 佔比、短於一拍的段數）與合成歌準確度，simple 與 full 並列；讀 analyze.py 的 _work（不改），音符活化快取在 tests/out_real/
python tests/chord_bench.py --real library --synth tests/out_strum tests/out_strum/strum_pop.truth.json ... --source both --conf   # 和弦信心：每首標示比例、合成歌與《主我神》（reference.json）逐拍的「標示組錯誤率÷其餘」與 AUC（docs/architecture.md 的校正表）；合成歌先用 analyze.py --strum-analysis on 跑出 _work
python analyze.py SONG LYRICS --strum-analysis on --chord-source mix   # 開刷法分析、和弦仍只讀 no_vocals；與 stems 的輸出比和弦用（--strum-analysis 預設 off＝和弦讀 no_vocals）
python tests/import_test.py             # 本機檔案匯入＋找 YouTube 原曲：ffmetadata、標題、候選排序、AcoustID 解析、真的 server.py 上傳／拒絕／曲庫（YouTube 搜尋用假資料，約 10 秒，不需網路與模型；--online 另跑一次真的搜尋）
python tests/lang_unit.py               # 多語言：語言判斷、斷詞、詞界、字彙分解、模型授權表、從多語原文擷取一種語言（約 1 秒）
python tests/lyrics_prep_unit.py        # 歌詞整理：真實 YouTube 說明欄清理（標題／製作名單／翻譯行／段落標題）、合成逐字稿上的全域最佳比對（重複段落、插入沒聽清的短行、沒唱的行刪掉）、段落命名、ASR 單位時間、端到端；最差情況貼法（標籤寫在行內或打錯字、演唱者標記、指示行、整段寫成一行與依停頓斷行、段落只寫一次且順序與演唱不同、錄音裡的講話與字幕雜訊）、慢歌長句跨間奏（約 1 秒，不需模型）
python tests/vocal_activity_unit.py     # 人聲分軌的歌唱偵測與 Whisper 片段（換氣不切、間奏切、只有分離殘音＝沒唱）、逐字稿過濾留下重複唱的尾奏、擋掉靜音上的製作名單（合成音訊，約 1 秒，不需模型）
python tests/qwen_backend_unit.py      # Qwen3-ASR 第二份逐字稿（不需模型）：何時使用（語言、CUDA）、字時間組成段落、vendor/qwen-asr 檔案與 VERSION.txt 相符且可載入（沒裝 nagisa 也行）、asr_qwen.json 快取、失敗時退回只用 Whisper（約 5 秒）
python tests/import_e2e.py [shot_dir]   # 首頁本機檔案／候選清單／語言選單的瀏覽器測試（Playwright：pip install playwright；--chrome 指定瀏覽器）
python tests/security_e2e.py            # 安全性：XSS、CSP、白名單、請求限制、觀眾視窗（會啟動暫存伺服器，需 selenium + Chrome）
python tests/deps_check.py [--align zh]  # 依賴都能 import；--align zh 另外檢查中文對齊模型只下載一份權重
python tests/packaging_test.py          # 安裝包單元測試：make_requirements／make_notices（雜湊、授權、lock 與 licenses.json 不符就失敗、vendor 的 OSMD／VexFlow 授權與 sha256）、setup_api（元件狀態、硬體建議、安裝計畫、選用的 htdemucs_6s、取消、中文路徑的 TORCH_HOME、自我檢查）、fetch_models 續傳、分析與整理歌詞的 --asr-model、刷法開關第一次下載吉他分軌模型的記錄、launcher --stop（約 6 秒，不需網路與模型）
python tests/migrate_unit.py [--library DIR]   # 資料遷移：舊檔（沒有版本欄位）升級、冪等、注入失敗用備份還原、中斷後續跑、較新版本的檔案不動且歌曲唯讀（409）、原子寫入、備份只留 3 份、真曲庫（預設 ./library，只讀）的暫存副本遷移後都能載入、遷移前後快取依賴檔的 sha256＋修改時間與匯出指紋不變、tools/migrate.py 結束碼（約 4 秒）
python tests/update_unit.py              # 檢查更新（urlopen 全部換成假的，不連網）：版本比較表、草稿／預發行、請求只有一個 GET＋User-Agent、404／空回應／逾時／離線／格式錯誤／403、429 限流、24 小時節流、關閉檢查、略過的版本、開發版不自動查、API 的同站與參數檢查（約 2 秒）
python tests/setup_e2e.py [--url http://127.0.0.1:PORT]   # 安裝版設定頁／關於頁：在含中文與空格的暫存「安裝版」副本跑真的 server.py，用本機假 wheel 走完基本元件安裝＋自我檢查、同站與 /api/quit token、缺 VC++、版面與 CSP（約 20 秒，需 selenium + Chrome；--url 只瀏覽執行中的安裝版，冒煙測試用）
```

安裝檔本身的端到端測試（靜默安裝 → 首次設定 → 解除安裝）是 `packaging/smoke_test.ps1`，見 [packaging.md](packaging.md#冒煙測試packagingsmoke_testps1)。

最近一次結果（`evaluate.py`；抽樣 = 隨機 20 字）：

| 測試 | 小節線誤差 (max) | 歌詞起點 < 120 ms | 抽 20 字 | 文字 = 輸入 | 和弦（含品質+低音 / 根音+大小調） |
|---|---|---|---|---|---|
| 中文 55 s（0.4.0） | 23 ms ✅ | 50/53 (94%)，平均 49 ms（「害」差 662 ms，0.3.0 相同） | 19/20 | ✅ | 91% / 96% |
| 英文 55 s（0.4.0） | 23 ms ✅ | 46/47 (98%)，平均 39 ms | 20/20 ✅ | ✅ | 91% / 100% |
| 中文 3:42 (GPU) | 28 ms ✅ | 208/212 (98%)，平均 30 ms | 19/20 | ✅ | 80% / 85% |
| 中文 3:42 (CPU) | 28 ms ✅ | 206/212 (97%)，平均 40 ms | 20/20 ✅ | ✅ | — |

超過 120 ms 的少數字集中在「有你就不害怕」句尾：合成 TTS 的「怕」在對齊模型裡完全沒有反應（該處只輸出空白），屬於測試音源的問題；真歌請另外抽樣。
`player_e2e.py` 在中英文 timeline 上 23 項全過（刷點在拍點 ±5 ms 內亮起、逐字刷色、移調/Capo、改和弦、.mst 匯出與 Python 版逐字相同、A-B 循環、0.5× 播放、合成吉他、手機版面）。

**用真歌驗收**：照 `tests/evaluate.py` 開頭說明手寫一份 `truth.json`（downbeats + 抽 20 個字的起始時間），即可用同一支程式量測。

**和弦來源 mix → stems**（2026-12，`feat/chords-stems`；exact／majmin／root。合成歌用 `evaluate.py` 的和弦檢查加上根音，《主我神》用 `tools/compare_reference.py`）。
分軌版沒有調任何參數（只換輸入），開發集與留出集分開列；`--chord-source mix` 的輸出在下列 14 首上與改動前逐位元組相同（timeline 只差計時，.lrc/.ass/.mst 完全相同）。

| 歌 | mix | stems | 備註 |
|---|---|---|---|
| 合成測試歌 中文／英文 | 78／83／96、87／87／96 | 相同 | 6s 認不出吉他（存在度 0.00／0.01）→ 退回 no_vocals |
| 刷法合成歌三首（72 個和弦，開發集） | 62／86／94 | 78／94／96 | 逐首 majmin：83→88、92→100、83→96 |
| 刷法留出集六首（140 個和弦） | 46／81／84 | 61／89／94 | majmin、root 逐首持平或上升；exact 只有 strum_folk_v2 少 1 個（11→10） |
| 《主我神》dh_JyCY6-60（709 拍參考解答） | 53.7／88.0／88.9 | 59.4／89.1／89.7 | majmin 修好 45 拍、改壞 37 拍 |
| hr9ZyP1SElE（無參考） | — | — | 33.8% 的拍子和弦改變（大小調層級 24.6%），好壞未知 |
| skfvueij950（無參考） | — | — | 吉他存在度 0.015 → 退回 no_vocals，不變 |
