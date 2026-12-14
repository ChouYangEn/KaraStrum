# 架構與運作方式

> 回到 [README](../README.md#技術文件)

## 有沒有用到雲端 AI／token？

**沒有。** 整條分析流程都在本機執行，不呼叫任何雲端 AI API（Claude、OpenAI、Gemini 等），不需要 API key，也不會產生用量費用。

| 步驟 | 用的東西 | 在哪裡跑 |
|---|---|---|
| A1 人聲分離 | Demucs htdemucs（PyTorch 模型） | 本機 GPU / CPU |
| A2 節拍 | beat_this（PyTorch 模型）；選用 madmom | 本機 |
| A3 和弦 | 內建 `builtin`（純 numpy 訊號處理 + Viterbi，不是神經網路）；選用 Chordino / madmom / autochord；開刷法分析時讀 A5 的 htdemucs_6s 分軌（`--chord-source stems`）；每個和弦附信心 | 本機 |
| A4 歌詞整理＋對齊 | faster-whisper（Whisper large-v3，整段人聲分軌，不用 Silero VAD）找句子位置、排演唱順序；中文歌在 8 GB 顯示卡上另以 Qwen3-ASR-1.7B 做第二份逐字稿（選用模型，`karastrum/qwen_asr_backend.py`），用歌詞解釋得較好的一份 + wav2vec2 CTC 對齊模型（經 WhisperX 載入） | 本機 |
| 播放器／歌譜 | 純前端 JavaScript | 瀏覽器內，不上傳 |

會連網的只有：

- **第一次執行**從 Hugging Face / torch hub / JKU 伺服器下載模型權重（見下方「模型下載」），之後可離線。
- **YouTube 下載**（`server.py` 透過 yt-dlp）。
- **匯入本機檔案後找 YouTube 原曲**：用檔案的歌名標籤或檔名做一次 YouTube 搜尋（yt-dlp 的搜尋，只送出搜尋文字，不送出音檔）。離線時跳過，直接用本機檔案分析。
- **選用的 AcoustID 聲紋辨識**（預設關閉）：設定 `KARASTRUM_ACOUSTID_KEY` 並安裝 Chromaprint 的 `fpcalc` 才會啟用，送出的是聲紋（fingerprint），不是音檔。見 [licensing.md](licensing.md#歌曲辨識找-youtube-原曲)。
- `pip install` 安裝套件時。

## 運作方式

```
song.mp3 ─► A1 demucs htdemucs ─► vocals.wav ───────────────┐
                               └► no_vocals.wav (其餘三軌)    │
no_vocals ─► A2 beat_this / madmom DBN(3,4) ─► beats+downbeats ─► 小節（只用偵測到的 downbeat）    ┐ 第二個行程，
no_vocals ─► A3 和弦 backend ─► 和弦區段 ─► 每半小節取覆蓋最長 ─► 整小節相同則合併             ┘ 與 A4 同時跑
  （--chord-source stems：htdemucs_6s 的 guitar+piano+other ─► 高音 chroma、bass ─► 低音 chroma，見下）
vocals ───► A4 ⓪ 歌詞整理（--arrange，預設 auto＝一律整理）：faster-whisper 整段人聲的逐字稿（逐字時間）
                 （中文且有 Qwen 模型與 ≥ 7.5 GB 顯示卡：另以 Qwen3-ASR 逐段辨識人聲片段＋Qwen3-ForcedAligner 逐字時間，
                  兩份逐字稿各排一次，用歌詞解釋得較多的一份，--second-asr）→ 清掉標題／製作名單／翻譯／連結說明行
                 → 歌詞行當文法（照文字順序往下唱免費、回到段首便宜、其他跳法貴），一條最佳路徑解釋整份逐字稿（動態規劃）：
                   每行配上一段逐字稿（同音字感知），或沒聽清楚但結構上該唱時「插入」在前後句之間（要有人聲空間），
                   歌詞解釋不了的逐字稿（講話、即興、幻覺）當雜訊 → 演唱順序（重複段落照實列出）
                 → 寫回 lyrics.txt（原文留在 <stem>.lyrics.raw.txt，下次分析從原文重新整理）；每行帶著它在逐字稿裡的時間範圍與逐字錨點
              ① wav2vec2 CTC emission（WhisperX 對齊模型，整首一次）
              ② 每句時間窗：有整理時直接用 ⓪ 的時間範圍（沒聽到、夾在鄰句之間的行用鄰句的邊界）；
                 沒整理時用 ASR 文字與歌詞做同音字感知的 DP 比對
              ③ 整首「歌詞文字」做一次 CTC Viterbi forced alignment，每句限制在它的時間窗內；
                 Whisper 聽到的字另限制在它聽到的時間 −1／+2 秒內（長音上 wav2vec2 常認不出字，會把句首擠到後面）；
                 這些字之後也不會被「句首／句尾跑太遠」的修正搬走：句中一個長音（跟随你的脚……步）不是跑掉的字
              ④ 信心低的句子移除後重新對齊，再用前後句時間線性內插，標 uncertain
              ⑤ 字尾時間依人聲能量延伸；句內連續刷色
          ─► timeline.json / .lrc / .ass / .mst，Krumhansl key-finding 估調
```

- A5 刷法分析（`--strum-analysis on|off`，預設 `off`；首頁步驟 3 的開關，`/api/analyze` 的 `strum`）：htdemucs_6s 分出吉他軌 → 吉他存在度 → 逐小節刷點 → 段落代表刷法，詳見 [strum.md](strum.md)。
  開關打開時和弦也改讀這次分離的分軌（下一條）。伺服器在歌詞沒變時不重寫 `lyrics.txt`，所以只切換開關重新分析時 A1／A2／A4 都命中快取。
- A3 和弦來源（`--chord-source stems|mix`，預設 `stems`）：`stems` 讀 A5 那一次 htdemucs_6s 分離（同一份快取；A3 先分離，A5 直接用，`--force` 也只分一次）。
  高音 chroma 來自 guitar + piano + other 相加（不含鼓），低音 chroma 來自 bass 分軌（根音與 slash 和弦），兩者用同一個調音估計；
  之後的 NMF 近似採譜、模板、先驗與 Viterbi 參數和 `mix` 完全相同，沒有為分軌另外調參。只有 `builtin` 讀分軌，Chordino／madmom／autochord 只吃一個檔案，照舊讀 no_vocals。
  退回 no_vocals 的情況：`--strum-analysis off`（**預設**，也是首頁「吉他刷法分析」開關關著時；沒有 6s 分離）、吉他存在度低於 A5 的門檻（以鋼琴／pad 為主的歌，6s 分出的和聲軌常只剩幾 % 的能量，例如合成測試歌與《skfvueij950》）、分離失敗（例如離線時下載不到 htdemucs_6s；A5 沿用這次的失敗、不再分離第二次）。
  實際讀了分軌時 timeline 的 `analysis.chord_source` 是 `"stems"`；沒有這個欄位＝讀 no_vocals，所以 `--chord-source mix` 與各種退回的輸出和加入這個選項前逐位元組相同（只差計時）。
  和弦快取依來源分兩個檔：`chords.json`（no_vocals）與 `chords.stems.json`（分軌）；鍵仍含 backend、`chords.py` 原始碼、來源與複雜度。
  所以開關「關 → 開 → 關」時，第二次只多算分軌的和弦（與 6s 分離、A5），第三次 `[cache] chords.json` 直接命中。
  量測（majmin／exact／root，%）：《主我神》對參考解答 88.0／53.7／88.9 → 89.1／59.4／89.7；刷法合成歌三首 86／62／94 → 94／78／96；
  刷法留出集六首 81／46／84 → 89／61／94（逐首 majmin 與 root 都持平或上升，exact 只有 strum_folk_v2 少 1 個）；合成測試歌中英文沒有 6s 認得的吉他，退回 no_vocals，結果不變。
  另一首真歌《hr9ZyP1SElE》沒有參考解答，34% 的拍子和弦改變，好壞未知。不合用時加 `--chord-source mix` 回到舊行為。
- A3 和弦複雜度（`--chord-complexity simple|full`，預設 `simple`，只影響 `builtin`）：`full` 是原本的辨識器（每個和弦音都可當低音、七和弦不扣分、換和弦懲罰 0.5）。
  真歌因此出現 30–60 種和弦、每小節換好幾次。`simple`（參數在 `chords.SIMPLE`）：換和弦懲罰 1.0（一格約 93 ms）；
  短於 4 格（約 0.37 秒）的和弦併入分數較高的鄰居（`min_frames`）；
  maj7／m7 扣 0.15（它們的七音正好是三度的三次諧波，近似採譜去不乾淨：A → Amaj7、Em → Em7）、屬七 0.12、sus 再扣 0.40（F 被聽成 Csus4 是最常見的錯）；
  slash 大三和弦第一轉位（D/F#、G/B）扣 0.20、其他低音扣 0.48，低音要明顯強過根音；再做三次 Viterbi：先加「局部調性」獎勵（以前一輪的和弦在約 40 秒滑動視窗做 Krumhansl 估調，
  和弦音全在音階內 +0.12，轉調段落用自己的調），再加「整首歌的和弦表」獎勵（和弦家族＝根音＋大小調，以及完全相同的和弦，佔有聲時間 3% 以上得滿分 0.12）。
  `snap_to_bars` 只在兩個半小節的和弦各自佔該半小節 45% 以上時才拆開，否則整小節取多數。時間多不到 1 秒。
  低音證據的權重 `BASS_W` 0.6（兩種複雜度共用）。
  0.3.0 的值（換和弦懲罰 3.0、拆小節 60%、`BASS_W` 0.15）只在合成歌與一首真歌上調過，真歌每行少了約一個和弦。
  現在的值在 29 首敬拜歌（人工從原譜抄下每一行歌詞上的和弦）上量：每行唱的時間裡偵測到的和弦與原譜那行比（根音＋大小調，整首可移調）：

  | | majmin F1 | 根音 F1 | 每小節和弦 | 相異和弦 | slash／七和弦／sus（個數佔比） |
  |---|---|---|---|---|---|
  | 原譜 | – | – | – | 8.9 | 11%／7%／1% |
  | 0.2.0（`full`、`BASS_W` 0.15） | 0.499 | 0.541 | 1.60 | 37.3 | 20%／20%／18% |
  | 0.3.0 `simple` | 0.481 | 0.506 | 1.27 | 13.3 | 8%／3%／12% |
  | 現在 `simple` | 0.548 | 0.575 | 1.46 | 16.1 | 10%／12%／1% |
  | 現在 `full` | 0.524 | 0.567 | 1.61 | 40.8 | 26%／28%／20% |

  現在 `simple` 比 0.3.0 好 22 首、差 2 首（> 0.02），比 0.2.0 好 20 首、差 1 首。最大的一項是 `BASS_W`：只把它從 0.15 調到 0.6 就 +0.067，0.45–1.0 都差不多；
  換和弦懲罰 1.0–1.5、拆小節 0.4–0.45 各再加一點；slash／七和弦／sus 的先驗跟著 `BASS_W` 放大，讓這些和弦的比例回到原譜的程度，F1 幾乎不變。
  調性／和弦表獎勵試過減半（0.06）：真歌 F1 0.546（0.12 是 0.548）、相異和弦 19.0（16.1），合成測試歌 exact／majmin 78／83%（91／96%），所以維持 0.12。
  只用奇數首調參、在偶數首驗證，選到的設定在偶數首一樣好（0.550，0.3.0 0.495）。
  和弦來源：去人聲（no_vocals）、htdemucs_6s 的 guitar+piano+other／bass、去鼓的各種組合，在 `BASS_W` 0.6 下差異都在 ±0.01 內（`--chord-source stems` 不另外加分），所以不多做分離。
  和弦信心（`CONF`、`CHORD_LOW` 不變）在這 29 首上：標示不確定 8%（0.3.0 21%），標示組的錯誤率是其餘的 1.6 倍（0.3.0 1.3 倍）。
  下面的表是 0.3.0 參數時的量測（合成歌，這台機器上沒有重跑）：
  量測（`tests/chord_bench.py`，同一份音符活化）：

  | | 相異和弦（五首真歌） | 每小節換和弦 | slash／七和弦（時間佔比） | 合成歌開發集 exact／majmin（118 個） | 留出集（140 個，未調參） |
  |---|---|---|---|---|---|
  | `full` | 52／28／42／53／55 | 1.31 | 22%／23% | 79.7／90.7% | 61.4／89.3% |
  | `simple` | 18／14／12／14／15 | 0.80 | 11%／5% | 93.2／99.2% | 85.7／96.4% |

  18 種的是 fUijjKO3lYU：D 大調、最後轉 F 大調，兩段各自的和弦都在（F 段的 Gm、C/E 沒被 D 大調的偏好壓掉）。合成歌全是調內和弦，所以調性獎勵在這裡特別有利；
  真歌的借用和弦（例如 D 大調的 Gm）只要整首常出現就會留著，偶爾出現一次的則可能被改成調內和弦，需要時用 `--chord-complexity full` 或在播放器修改。
- A3 和弦信心（只有 `builtin`；`simple`、`full` 都有）：每個和弦多一個 `conf`（0–1，兩位小數），給畫面標示「不太確定」用。**不改變任何和弦**：
  21 首（曲庫 9 首真歌＋test_song、11 首合成歌）× 來源（mix／stems，有分軌的才有 stems）× 複雜度共 74 組，6402 個區段、4382 個小節的和弦與加入前逐一相同。timeline 欄位（全部是新增，`version` 維持 1）：

  ```json
  "analysis": {"chord_backend": "builtin", "chord_complexity": "simple", "chord_confidence": 1, ...},
  "bars": [{"chord": "Em", "chord_changes": [
      {"at_beat": 0, "chord": "Em", "conf": 0.82},
      {"at_beat": 2, "chord": "C",  "conf": 0.31, "alt": "Am"}]}]
  ```

  - 沒有 `conf`＝確定（舊 timeline、其他 backend、播放器裡改過的小節）。`alt` 只在 `conf < CHORD_LOW` 時出現：同一個半小節裡佔了至少四分之一的另一個和弦，否則是分數第二名的和弦家族（不會是 N 或同一個和弦）。上傳的 timeline（`validate_timeline()`）裡不合法的 `conf`／`alt`／`chord_confidence` 會被刪掉，不會整份拒收。
  - 顯示門檻只有一級：`chords.CHORD_LOW = 0.45`，`conf < 0.45` 才標示。`.mst`／`.lrc`／`.ass`／ChordPro／OpenLyrics／PPTX 等匯出都不寫信心。
  - 算法：Viterbi 解碼用的分數矩陣（`simple` 是加了調性／和弦表獎勵的最後一輪）上，每一格取「選中和弦的**家族**（根音＋大小調：七和弦、sus、轉位、slash 都算同一家）最高分 − 其他家族最高分」；
    每個 Viterbi 區段取這個差距的平均（截在 ±0.3），經 logistic 映到 0–1（`chords.CONF`：`simple` 中點 0.03、尺度 0.04；`full` 中點 −0.03、尺度 0.04，`simple` 有額外獎勵、差距整體較大）；
    每個半小節：`conf` ＝ 該和弦佔這個半小節的時間比例 × 它的區段信心依時間加權平均（兩個和弦搶同一個半小節自然變低）；整小節一個和弦時取兩半的較小值（`simple` 沒拆開的小節，另一半是別的和弦時就是 0）。
  - 它是為了這一個門檻校正的**排序分數**，不是機率。校正（`tests/chord_bench.py --conf`，逐拍、根音＋大小調層級；合成歌對標準答案，《主我神》對 709 拍參考解答）：

    | 複雜度／來源 | 拍數 | 錯的拍 | 標示 | 標示組錯誤率／其餘 | 比值（≥ 2.0） | AUC（≥ 0.70） |
    |---|---|---|---|---|---|---|
    | `simple`／mix（預設，開關關） | 1654 | 254 | 9% | 0.64／0.11 | 5.96 | 0.84 |
    | `simple`／stems（開關開） | 1515 | 102 | 4% | 0.39／0.05 | 7.39 | 0.85 |
    | `full`／mix | 1687 | 219 | 7% | 0.41／0.11 | 3.80 | 0.74 |
    | `full`／stems | 1533 | 117 | 3% | 0.46／0.06 | 7.35 | 0.83 |
    | 合計 | 6389 | 692 | 6% | 0.50／0.08 | 6.00 | 0.81 |

    分開看：`simple` 留出集 比值 8.2、AUC 0.87；《主我神》4.3／0.82（mix 4.5／0.82）；`full` 留出集 4.7／0.79。
    每首被標示的和弦比例：曲庫 9 首真歌在各自有的設定下都在 6–27%（《主我神》8–12%）；合成歌多半 0–10%（錯得少就標得少），
    最高是留出集 strum_pop_v2 的 `simple`／mix 36%——那一版有 38% 的拍子是錯的。中點與尺度是用全部有答案的資料、在「標示比例不超過 30%」的條件下挑 AUC 高的一組，留出集也在其中，所以留出集的數字偏樂觀。
  - 和規劃書的差異：規劃寫「同根音同性質的轉位算一組、區段取中位數」。實測這樣 `simple` 的 AUC 只有 0.73–0.76（同樣的標示比例），因為 D／Dmaj7、Em／Em7 這種同一家族的分數很接近、卻不算錯；
    改成家族、取截尾平均後 0.84。抓不到的錯：整段都被同一個錯和弦穩定解釋的（例如把 Bm 一路聽成 D，分數差距大）：留出集 `simple`／mix 116 個錯拍裡有 64 個沒被標示。
- 拍點整理（`beats.py` `fit_beats`）：beat_this 的原始拍點常漏拍、重複、跳兩倍速；以動態規劃同時決定保留哪些偵測、兩點間補幾拍、每拍在小節中的位置。
  仍無法歸入拍號的小節標 `irregular: true`，補出的拍列在 `beats_est`。
- 歌詞整理（`karastrum/lyrics_prep.py`）：貼上的常常是整段 YouTube 說明欄（歌名、詞曲、©／CCLI、英文翻譯、每段只列一次），
  直接對齊會把製作名單當歌詞硬配、一句歌詞拉過整段間奏。原則是**以貼上的文字為準、由錄音決定怎麼唱**：
  歌詞行組成一個文法（照文字往下一行免費、回到某段第一行 1、往後跳到某段 2、同一行重唱 2、其他跳法 4），
  一條最佳路徑從頭到尾解釋整份 Whisper 逐字稿（動態規劃，`arrange_lines`）：
  一行「配上」一段逐字稿得到它的同音字感知比對分數、每字減 0.9；Whisper 漏聽但結構上該唱的行「插入」在前後句之間、每字扣 0.6，
  而且前後句之間要有夠多人聲（人聲分軌能量偵測的歌唱時間，每字 0.22 秒，`vocal_activity.singing_spans`），不夠就不插；
  歌詞解釋不了的逐字稿（帶唱者講話、即興、幻覺）每字扣 0.3 當雜訊。沒在路徑上的行刪掉，記錄寫出 `not heard in the recording (dropped): …`
  （文字把重複都寫出來時，路徑用不到的複本不算沒聽到）。照順序寫好的歌詞（含重複）在錄音同意的地方原樣保留，
  只有錄音唱得不一樣（重複多／少唱、沒唱的行）的地方才改。這些成本在 15 首上單一參數各試三個值，整體差異都在 ±0.004 內，沒有特別調。
  量測（15 首敬拜歌，人工依三份逐字稿標出的實際演唱順序與起點，3 秒內同一行算對；表中是四種都有結果的 12 首）：

  | 整條 analyze.py | 放對的行 | 找到的行 |
  |---|---|---|
  | 0.2.0，整理好的歌詞 | 85% | 83% |
  | 0.3.0，整理好的歌詞 | 74% | 73% |
  | 0.3.0，說明欄原文 | 87% | 63% |
  | 現在，說明欄原文 | 98.5% | 96% |

  15 首全部：98.5%／96%。沒找到的主要是 Whisper 在一整段主歌上寫了別的字（幻覺），文字上完全沒有證據的地方。
  26 首（三版都有完整結果）的字落在人聲分軌沒聲音處：0.2.0 2.3%、0.3.0 4.2%、現在 0.7%。
  句首時間對照人聲分軌的起音（停頓後音量升起處，獨立於 Whisper 與人工標註）：中位數 +0.07 秒（0.2.0 +0.06）、±0.5 秒內 80%（0.2.0 77%）；
  Whisper 自己的字時間中位數早 0.8 秒，所以句首仍用 wav2vec2 對齊，Whisper 只當錨點。
  段落名：使用者的 `[Verse]`／`Verse1`／`副歌` 標頭照用，其餘依重複次數命名 Verse 1、2…／Chorus／Bridge。
  最難用的貼法：標籤寫在歌詞前面（`[Verse] 在乾旱…`、`Chorus: …`、打錯字的 `Chour: …`、`副歌：…`）拿掉標籤、標籤當段落；「男：」「女：」「合：」演唱者標記拿掉；
  `Repeat Chorus x2`、`副歌重複兩次` 這類指示行丟掉；一整段寫成一行（20 字以上、三段以上以空白／標點分隔的短句，`ROW_*`）先切成每行約 12 字，
  整理時再用逐字稿裡這一行最好的配對量每個斷點的停頓（下一段第一字的開始－這段最後一字的開始，除以這一行字與字之間的中位數），
  停頓超過 1.8 倍的斷點每多 1 倍便宜 10（`resplit_rows`；15 首實測換行處 2.3 倍、行內空白 1.3 倍）。
  每段只寫一次、順序和演唱不同、沒有標籤時，文法本身就排得出來（15 首自動改寫的壓力測試與說明欄原文相同）；詳見 `docs/reports/2026-12-quality-regression.md` 第 5 節。
  逐字稿先過濾（`clean_segments`）：Whisper 在間奏／和聲／靜音上的幻覺（「优优独播剧场」「Thank you for watching」這類字幕台詞黑名單、
  以「詞曲／作詞／作曲／編曲」開頭的製作名單、「請勿模仿」，
  Whisper 自己的靜音規則 `no_speech_prob > 0.6` 且 `avg_logprob < −1.0`——no_speech 是每 30 秒一個值、在分離出的人聲上幾乎都 0.8–0.98，單用會把整首丟掉——
  以及段落自己的文字壓縮比 > 2.4＝重複迴圈；不用 Whisper 的 `compression_ratio`：它也是每 30 秒一個值，一段重複唱四次的尾奏
  （「你爱不失败 永不放弃 永远不会离开」×4）就超過 2.4，29 首裡這條規則丟掉 108 個真的有唱的字、只擋掉 28 個別的）、
  幾個字抹過整段間奏的長段落（> 8 秒且每秒不到 0.4 字）都不拿來比對；一行在逐字稿裡若橫跨超過每字 1 秒＋3 秒，是稀疏逐字稿把兩段黏在一起，不算配到；
  有逐字時間的段落裁到字的範圍。插入的行時間窗限制在前後句之間真的有人聲（`singing_spans`）的範圍，不會被拉進前奏。
  說明欄的「句子」（有逗號又有句號）只在 20 字以上或像說明文字（歡迎、訂閱、頻道、留言、請…）時才當散文丟掉：
  「惟有祢是我心所愛，我渴慕來敬拜祢。」這種一行兩句、標點齊全的歌詞很常見，以前會被整行刪掉（《如鹿切慕溪水》四行剩兩行）。
  試過把歌詞行當 faster-whisper 的 `hotwords`：被 Whisper 當成提示照抄（40–60 秒的段落把整段歌詞列兩遍），位置全毀，所以預設關閉（`USE_HOTWORDS`）。
  `--arrange auto`（預設，＝`on`）：一律整理；lyrics.txt 旁有 `<stem>.lyrics.raw.txt`（這個程式寫的整理結果，使用者送出別的歌詞時伺服器會刪掉它）
  就從原文重新整理，所以舊版本整理壞的歌重新分析就會修好；`off` 照給的文字對齊。`--no-asr` 時不整理。
- ASR 直接用 faster-whisper，解碼整段人聲分軌（`word_timestamps=True`、`condition_on_previous_text=False`，不開 `vad_filter`）。
  0.3.0 開了 faster-whisper 內建的 Silero VAD：它是為說話訓練的，在分離出的歌聲上大半首被判成沒有人聲——29 首敬拜歌裡 19% 的歌詞行、
  30% 的演唱次數整個沒被聽到（《如鹿切慕溪水》整首只剩 6 個字），整理歌詞就把真的有唱的行當成沒聽到刪掉、重複段落也少了。
  WhisperX（0.2.0）把 VAD 片段併成 30 秒的區塊整塊解碼，所以沒這個問題；faster-whisper 的批次模式＋Silero 一樣會漏（量過）。
  整段解碼在靜音上會冒出「詞曲 李宗盛」「字幕…」這類幻覺，由 `clean_segments` 擋掉。`align.ASR_REGIONS = "energy"` 改成只解碼人聲分軌有聲音的片段
  （`karastrum/vocal_activity.py`：相對 97 百分位 −32 dB、絕對 −50 dBFS 以上，最多 28 秒一段）：找到的行 87%，整段 94%，所以預設整段。
  原本經 WhisperX 的 ASR 路徑每次執行都會連 GitHub：WhisperX 以 `torch.hub.load("snakers4/silero-vad")` 載入 Silero，沒指定分支時
  torch.hub 即使模型已在快取裡也先連 `github.com/…/tree/main` 查預設分支（`torch/hub.py` 的 `_parse_repo_info`；斷線會很快改用快取，
  proxy 設錯或連線不回應時 `urlopen` 沒有逾時，就卡好幾分鐘），失敗後對齊會「沒有時間窗」地繼續做出一團糟的結果。
  指定分支（`snakers4/silero-vad:master`）或改用本機路徑就能解決；0.3.0 改用 faster-whisper 時連 VAD 的用法也換成丟掉不像說話的部分，才造成退步。
  現在不用 VAD，離線也能跑。逐字稿快取在 `<stem>_work/asr.json`（整理歌詞與分析共用；格式第 4 版，舊的逐字稿會重做一次）。
- 第二份逐字稿（中文、選用）：Qwen3-ASR-1.7B（2026-01，Apache-2.0，訓練資料含歌聲與帶伴奏的整首歌）。`karastrum/qwen_asr_backend.py`
  逐段辨識人聲分軌有聲音的片段（`vocal_activity.asr_clips`，≤ 28 秒），字時間來自 Qwen3-ForcedAligner-0.6B；兩份逐字稿各排一次歌詞，
  用「逐字稿裡被歌詞解釋的比例」較高的一份（被 `clean_segments` 丟掉的幻覺算沒解釋），選了 Qwen 時兩邊都聽到的行改用 Whisper 的時間與錨點
  （`lyrics_prep._retime`：依行文字與順序對起來、時間差 ≤ 20 秒；Qwen 對齊器在重複的行上會落到相鄰那一次）。
  只在量過的條件下用：中文、CUDA 顯示卡 ≥ 7.5 GB（兩個模型峰值 5.9 GB）、模型已用 `tools/fetch_models.py --qwen` 下載（約 6.5 GB，分析不會自己下載）；
  否則照舊只用 Whisper（`--second-asr off` 也可關掉）。快取在 `<stem>_work/asr_qwen.json`，出錯（例如顯示卡記憶體不足）退回只用 Whisper。
  推論程式在 `vendor/qwen-asr/`（未修改；pip 套件會帶進 gradio 等 38 個用不到的套件）。15 首人工標註、完整 analyze.py：

  | 逐字稿 | 放對的行 | 找到的行 | 字層級找到 |
  |---|---|---|---|
  | 只用 Whisper | 98.5% | 96.1% | 96.5% |
  | Whisper＋Qwen3-ASR（擇優＋共同聽到的行用 Whisper 的時間） | 98.9% | 97.8% | 98.0% |

  沒有一首變差；Whisper 在整段主歌上編字的 WlGLJIbbzZU 找到的行 90% → 100%。句首對人聲起點與只用 Whisper 相同（±0.5 秒內 76%）。
  試過但沒用：整首交給套件（每 180 秒一塊，字時間差好幾秒，放對的行 64%）、把歌詞當上下文提示（照著提示寫出沒唱的歌詞，放對的行 67%）、
  用 Qwen3-ForcedAligner 取代 wav2vec2 做最後對齊（句首 ±0.5 秒內 64–72%，現在 76%）。A4 每首多約 1 分鐘（第一次分析；之後讀快取）。
  拍子層級：beat_this 偶爾整段跟在八分音符上（sEqW0BXLX9A 後半 176 BPM，「強拍」每 4 個偵測拍一次＝半小節）。偵測拍局部速度超過 140 BPM、
  至少 16 拍的段落會被檢查，條件都成立才減半（保留強拍所在的那一半）：強拍間隔是偶數個偵測拍（≥75%），且伴奏 onset 包絡以「每拍取樣 8 點」
  後的自相關「隔 2 拍 ÷ 隔 1 拍」≥ 1.15（節奏每兩個偵測拍才重複一次，例如低音鼓／小鼓一來一往、中間沒有八分音符），
  或保留拍的 onset 強度是丟掉拍的 1.3 倍以上，或（沒有音訊時）追蹤器的一小節是 8 個偵測拍。減半段落裡相隔 2 拍的強拍算作半小節（4/4）。
  140 BPM 以下不檢查，真的快歌（WlGLJIbbzZU 129）不受影響；jHpqPOc9TCA 143 BPM 小鼓在第 2、4 拍、拍與拍之間有八分音符（比值 0.94），保留。
  決定與證據寫在 log：`tempo 176 → 88 (halved: eighth-note beats; …)`。拍號改以局部拍長計數，並在全曲沒有單一主速度時
  （例如前段 70、後段 90 BPM）也以原始偵測的局部速度跑一次動態規劃，取成本低者。
- 中文一字一 token、英文一詞一 token。標點、空白黏在相鄰 token 上，**輸出文字 100% 等於輸入**（測試會逐行比對）。
- 對齊模型字典是簡體：繁體字逐字轉簡體後對齊，輸出仍是原文；字典裡沒有的字用萬用字元對齊並標 uncertain。
- 信心值不用絕對機率（唱歌時普遍很低），而是「歌詞字在它的 CTC 尖峰附近，於所有字中的排名」：正確文字中位排名約 0–30，錯誤文字 100+。`confidence = 1/(1+rank/20)`。
- 另外修兩種 CTC 典型錯誤：疊字（輕輕、啦啦）擠在同一尖峰、句首/句尾單字被甩到很遠。

---

### 依賴一覽

| 套件 | 用途 |
|---|---|
| `whisperx==3.8.6`（含 faster-whisper、transformers） | ASR 找句子大致位置 + wav2vec2 對齊模型 |
| `demucs` | htdemucs 人聲分離 |
| `beat-this==1.1.0`（PyPI） | beat / downbeat 偵測 |
| `librosa`, `soundfile`, `scipy`, `numpy` | 音訊、CQT、內建和弦辨識 |
| `opencc-python-reimplemented` | 繁→簡（對齊模型字典是簡體） |
| `pypinyin` | ASR 結果與歌詞的同音字比對 |

**選用 backend**（裝得起來就會自動優先使用，規格書的優先順序）：

| 步驟 | 優先順序 | 備註 |
|---|---|---|
| 節拍 | madmom → **beat_this** → librosa | madmom 只有原始碼套件，Windows 需 MSVC Build Tools：`pip install cython && pip install git+https://github.com/CPJKU/madmom` |
| 和弦 | Chordino(vamp) → madmom → autochord → **builtin** | Chordino 需 `pip install vamp` + 安裝 NNLS Chroma Vamp plugin；autochord 也依賴 vamp |

粗體是在「沒有編譯器的 Windows」上實際會跑的組合。`builtin` 是本專案內建的純 numpy 和弦辨識（Chordino 同款作法：CQT → 白化 → 諧波音符模板 NMF 近似採譜 → 低音/高音 chroma → 含 slash 和弦狀態的 Viterbi）。

---

要完全重現的安裝（例如打包）請用 `requirements.lock.txt`：記錄實際驗證過的每個套件版本（Windows 11 + Python 3.11）。

## 模型下載（第一次執行自動下載）

| 模型 | 大小 | 位置 |
|---|---|---|
| demucs htdemucs | 81 MB | `~/.cache/torch/hub` |
| beat_this final0 | ~80 MB | `~/.cache/torch/hub/checkpoints`（從 JKU 伺服器下載，可能很慢，實測首次約 8 分鐘） |
| faster-whisper large-v3 | 2.9 GB | `~/.cache/huggingface/hub` |
| wav2vec2-large-xlsr-53-chinese-zh-cn（中文對齊） | 1.2 GB | `~/.cache/huggingface/hub` |
| WAV2VEC2_ASR_BASE_960H（英文對齊） | 360 MB | `~/.cache/torch/hub` |
| 其他語言的對齊模型（用到才下載，一個語言一個） | 0.4–1.2 GB | `~/.cache/huggingface/hub`；清單見下方「歌詞語言」 |
| Qwen3-ASR-1.7B＋Qwen3-ForcedAligner-0.6B（選用，中文歌詞的第二份逐字稿；只用 `tools/fetch_models.py --qwen` 下載，分析不會自己下載） | 6.5 GB | `~/.cache/huggingface/hub` |

### 歌詞語言

`karastrum/languages.py` 是唯一來源：哪些語言能做逐字對齊、各用哪個 wav2vec2 模型、模型權重的授權。

- **自動判斷**（`--lang auto`，工作區語言選單的預設）只看歌詞文字、不用模型：有漢字／假名／韓文就是中／日／韓（和以前一樣）；
  西里爾、希臘、阿拉伯等文字看字母；拉丁字母的語言用常見短字（the／el／le／der…）與特殊字母（ñ、ß、ã…）判斷，判斷不出來就當英文。判斷錯了在工作區選語言即可。
- **只用寬鬆授權的對齊模型**：WhisperX 對法／德／西／義預設用 torchaudio 的 VoxPopuli 模型（CC BY-NC 4.0，只限非商業），KaraStrum 改用 Apache-2.0 的 `jonatasgrosman/wav2vec2-large-xlsr-53-*`；
  找不到寬鬆授權模型的語言（越南語 CC BY-NC、丹麥語 FTSpeech 限制授權、希伯來語與克羅埃西亞語查不到授權、印地語授權資訊矛盾、泰語沒有模型）不提供，`analyze.py` 會在分離人聲之前就停下並說明原因。完整表格見 [licensing.md](licensing.md#語音模型)。
- **斷詞**：中日韓一個字（韓文一個音節）一個 token；其他文字一個單字一個 token（含越南語聲調字母、希臘文、西里爾文、希伯來文、阿拉伯文）。
  對齊序列只在真正的詞界放 CTC 的詞分隔符號（韓文同一個詞的音節之間不放）；字母不在模型字彙裡時改用它的分解（é → e、한 → ㅎㅏㄴ），不再整個字當萬用字元。
- 語音辨識（只用來找每句大概的位置）是 Whisper large-v3（MIT），涵蓋上面所有語言。
- 已知限制：阿拉伯文、希伯來文等由右往左的文字，播放器與歌譜頁的版面沒有特別處理。

**模型都下載好之後不再連 Hugging Face**：huggingface_hub 每次載入模型都會先向 Hub 確認最新版本（快取裡已經有也一樣），沒有網路時每個檔案要重試到逾時（實測約 25 秒）才改用快取，一次分析多花好幾分鐘。所以 `analyze.py` 與 `tools/prepare_lyrics.py` 有 `--offline auto|on|off`（預設 `auto`）：
這次要用的模型都已經在快取裡時，在載入任何模型之前就設 `HF_HUB_OFFLINE=1`（記錄一行 `models: every model this run needs is downloaded: offline mode, Hugging Face is not contacted`），直接讀快取、不連 Hugging Face；缺任何一個就照舊（記錄寫缺哪個，例如 `models: htdemucs_6s not downloaded yet: Hugging Face is asked as usual`），讓它照常下載。

- 「這次要用的」＝ htdemucs（`--demucs-model`）、beat_this、Whisper（`--asr-model`；`--no-asr` 不算）、歌詞語言的對齊模型、開刷法分析時的 htdemucs_6s；整理歌詞只用 htdemucs 與 Whisper。判斷用 `tools/fetch_models.py` 的 `needed()`／`missing()`（`present()` 看的是 `HF_HOME`／`TORCH_HOME` 指到的快取：開發版 `~/.cache`，安裝版 `%LOCALAPPDATA%\KaraStrum\models`），切換在 `karastrum/setup_api.py` 的 `hub_offline()`。
- 判斷放在 `analyze.py` 裡、不在伺服器：`--lang auto` 的語言要等清理歌詞後才確定（`clean_lyrics` 看歌詞行、不看標題與製作名單），伺服器猜錯語言的話會讓真正要用的對齊模型在離線模式下載不到。伺服器組的指令不帶 `--offline`，命令列直接跑也是同一個判斷。
- 中、英以外語言的對齊模型不在 `fetch_models.py` 的清單裡：以 `languages.py` 指定的 repo 在快取裡有 `config.json`、`preprocessor_config.json`、`vocab.json` 加一份權重（`pytorch_model.bin` 或 `model.safetensors`）為準；英文用 torch hub 的 `wav2vec2_fairseq_base_ls960_asr_ls960.pth`。不認得的模型名稱（例如別的 Whisper 大小）一律算沒下載。
- `--offline on` 一律離線（缺模型就立刻失敗，不下載）；`off` 不設；環境裡已經有 `HF_HUB_OFFLINE` 時 `auto` 不動它。只設 `HF_HUB_OFFLINE` 就夠：transformers 的離線判斷取自 huggingface_hub，`TRANSFORMERS_OFFLINE` 不必另設。torch hub 的模型（beat_this、英文對齊、demucs 的 Meta 備份）本來就是檔案在就不連網。
- 另一個好處：系統設了 proxy 但 proxy 連不上時（`ProxyError`、SSL 錯誤），huggingface_hub 不會退回快取而是直接報錯，以前連 htdemucs 都載不起來（demucs 改試 Meta 伺服器也失敗，分析在 A1 中止）；模型齊全時離線模式根本不連線，所以照常完成。

Windows 未開「開發人員模式」時，Hugging Face 第一次下載可能報 `WinError 1314`（無法建立 symlink）；程式會自動重試一次，檔案其實已經下載好。也可以開啟開發人員模式避免這個警告。

中文／日文對齊模型只會下載一份權重（`pytorch_model.bin`）。舊版會在背景另外抓一份從不使用的 `model.safetensors`（中文多 1.2 GB）；已經下載過的人可以刪掉 `~/.cache/huggingface/hub/models--jonatasgrosman--wav2vec2-large-xlsr-53-chinese-zh-cn/` 底下 `snapshots/*/model.safetensors` 與 `refs/refs/pr/5` 省空間。

---

## 執行時間

實測：3 分 42 秒的歌（模型已下載、不含首次下載時間）。機器：RTX 4070 12 GB / 32 執行緒 CPU / Windows 11。

| 步驟 | GPU (CUDA) | CPU only |
|---|---|---|
| A1 人聲分離 htdemucs | 6 s | 44 s |
| A2 節拍 beat_this | 2 s | 4 s |
| A4 對齊（Whisper large-v3 ASR + wav2vec2 + CTC） | 18 s | 102 s |
| A3 和弦 builtin | 7 s | 7 s |
| **合計** | **≈ 33 s** | **≈ 2.6 分** |

- A2＋A3 在第二個行程裡與 A4 同時跑（`--jobs auto`，預設；`--jobs 1` 依序在同一個行程）：兩者只讀 A1 的分軌，A3 幾乎只用 CPU，
  A4 主要等 GPU，所以總時間約少掉 A2＋A3。實測 3 分 17 秒的歌：A4 77 秒、A2＋A3 35 秒，A4 結束時和弦早已算好（等了 0 秒），輸出與依序執行逐位元組相同。
  需要 htdemucs_6s 分軌時（刷法分析開）先在主行程分離完才分出第二個行程，兩個大的 GPU 模型不會同時佔記憶體。
  第二個行程的記錄先收著，在 A4 之後依序印出。
- GPU 記憶體峰值約 6 GB（Whisper large-v3 float16）。顯卡較小可用 `--asr-model medium` 或 `small`；ASR 只用來找句子位置，模型小一點影響不大。
- CPU 上 Whisper 用 int8；最慢的是 A4。`--no-asr` 可省掉 ASR，但少了時間窗保護，也不會整理歌詞順序。
- 實測（RTX 4060 8 GB）：3.5–5 分鐘的歌 ASR 約 30–100 秒（第一首含模型載入），有 `asr.json` 快取時整理歌詞不到 1 秒；A4 整體約 40–70 秒。
- 上表 A3 是只讀 no_vocals 的時間（預設：刷法分析關）。打開刷法分析（`--strum-analysis on`）時 `--chord-source stems` 要讀四個分軌、多做一次 HPSS／CQT／NMF，實測約 1.9 倍（7 分 23 秒的歌 26 → 50 秒、
  另一首 17 → 31 秒，量測時機器同時在跑其他工作）；htdemucs_6s 分離若還沒有快取，也改算在 A3（原本算在 A5）。
- 首次執行另需下載約 4.5 GB 模型。
