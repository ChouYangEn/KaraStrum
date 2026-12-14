# 本機伺服器 API（server.py）

> 回到 [README](../README.md#技術文件)

`server.py` 只用 Python 標準庫、只綁 127.0.0.1。啟動方式與使用說明見 [README 的「YouTube 下載」](../README.md#youtube-下載)。

請求規則：Host 必須是 loopback（127.0.0.1／localhost）；Origin 必須等於本伺服器（含埠）；POST 必須是 `Content-Type: application/json`，Content-Length ≤ 1 MB。唯一的例外是 `POST /api/upload`：`application/octet-stream`（不是 CORS simple request 的類型，別的網站無法不經預檢就送出）、Content-Length ≤ `--max-upload`、同時只收一個上傳。安全設計與部署建議見 [security.md](security.md)。


| 端點 | 說明 |
|---|---|
| `POST /api/info {"url"}` | 影片標題、長度、縮圖、是否已在曲庫 |
| `POST /api/download {"url"}` → `{"job"}` | 下載成 mp3；`meta.json` 另存影片說明 `description` 與縮圖網址 `thumbnail`（yt-dlp 回報的 `https://i.ytimg.com/` 網址，只當紀錄、頁面不用）；縮圖另存成 `library/<slug>/thumb.jpg`（16:9 置中裁切、長邊 ≤ 480 px、Pillow 重新編碼的 JPEG；先試一定存在、寬 480 px 的 `hqdefault`，再試 `hq720`／`sddefault`／`maxresdefault`／`mqdefault`，最多 4 個網址，抓不到不影響下載，job log 只多一行「沒有取得影片縮圖」） |
| `POST /api/upload`（檔案本身）→ `{"job","slug"}` | 匯入本機的音訊／影片檔（mp3、mp4、m4a、wav、flac、ogg、opus、aac、wma、m4v、mov、mkv、webm、avi）。Body 是檔案原始位元組，`Content-Type: application/octet-stream`，檔名放在 `X-Filename`（UTF-8 百分比編碼），`Content-Length` ≤ `--max-upload`。串流寫到 `library/.uploads/`，背景工作（`kind: "import"`）用內建 ffmpeg 轉成 `library/local_<sha1 前 10 碼>/<slug>.mp3`（mp3 只重新封裝、不重新壓縮；影片只取聲音），讀取檔案標籤（歌名、歌手、內嵌歌詞 → `description`），再找 YouTube 原曲（見下一列）。同一個檔案再匯入一次是同一首歌；原始檔轉完就刪 |
| `POST /api/identify {"slug"[,"query"]}` → `{"query","source","acoustid","candidates"}` | 只限本機匯入的歌：在 YouTube 找原曲。沒給 `query` 時依序用 AcoustID（選用）、檔案標籤、檔名組搜尋字；`source` 是 `acoustid`／`tags`／`filename`／`user`。`candidates`：`video_id`、`title`、`uploader`、`duration`、`thumbnail`、`url`、`duration_match`（長度差 ≤ 3 秒或 2%）、`score`、`best`（最多一個）。結果存在 `meta.json` 的 `youtube_match`。不會自動換掉音檔：使用者選了再用 `/api/download` 下載 |
| `POST /api/analyze {"slug","lyrics"[,"lang","strum"]}` → `{"job"}` | 存 `<slug>.lyrics.txt` 並執行 `analyze.py --lang --title --strum-analysis=on\|off`；`strum`（選填，預設 `false`）是首頁步驟 3 的「吉他刷法分析」開關：`true` → `--strum-analysis=on`，`false`／沒給 → `off`（一律明確帶，不依賴命令列預設），不是布林值回 400；模型快取裡還沒有 htdemucs_6s（安裝版首次設定沒勾）時，job 的 log 先寫「第一次需要下載吉他分軌模型（約 52 MB）…」，analyze.py 照常自動下載，下載失敗（離線）時只寫一行說明、這次不做刷法分析、其餘照常完成（見 [packaging.md](packaging.md#首次設定與自我檢查)）；歌詞與現有的 `<slug>.lyrics.txt` 相同（不計換行符號與頭尾空白）時**不重寫**，檔案時間與 `<slug>.lyrics.raw.txt` 都保留，所以只切換開關重新分析時 A4 對齊命中快取（`[cache] align.json`）；歌詞不同才重寫並刪掉舊的 `.lyrics.raw.txt`。進度條的階段依記錄行 `[A1]` `[A2]` `[A4]` `[A3]` `[A5]` `done:`；`lang` 是 `auto`（預設）或 `/api/languages` 的代碼，不是 `auto` 時記在 `meta.json` 的 `lang`。歌詞沒有 `[段落]` 標頭或還有要清掉的行（標題、製作名單、翻譯…）時，分析會先整理（`--arrange auto`）：整理後的歌詞**寫回** `<slug>.lyrics.txt`（原文留在 `<slug>.lyrics.raw.txt`），job 的 log 會有 `arranging: N lyric lines (zh) after cleaning`、（有的話）`ASR: K of N segments dropped as hallucination / smear`、`second pass: K line(s) found in long stretches the first pass left unmatched`、`sung order: Verse 1 → Chorus → …`、`not heard in the recording (dropped): 行 \| 行`、`arranged lyrics written to <slug>.lyrics.txt (the text as given: <slug>.lyrics.raw.txt)`；完成後 `GET /api/song/<slug>` 的歌詞就是整理後的；改寫過時 job 的 `result` 是 `{"arranged": true, "sung_order": "Verse 1 → Chorus → …", "dropped": ["沒聽到的行", …]}`，沒改寫時是 `null` |
| `POST /api/lyrics/prepare {"slug","raw"[,"lang"]}` → `{"job"}` | 從多語原文擷取一種語言的歌詞（`auto`：有 3 行以上中文就取中文，否則取最多的那種文字）、清掉標題／製作名單／翻譯／連結說明行、用語音辨識排成演唱順序（子行程執行 `tools/prepare_lyrics.py --title=<meta 的歌名>`，共用 `<slug>_work` 的人聲分離與 ASR 快取 `asr.json`）；log 依序有 `N lyric lines (zh) after cleaning`、人聲分離進度、`ASR: faster-whisper large-v3 (cuda, float16)`（安裝版用設定頁選的 Whisper 大小，與分析相同，以 `--asr-model` 傳入）或 `[cache] asr.json`、（中文且下載了 Qwen 模型、顯示卡 ≥ 7.5 GB 時）`ASR (second opinion): Qwen3-ASR-1.7B …` 或 `[cache] asr_qwen.json` 與 `transcript used: …`、`sung order: …`、（有的話）`not heard in the recording (dropped): 行 \| 行`；結果在 job 的 `result`，**不會自動存檔** |
| `POST /api/reference {"slug","raw"}` → `{"summary","chart"}` | 整理貼上的參考和弦（Chordify 和弦格 HTML、`\| C \| G \|` 小節文字或 `.mst` 和弦譜，見 [export.md](export.md#mst-格式與-musheefect-雙向交換)），存 `<slug>.reference.json` |
| `GET /api/compare/<slug>` | 和參考解答比對（逐拍/根音/大小調/小節準確率、逐小節表），快取在 `<slug>.compare.json` |
| `GET /api/song/<slug>[?fetch=1]` | `meta.json`（含格式版本 `schema`）+ 狀態旗標（`newer_schema`＝較新版本的 KaraStrum 存的、唯讀；`has_strum`＝目前的 timeline 是開著刷法分析做的，即有 `strum_analysis` 欄位〔沒偵測到吉他也算〕；伺服器依檔案時間快取，不必每次讀整份 timeline）+ 歌詞（`lyrics`＝存檔的 `<slug>.lyrics.txt`；`has_raw_lyrics`＝分析改寫過歌詞、原文還留在 `<slug>.lyrics.raw.txt`，原文本身不經 API 或靜態檔提供）＋ `thumb`（有 `thumb.jpg` 時是 `/library/<slug>/thumb.jpg`，否則 `null`；由伺服器依檔案決定，`meta.json` 裡的同名欄位不算）；`?fetch=1` 時若舊下載沒有影片說明或沒有 `thumb.jpg`（且有 YouTube 網址），會用 yt-dlp 補抓並存入（只缺縮圖、抓不到時不回 `description_error`）；什麼都不缺就不連網。只接受同源請求 |
| `GET /api/jobs/<id>` | `{"status","progress","log","error","result"}` |
| `GET /api/languages` | `[{"code","name"}]`：能做逐字對齊的歌詞語言（`karastrum/languages.py`；只列對齊模型是寬鬆授權的語言） |
| `GET /api/limits` | `{"max_upload","max_duration"}`：首頁在上傳前先檢查檔案大小 |
| `GET /api/library` | 曲庫清單（含 `source`：`youtube` 或 `local`）（含 `thumb`＝同源縮圖路徑或 `null`、`has_lyrics`、`has_reference`、`accuracy`＝大小調層級逐拍正確率、`accuracy_exact`） |

分析與整理歌詞共用同一個 GPU 名額（一次一個，其餘排隊）。

## 匯出 API

| 端點 | 說明 |
|---|---|
| `GET /api/export/<slug>` | 可用格式的描述（分類、選項、預覽方式），驅動 `export.html` |
| `GET /api/export/<slug>/<fmt>[/preview[/file]]` | 直接產生的格式：下載或預覽 |
| `POST /api/export/<slug>/<fmt\|zip>` → `{"job"}` 或檔案 | 帶選項產生；耗時的格式與 ZIP 走背景工作 |
| `GET /api/jobs/<id>/file`、`POST /api/jobs/<id>/cancel` | 取回或取消背景工作的檔案 |
| `POST /api/song/<slug>/timeline {"timeline"}` | 換上修正過的 timeline.json：播放器的「存回曲庫」與匯出頁的上傳都用這個。先驗證（結構、長度，以及刷法／段落欄位要符合 [strum.md](strum.md) 的契約，例如 `strum_user` 只能是 `D U X B -` 組成的刷法；不合格回 400、曲庫不變）；第一次換時原分析結果備份為 `<slug>.timeline.orig.json`；未分析或分析中的歌回 409 |
| `POST /api/song/<slug>/timeline {"restore":true}` | 改回分析結果（匯出頁的「還原分析結果」） |
| `POST /api/song/<slug>/title` | 修改匯出用歌名 |

匯出架構與如何新增格式見 [export.md](export.md)。匯出 API 另有 409（格式目前不能用，例如缺元件）。

## 安裝版：設定與關於

`setup.html`、`about.html` 與 Windows 啟動器用（`karastrum/setup_api.py`；安裝包整體見 [packaging.md](packaging.md)）。所有 GET 都要同站（Origin 沒有或是本伺服器，且 `Sec-Fetch-Site` 是 `same-origin`／`none`／沒有，否則 403），不接受查詢參數（400）；POST 照一般規則（Host、Origin、`application/json`）。開發版也能呼叫，但只回報自己這個 Python 環境、不會安裝任何東西。

| 端點 | 說明 |
|---|---|
| `GET /api/setup/status` | `version`、`installed`（安裝版模式）、`can_install`；`hardware`：`gpus`、`gpu`（可用的 NVIDIA 卡或 `null`）、`old_driver`、`min_driver`、`cpu_threads`、`ram`、`recommend {"variant","asr"}`、`vcrt {"ok","old","version","missing","url"}`；`disk_free`；`settings {"variant","asr_model"}`；`components.base {"state","download","yt_dlp"}`、`components.analysis {"state","variant","torch","download":{"cpu","cu126"}}`（`state`：`ok`／`missing`／`partial`／`outdated`）；`models[]`（`id`、`label`、`size`、`group`、`asr`、`present`、`needed`、`license`、`note`）、`models_ok`；`check`（上次自我檢查：`time`、`ok`、`stale`、`full`、`device`、`failed`、`checks[]` 每項 `id`／`group`／`label`／`ok`／`detail`／`error`，沒有 traceback）；`ready`（可以分析：元件、模型、目前環境的完整自我檢查都通過）、`base_ready`（可以下載）；`busy`（有分析／整理歌詞／下載／匯入／匯出在跑）、`job`（進行中的安裝工作 `{"id","kind"}` 或 `null`）。不含任何絕對路徑 |
| `POST /api/setup/estimate {plan}` | 同 install 的 body → `{"steps":[{"id","label","bytes"}],"download","disk","free"}`（還要做的步驟、下載量、需要的磁碟空間） |
| `POST /api/setup/install {"components"[,"variant","asr","english","strum"]}` → `{"job"}` | `components` 是 `base`／`analysis`／`models` 的清單（有 `analysis` 會自動加 `base`）；`variant`：`cpu`／`cu126`（預設依硬體；沒有可用的 NVIDIA 卡選 `cu126` 回 400）；`asr`：`medium`／`large-v3`；`english`：是否加英文對齊模型；`strum`：是否加吉他刷法分析用的 htdemucs_6s（選用，預設 `false`；沒裝時第一次 `/api/analyze` 帶 `strum: true` 會自動下載，`models_ok` 不算它）。其他欄位回 400。只限安裝版（開發版 409）；已有安裝或更新工作在跑 409；磁碟空間不足 507（訊息含需要與剩餘的 GB）。工作 `kind: "setup"`，執行中 `result` 是 `{"step","index","count","total","steps"}`，完成後是 `{"steps":[{"id","label","state"}],"check":{"ok","count","device"},"warnings","ready","base_ready"}`；失敗時 `error` 是給使用者看的訊息（例如缺少 VC++ 執行階段、自我檢查沒通過的項目），`result.steps` 標出哪一步 `error` |
| `POST /api/setup/check {}` → `{"job"}` | 只跑自我檢查（`tools/selfcheck.py`），開發版也可以；結果寫進 `status` 的 `check`，工作 `result` 是 `{"ready","base_ready","check":{"ok","count"}}`。已有安裝工作在跑 409 |
| `POST /api/setup/update-ytdlp {}` → `{"job"}` | `pip install -U yt-dlp`（取最新版，不經雜湊鎖定）；`kind: "ytdlp"`，`result` 是 `{"before","after","changed","restart"}`。只限安裝版（409），同時只能有一個安裝工作（409） |
| `POST /api/setup/open {"what"}` | 在檔案總管開固定的資料夾：`library`（目前的曲庫）、`logs`、`models`、`data`（`%LOCALAPPDATA%\KaraStrum`）；其他值 400 → `{"ok":true}` |
| `GET /api/about` | `version`、`installed`、`python`、`license {"name","notice","url"}`、`repo`、`has_notices`、`packages[]`（目前環境裝的每個套件 `name`／`version`／`license`）、`models[]`（`label`、`license`、`present`、`source`）、`notes[]`（`title`、`text`） |
| `GET /api/about/license`、`GET /api/about/notices` | `LICENSE.md`、安裝目錄的 `THIRD-PARTY-NOTICES.txt`（`text/plain`）；開發版沒有授權彙整檔，notices 回 404 |
| `POST /api/about/check-update {}` | 關於頁用：立刻查 GitHub 最新 release（同 `POST /api/update/check`）→ `{"current","latest","newer","url","installer","sha256"}`；還沒有 release 時 `latest` 是 `null`；連不上 502 |
| `POST /api/quit {}` | 啟動器用：要帶 `X-KaraStrum-Control: <token>`（啟動器以環境變數 `KARASTRUM_CONTROL_TOKEN` 交給伺服器的隨機值）。沒有或不符 403；伺服器沒有 token（開發版、不是由啟動器啟動）時 404。成功回 `{"ok":true}`，接著用 PID 結束所有工作的子行程與安裝指令，再關閉伺服器 |

安裝工作與 yt-dlp 更新可用 `POST /api/jobs/<id>/cancel` 取消（已下載的部分保留，下次接著下載）。

## 更新與資料版本

檢查更新（`karastrum/update.py`；送出的內容見 [security.md](security.md#檢查更新)）與啟動時的資料遷移（`karastrum/migrate.py`，[migrations.md](migrations.md)）。GET 照上一節：只回應同站請求、不接受查詢參數；POST 照一般規則。

| 端點 | 說明 |
|---|---|
| `GET /api/update` | 上次檢查的結果，**不連網**：`current`、`installed`、`enabled`（`settings.json` 的 `update_check` 不是 `false`，且沒有 `KARASTRUM_UPDATE_CHECK=0`）、`auto`（會自動檢查＝安裝版且 `enabled`）、`checked`（本機時間 `YYYY-MM-DDTHH:MM:SS` 或 `null`）、`status`（`ok`／`none`＝還沒有 release／`error`／`null`＝沒查過）、`error`（`offline`／`timeout`／`rate_limited`／`bad_response`／`http_<碼>`）、`latest`（不含 `v`）、`newer`、`url`＝`notes_url`（release 頁，一定在 `https://github.com/ChouYangEn/KaraStrum/releases/` 底下）、`name`、`notes`（release 說明前 2000 字，純文字）、`published`、`installer`／`sha256`（`{"name","url","size"}` 或 `null`：`KaraStrum-Setup-*.exe` 與同名 `.sha256` 附件）、`dismissed`、`banner`（首頁要顯示橫幅：`newer` 且比 `dismissed` 新） |
| `POST /api/update/check {}` | 立刻查一次（設定頁的「檢查更新」；自動檢查關掉時也可以），回同上的內容；查不到時 `status: "error"`（仍是 200）。安裝版存進 `update.json`，開發版只放記憶體 |
| `POST /api/update/dismiss {"version"}` | 這個版本不再顯示首頁橫幅（更新的版本出現時會再顯示）→ 同上；版本格式不對 400 |
| `POST /api/update/settings {"auto": true\|false}` | 自動檢查開關，存在 `settings.json` 的 `update_check` → 同上。只限安裝版（開發版 409）；`settings.json` 是較新版本的 KaraStrum 寫的 409 |
| `GET /api/migrations` | 啟動時資料遷移的摘要：`checked`、`migrated`、`failed[]`／`unreadable[]`（`{"item","kind"}`）、`newer[]`（`{"item","kind","version"}`）、`newer_songs`（slug 清單）、`ok`。`item` 是 slug 或 `settings`／`update`，不含路徑 |

自動檢查：安裝版伺服器啟動後在背景執行（距上次 24 小時以上、`auto` 為真），不擋啟動，5 秒逾時，失敗不顯示。

`GET /api/song/<slug>` 與 `GET /api/library` 的每首歌多一個 `newer_schema`：`meta.json` 或 `timeline.json` 是較新版本的 KaraStrum 存的。這種歌唯讀：`POST /api/analyze`、`/api/identify`、`/api/song/<slug>/timeline`、`/api/song/<slug>/title` 回 409（訊息請使用者更新程式），播放、歌譜與匯出照常。

## 錯誤碼

錯誤只回一般性訊息，細節（traceback、絕對路徑）只寫在伺服器的終端機 log。

| 狀態碼 | 意義 |
|---|---|
| 400 | Content-Length 為負數／非數字／重複，或參數錯誤 |
| 403 | Host 或 Origin 不符；需要同站的 GET（匯出、設定、關於）收到跨站請求；`/api/quit` 的 token 不符 |
| 404 | 不存在，或不在靜態檔白名單內；完成超過 TTL 的 job；開發版的 `/api/about/notices` 與 `/api/quit` |
| 409 | 歌曲正在分析中或還沒分析；匯出格式目前不能用；已有安裝工作在跑；開發版呼叫安裝／更新 yt-dlp／自動檢查更新開關；歌曲或設定檔是較新版本的 KaraStrum 存的（唯讀） |
| 411 | 缺少 Content-Length |
| 413 | 請求超過 1 MB（上傳：超過 `--max-upload`，在讀檔案內容前就回應並關閉連線） |
| 415 | Content-Type 不是 `application/json`（上傳：不是 `application/octet-stream`） |
| 429 | 工作佇列已滿；已有一個檔案在上傳中 |
| 501 | 不支援 Transfer-Encoding |
| 502 | 下載或外部工具失敗；檢查更新連不上 GitHub |
| 507 | 首次設定的磁碟空間不足（還沒開始下載） |

## 靜態檔

`library/.uploads/`（上傳暫存）與 `meta.json` 一律 404。只提供七個頁面（`index.html`、`player.html`、`show.html`、`download.html`、`export.html`、`setup.html`、`about.html`；開發版也提供後兩頁，只是不能安裝）、`library/<slug>/<slug>.{mp3,timeline.json,lyrics.txt}`、曲庫卡片的縮圖 `library/<slug>/thumb.jpg`（完全比對檔名，`image/jpeg`、帶 `CSP_OTHER` 與 `nosniff`；同資料夾的其他圖片、`<slug>.jpg`、大小寫不同的拼法一律 404）與音檔變調元件的兩個檔（`vendor/signalsmith-stretch/SignalsmithStretch.mjs`、`LICENSE.txt`，完全比對、帶 `CSP_OTHER` 與 `nosniff`），其他路徑一律 404（包含原始碼、`launcher.pyw`、`packaging/`、`tools/`、`.git`、`.venv`、`_work` 中間檔、`vendor/` 資料夾與 `VERSION.txt`）。頁面的 CSP 只對 `player.html`、`show.html` 多加 `'wasm-unsafe-eval'`（見 [security.md](security.md)）。

## 限制與參數

| 參數 | 預設 | 說明 |
|---|---|---|
| `--timeout` | 30 秒 | 連線逾時 |
| `--max-duration` | 900 秒 | 可下載的影片長度上限（`/api/info` 會先回報太長或直播） |
| `--max-filesize` | 100 MB | 下載檔案大小上限 |
| `--max-upload` | 1024 MB | 匯入本機檔案的大小上限；長度同樣受 `--max-duration` 限制 |
| `--max-queue` | 8 | 等待中的工作上限，超過回 429 |
| `--max-downloads` | 2 | 同時下載數 |
| `--job-ttl` | 3600 秒 | 完成的 job 保留時間 |

YouTube 下載只使用 youtube extractor，拒絕直播與播放清單；同一支影片重複下載會沿用同一個 job。同時連線上限 64。

