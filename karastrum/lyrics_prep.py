"""Turn raw lyrics (e.g. a YouTube description) into the lines that are actually SUNG, in sung order.

1. clean_lyrics(): keep only real lyric lines of one language. Drops titles (《...》, the song title),
   credits (詞／曲／編曲／© / CCLI / "translated by" ...), links, prose paragraphs, bare section names
   ("Verse1", "Chorus", "副歌" -> become [Section] headers) and interleaved translation lines. Lines are told
   apart by script (karastrum.languages.line_script); two languages of the same script (e.g. Spanish lyrics
   + English translation) by stop words.
2. arrange_lines(): descriptions list every stanza once, but songs repeat them. Every lyric line is
   located in the Whisper transcript of the vocals (pinyin-aware semi-global alignment, ALL occurrences),
   then the best non-overlapping chain of occurrences through the recording is chosen (dynamic programme
   with a bonus for consecutive lines). Short lines the ASR cannot pin down are filled into the gaps
   between their anchored neighbours; lines never heard are dropped (never force-fitted somewhere).
   Each sung line carries the time span of its ASR evidence, which the forced alignment uses as window.
3. label_sections(): user headers are kept; the rest Verse 1/2..., Chorus (most repeated), Bridge.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import zlib
from pathlib import Path

import numpy as np

from . import languages
from .align import CJK_RE, SECTION_RE, UNIT_RE, norm_unit, unit_similarity

JUNK = re.compile(r"https?://|www\.|@\w|#\w|[：:]|^[\-–—=*_~・•·]+$|^[【\[(（].*[】\])）]$")
# credits / rights lines, in Chinese and English (with or without a colon)
CREDIT = re.compile(
    r"^(?:作?詞|作?曲|詞曲|編曲|製作人?|監製|演唱|主唱|翻譯|譯詞|填詞|譜曲|伴奏|配唱|和聲|錄音|混音|母帶|鍵盤|吉他|貝斯|鼓|"
    r"合唱|重唱|OP|SP|ISRC|版權|出版|發行)"
    r"(?:\s*[/／、&與和]\s*(?:作?詞|作?曲|編曲|製作人?|監製|演唱|翻譯|伴奏|和聲))*\s*[:：/／\s]"
    r"|(?:words|lyrics?|music|melody|composed|written|arranged|produced|performed|translat\w*|translation|vocals?)"
    r"\s*(?:&\s*\w+\s*)?(?:by|:)"
    r"|©|\(c\)|℗|copyright|all rights|ccli|\bbmi\b|ascap|used by permission|administered|publishing|records\b",
    re.I)
# a bare section name on its own line: "Verse1", "Chorus 2:", "(Pre-Chorus)", "副歌", "Bridge x2"
SECTION_WORD = (r"(?:pre[\s\-]?chorus|verse|chorus|bridge|intro|outro|interlude|instrumental|tag|ending|coda|refrain|"
                r"hook|vamp|主歌|副歌|導歌|預備副歌|前副歌|橋段|過門|前奏|間奏|尾奏|結尾|結束|重複|轉調)")
BARE_SECTION = re.compile(rf"^[\(（\[【]?\s*({SECTION_WORD}\s*[\d一二三四五六七八九]*)\s*[\)）\]】]?\s*(?:[xX×]\s*\d+)?\s*[:：]?$",
                          re.I)
TITLE_BRACKETS = re.compile(r"[《【「『〈].*?[》】」』〉]")
DATE_LIKE = re.compile(r"\d{4}\s*[/.\-年]\s*\d{1,2}|\d{1,2}\s*[/.\-月]\s*\d{1,2}")
MAX_LINE_UNITS = 40  # longer "lines" are prose (a paragraph of the description), not lyrics
LINK = re.compile(r"https?://|www\.")
EMOJI_LEAD = re.compile("^[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF]")  # "❤️奉獻…", "🎧 專輯"
PROSE_END = re.compile(r"[，、,]$")  # "歡迎追蹤，" - a sentence that goes on in the next line
PROSE_SENTENCE = re.compile(r"[，,].*[。！!？?]|[。！!？?].*[，,]")  # comma AND full stop: a sentence, not a lyric
PROSE_SENTENCE_UNITS = 10  # ... when it is this long (a short "哈利路亞，讚美主！" is a lyric) AND either is
PROSE_LONG_UNITS = 20      # ... this long or speaks like a description (PROSE_WORDS): lyric lines punctuated as
# sentences ("惟有祢是我心所愛，我渴慕來敬拜祢。", two sung lines in one) are common in descriptions; a line
# that is never sung is dropped by the arrangement anyway (it is not heard)
PROSE_WORDS = re.compile(r"歡迎|欢迎|訂閱|订阅|點讚|点赞|按讚|頻道|频道|轉發|转发|分享|留言|追蹤|追踪|收聽|收听|"
                         r"購買|购买|下載|下载|專輯|专辑|官網|官网|網站|网站|事工|代禱|代祷|小鈴鐺|贊助|赞助|支持我們|"
                         r"支持我们|請|请|您")
MAX_HEADER_LEN = 12  # a [bracketed] line longer than this (and not a section word) is a title, not a header


def _line_lang(line: str) -> str | None:
    """Script class of one line: "zh" / "ja" / "ko" / "latin" / "cyrillic" / ... (None: no letters)."""
    return languages.line_script(line)


def _keep_line(line: str, lang: str, script: str) -> bool:
    if _line_lang(line) != script:
        return False
    if script == "latin" and len(re.findall(r"[^\W\d_]+", line)) >= 3:
        other = languages.latin_language(line, min_hits=2)  # a translation line in another Latin language
        return other in (None, lang)
    return True


_DECOR = re.compile(r"[\s\(\)（）\[\]【】《》「」『』〈〉\-~～|｜/／,，.。!！?？:：]+")


def _core(text: str) -> str:
    """Text without spaces, brackets and punctuation, for comparing a line with the title."""
    return _DECOR.sub("", text)


def _title_cores(title: str | None) -> list[str]:
    """The title as a whole and without its 《bracketed song name》 (channels decorate: 溫暖好聽~《歌名》祝…)."""
    if not title:
        return []
    cores = [_core(title), _core(TITLE_BRACKETS.sub("", title))]
    return [c for c in dict.fromkeys(cores) if c]


def _is_title(line: str, title: str | None) -> bool:
    """Lines that name the song: wrapped in 《》【】「」, equal to the video title, or most of it."""
    cjk = CJK_RE.findall(line)
    inside = CJK_RE.findall("".join(TITLE_BRACKETS.findall(line)))
    if cjk and len(inside) >= 0.6 * len(cjk):
        return True
    core = _core(line)
    for t in _title_cores(title):
        if core == t or (len(core) >= 6 and len(core) >= 0.8 * len(t) and core in t):
            return True
    return False


def is_section_header(line: str, title: str | None = None) -> str | None:
    """The section name when a [bracketed] / 【bracketed】 line is a section header, else None. A bracketed
    line is a header when it names a section (Verse, 副歌 ...) or is short and not the song's title; a
    【歌名 Song Title】 line above the lyrics is a title line (align.parse_lyrics would make it a section)."""
    m = SECTION_RE.match(line)
    if not m:
        return None
    name = m.group(1).strip()
    if re.search(SECTION_WORD, name, re.I):
        return name
    if _is_title(name, title) or len(name) > MAX_HEADER_LEN:
        return None
    return name


def _section_name(m: re.Match) -> str:
    name = re.sub(r"^[\(（\[【]|[\)）\]】]|[:：]$", "", m.group(1)).strip()
    name = re.sub(r"\s*[xX×]\s*\d+$", "", name).strip()
    name = re.sub(r"(?<=[A-Za-z])(\d)", r" \1", name)  # Verse1 -> Verse 1
    return name


def clean_lyrics(text: str, lang: str = "auto", title: str | None = None):
    """-> (lang, [{"line", "section", "stanza"}]) in the given order, junk removed.

    Lines without a [Section] header get section=None; `stanza` numbers blank-line separated blocks
    (section headers also start a new stanza). lang "auto": Chinese when there are >= 3 Chinese lines, else
    the most common script, and the language of those lines (karastrum.languages.detect).
    Dropped: links and the lines right next to them (shop / social prose), credits, dates, emoji-led lines,
    prose (a long sentence with comma and full stop, a line ending in a comma, > MAX_LINE_UNITS units),
    bare section names (-> sections), title lines (《歌名》, the video title) and other-language lines.
    A line equal to the title is kept when it stands among lyric lines (a lyric that IS the song name)."""
    raw_lines = [l.strip() for l in text.replace("\r", "").split("\n")]
    n = len(raw_lines)
    link = [bool(LINK.search(l)) for l in raw_lines]

    def junk(i, l):
        if (SECTION_RE.match(l) or BARE_SECTION.match(l) or JUNK.search(l) or CREDIT.search(l)
                or DATE_LIKE.search(l) or EMOJI_LEAD.match(l) or PROSE_END.search(l)):
            return True
        n_units = len(UNIT_RE.findall(l))
        if n_units > MAX_LINE_UNITS or (n_units >= PROSE_SENTENCE_UNITS and PROSE_SENTENCE.search(l)
                                        and (n_units >= PROSE_LONG_UNITS or PROSE_WORDS.search(l))):
            return True
        return (i > 0 and link[i - 1]) or (i + 1 < n and link[i + 1])  # the caption of a link

    if lang == "auto":
        counts, by_script = {}, {}
        for i, l in enumerate(raw_lines):
            if l and not junk(i, l) and not _is_title(l, title):
                lg = _line_lang(l)
                if lg:
                    counts[lg] = counts.get(lg, 0) + 1
                    by_script.setdefault(lg, []).append(l)
        script = "zh" if counts.get("zh", 0) >= 3 else max(counts, key=counts.get) if counts else "zh"
        lang = script if script in ("zh", "ja", "ko") else languages.detect("\n".join(by_script.get(script, [])))
    script = languages.script_of(lang)
    cands, section, stanza, seen_in_stanza = [], None, 0, False
    for i, l in enumerate(raw_lines):
        if not l:
            if seen_in_stanza:
                stanza += 1
                seen_in_stanza = False
            continue
        if SECTION_RE.match(l):
            name = is_section_header(l, title)
            if name is None:
                continue  # a 【song title】 line, not a header
        else:
            m = BARE_SECTION.match(l)
            name = _section_name(m) if m else None
            if m is None:
                if junk(i, l) or not _keep_line(l, lang, script):
                    continue
                cands.append({"line": re.sub(r"\s+", " ", l), "section": section, "stanza": stanza,
                              "title": _is_title(l, title)})
                seen_in_stanza = True
                continue
        if seen_in_stanza:
            stanza += 1
            seen_in_stanza = False
        section = name or None
    # title lines: dropped above the lyrics, and when alone in their stanza; kept among lyric lines
    lyric_in_stanza = {}
    for c in cands:
        if not c["title"]:
            lyric_in_stanza[c["stanza"]] = lyric_in_stanza.get(c["stanza"], 0) + 1
    out, seen_lyric = [], False
    for c in cands:
        if c["title"] and (not seen_lyric or not lyric_in_stanza.get(c["stanza"])):
            continue
        seen_lyric = True
        out.append({"line": c["line"], "section": c["section"], "stanza": c["stanza"]})
    renum = {k: i for i, k in enumerate(dict.fromkeys(o["stanza"] for o in out))}
    for o in out:
        o["stanza"] = renum[o["stanza"]]
    _regroup_single_line_stanzas(out)
    return lang, out


def distinct_blocks_text(text: str) -> str:
    """An arranged lyrics.txt lists a stanza every time it is sung; this gives the text with every distinct
    [Section] block once (first occurrence, in order) - the form arrange_lyrics() starts from."""
    blocks, cur = [], None
    for raw in text.splitlines():
        l = raw.strip()
        if not l:
            continue
        if SECTION_RE.match(l):
            cur = [l]
            blocks.append(cur)
            continue
        if cur is None:
            cur = []
            blocks.append(cur)
        cur.append(l)
    seen, out = set(), []
    for b in blocks:
        key = tuple(b)
        if key in seen:
            continue
        seen.add(key)
        out.append("\n".join(b))
    return "\n\n".join(out) + "\n"


def needs_arrangement(text: str, title: str | None = None) -> bool:
    """analyze.py --arrange auto: True unless the text already is an arranged lyrics.txt, i.e. it has
    [Section] headers and every other line is a lyric line clean_lyrics() keeps (nothing to drop)."""
    raw = [l.strip() for l in text.splitlines() if l.strip()]
    if not any(is_section_header(l, title) for l in raw):
        return True
    _, lines = clean_lyrics(text, "auto", title)
    kept = {l["line"] for l in lines}
    return any(re.sub(r"\s+", " ", l) not in kept for l in raw if not is_section_header(l, title))


def _regroup_single_line_stanzas(lines, block=4):
    """Descriptions with a blank line after EVERY line carry no stanza structure: group 4 lines per stanza
    (section headers, where given, still bound the groups) so the section naming has something to work with."""
    if len(lines) < 4:
        return
    sizes = {}
    for l in lines:
        sizes[l["stanza"]] = sizes.get(l["stanza"], 0) + 1
    if sum(1 for n in sizes.values() if n == 1) < 0.6 * len(sizes):
        return
    k, run, prev = 0, 0, None
    for l in lines:
        key = l["section"]
        if run and (key != prev or run >= block):  # run == 0 only before the first line
            k += 1
            run = 0
        l["stanza"], prev = k, key
        run += 1


def extract_language(text: str, lang: str = "auto", title: str | None = None):
    """-> (lang, [{"name": str|None, "lines": [str]}]) stanzas of the chosen language (cleaned)."""
    lang, lines = clean_lyrics(text, lang, title)
    stanzas = []
    for ln in lines:
        if not stanzas or stanzas[-1]["_id"] != ln["stanza"]:
            stanzas.append({"name": ln["section"], "lines": [], "_id": ln["stanza"]})
        stanzas[-1]["lines"].append(ln["line"])
    for s in stanzas:
        del s["_id"]
    return lang, stanzas


def _units(text: str, lang: str):
    return [norm_unit(m.group(0), lang) for m in UNIT_RE.finditer(text)]


WORD_GAP_MAX = 2.0  # seconds of silence between two words of one ASR segment that cannot be real

# Whisper hallucinations on music / choir / silence (Chinese and English subtitle-credit phrases)
HALLUCINATION = re.compile(
    r"优优独播剧场|優優獨播劇場|YoYo\s*Television|字幕|请不吝点赞|請不吝點贊|订阅|訂閱|谢谢观看|謝謝觀看|明镜|明鏡|点点栏目|點點欄目|"
    r"thank you for watching|thanks for watching|subtitles? by|subtitled by|amara\.org|transcri(?:bed|ption) by|"
    r"www\.|https?://|copyright|all rights reserved|请勿模仿|請勿模仿|"
    # credits Whisper writes over silence / instrumental parts ("詞曲 李宗盛", "作曲 …")
    r"^\s*(?:詞曲|词曲|作詞|作词|作曲|編曲|编曲|監製|监制)\s*[:：]?", re.I)
# Whisper's own silence rule: no-speech probability high AND the text improbable (both, as in Whisper: the
# no-speech score is per 30 s window and on separated singing it is 0.8-0.98 nearly everywhere, so alone it
# would throw away whole songs); a segment whose OWN text compresses this well is a repetition loop. Not
# Whisper's compression_ratio: it is per 30 s window, and a window of a tag sung four times ("你爱不失败 永不放弃
# 永远不会离开" x4) scores > 2.4 - on 29 songs that rule dropped 108 sung units and 28 others.
NO_SPEECH_MAX = 0.6
AVG_LOGPROB_MIN = -1.0
COMPRESSION_MAX = 2.4


def _compression(text: str) -> float:
    b = text.encode("utf-8")
    return len(b) / max(1, len(zlib.compress(b)))
SMEAR_SECONDS = 8.0        # a segment longer than this with fewer than SMEAR_UNITS_PER_S units/s is a smear
SMEAR_UNITS_PER_S = 0.4
HOTWORDS_MAX_CHARS = 200


def _fix_word_times(words):
    """faster-whisper pins the first word of a segment that begins with a long interlude to the segment start
    (34 s before the singing). A word is sung right before the next one: move such words. Returns copies."""
    out = []
    for k, w in enumerate(words):
        a, b = float(w["start"]), max(float(w["end"]), float(w["start"]) + 0.05)
        if k + 1 < len(words) and float(words[k + 1]["start"]) - b > WORD_GAP_MAX:
            b = float(words[k + 1]["start"])
            a = b - min(b - a, 0.6)
        out.append(dict(w, start=a, end=b))
    return out


def clean_segments(segments, lang):
    """ASR segments fit for matching lyrics: hallucinations (blocklist, Whisper's own no-speech / log-prob /
    compression scores) are dropped; segments with word times are clipped to their words' span; a long
    segment with almost no text (a few words smeared over an interlude) is dropped. The raw segments stay
    the record of vocal activity (bound_fills) - a hallucinated segment still means somebody sang there."""
    out = []
    for sg in segments:
        text = sg.get("text", "")
        if HALLUCINATION.search(text):
            continue
        if ((sg.get("no_speech_prob", 0.0) > NO_SPEECH_MAX and sg.get("avg_logprob", 0.0) < AVG_LOGPROB_MIN)
                or _compression(text) > COMPRESSION_MAX):
            continue
        n = len(_units(text, lang))
        if not n:
            continue
        sg = dict(sg)
        words = _fix_word_times([w for w in (sg.get("words") or []) if _units(w["word"], lang)])
        if words:
            sg["words"] = words
            sg["start"], sg["end"] = words[0]["start"], max(words[-1]["end"], words[0]["start"] + 0.05)
        dur = float(sg["end"]) - float(sg["start"])
        if dur > SMEAR_SECONDS and n / dur < SMEAR_UNITS_PER_S:
            continue
        out.append(sg)
    return out


USE_HOTWORDS = False  # measured on five worship songs (large-v3): with the lyric lines as hotwords Whisper
# echoes the prompt instead of transcribing - 40-60 s segments that list whole stanzas twice (60 characters
# "sung" in 15 s over the chorus, compression ratio up to 2.1). One garbled bridge was recognised, everything
# else lost its position. Off until a targeted pass (hotwords only inside unmatched stretches) exists.


def asr_hotwords(lines, cap=HOTWORDS_MAX_CHARS) -> str | None:
    """The distinct lyric lines, joined, up to cap characters: faster-whisper's `hotwords` (added to every
    window's prompt) so that Whisper spells garbled passages with the song's own words. Ordered as in the
    text; a line that does not fit any more is left out whole. None while USE_HOTWORDS is off."""
    if not USE_HOTWORDS:
        return None
    out, n = [], 0
    for l in dict.fromkeys(re.sub(r"\s+", " ", l).strip() for l in lines):
        if not l:
            continue
        if n + len(l) + 1 > cap:
            break
        out.append(l)
        n += len(l) + 1
    return " ".join(out) or None


def asr_unit_stream(segments, lang):
    """ASR segments -> ([normalised unit], [time of each unit]). Word timestamps when the backend gave them,
    else spread linearly inside the segment."""
    units, times = [], []
    for sg in segments:
        words = _fix_word_times([w for w in (sg.get("words") or []) if _units(w["word"], lang)])
        if words:
            for w in words:
                wu = _units(w["word"], lang)
                a, b = w["start"], w["end"]
                for i, u in enumerate(wu):
                    units.append(u)
                    times.append(a + (b - a) * i / len(wu))
            continue
        su = _units(sg["text"], lang)
        a, b = float(sg["start"]), float(sg["end"])
        for i, u in enumerate(su):
            units.append(u)
            times.append(a + (b - a) * i / max(1, len(su)))
    return units, times


# ------------------------------------------------------------------ locating lines in the transcript
def _semi_global(s_units, a_units, sim_cache, gap=-0.6, lo=0, hi=None):
    """Align the WHOLE line against any stretch of the ASR stream a_units[lo:hi] (sim_cache rows are over the
    whole stream).

    Returns (end_score[m+1], start[m+1], matched[m+1]): for an alignment ending just before (slice-relative)
    ASR index j, its score, the ASR index it starts at and how many line units matched positively."""
    hi = len(a_units) if hi is None else hi
    n, m = len(s_units), hi - lo
    sim = np.empty((n, m))
    for i, x in enumerate(s_units):
        row = sim_cache.get(x)
        if row is None:
            row = sim_cache[x] = np.array([unit_similarity(x, y) for y in a_units])
        sim[i] = row[lo:hi]
    H = np.zeros(m + 1)          # row i-1
    S = np.arange(m + 1)         # start index of the alignment ending at column j
    M = np.zeros(m + 1, int)     # matched units
    for i in range(1, n + 1):
        Hn = np.empty(m + 1)
        Sn = np.empty(m + 1, int)
        Mn = np.empty(m + 1, int)
        Hn[0] = i * gap
        Sn[0] = 0
        Mn[0] = 0
        diag = H[:-1] + sim[i - 1]
        up = H[1:] + gap
        hit = sim[i - 1] > 0
        for j in range(1, m + 1):
            d, u, l = diag[j - 1], up[j - 1], Hn[j - 1] + gap
            if d >= u and d >= l:
                Hn[j], Sn[j], Mn[j] = d, S[j - 1], M[j - 1] + (1 if hit[j - 1] else 0)
            elif u >= l:
                Hn[j], Sn[j], Mn[j] = u, S[j], M[j]
            else:
                Hn[j], Sn[j], Mn[j] = l, Sn[j - 1], Mn[j - 1]
        H, S, M = Hn, Sn, Mn
    return H, S, M


def _occurrences(line_units, a_units, sim_cache, min_norm, min_match, lo=0, hi=None):
    """All places a line is heard inside a_units[lo:hi]: [(a_start, a_end_exclusive, norm_score, matched)]
    (stream indices), non-overlapping."""
    n = len(line_units)
    hi = len(a_units) if hi is None else hi
    if n == 0 or hi <= lo:
        return []
    H, S, M = _semi_global(line_units, a_units, sim_cache, lo=lo, hi=hi)
    norm = H / (2.0 * n)
    cands = [(norm[j], j) for j in range(1, hi - lo + 1) if norm[j] >= min_norm and M[j] >= min_match]
    cands.sort(reverse=True)
    kept = []
    for sc, j in cands:
        s = int(S[j])
        if any(min(e, j) - max(b, s) > 0.4 * min(e - b, j - s) for b, e, _, _ in kept):
            continue  # overlaps an occurrence we already keep (its local optimum)
        kept.append((s, j, float(sc), int(M[j])))
    kept.sort()
    return [(s + lo, e + lo, sc, mt) for s, e, sc, mt in kept]


def _best_chain(cands, lines):
    """cands: [(a_start, a_end, value, line_idx, matched)] sorted by a_start -> the best non-overlapping chain
    through the recording (dynamic programme; consecutive text lines get a bonus, jumping back inside a
    stanza a malus)."""
    K = len(cands)
    best = [0.0] * K
    prev = [-1] * K
    for k, (s, e, val, i, _) in enumerate(cands):
        b, p = 0.0, -1
        for q in range(k):
            s2, e2, _, i2, _ = cands[q]
            if e2 > s + 1:  # allow one unit of overlap (ASR segment boundaries are fuzzy)
                continue
            if i == i2 + 1:
                bonus = 2.0
            elif i > i2:
                bonus = 0.0
            elif lines[i]["stanza"] != lines[i2]["stanza"]:
                bonus = 0.5  # jumping back to another stanza (a repeat): normal, but not free
            else:
                bonus = -0.5
            if best[q] + bonus > b:
                b, p = best[q] + bonus, q
        best[k] = val + b
        prev[k] = p
    k = int(np.argmax(best))
    chain = []
    while k >= 0:
        chain.append(cands[k])
        k = prev[k]
    chain.reverse()
    return chain


SECONDS_PER_UNIT = 0.25  # a sung syllable / word takes at least this long: room for unheard lines by time
MAX_SECONDS_PER_UNIT = 1.0  # ... and at most about this long: an occurrence spanning more (+ 3 s) is two
#                             passages glued by a sparse transcript, not one line
SECOND_PASS_GAP_S = 8.0  # an unclaimed stretch of singing at least this long gets the second, lenient search
SECOND_PASS_NORM = 0.3   # ... with this normalised score (first pass: 0.45) and 40 % of the units matched


def arrange_lines(lines, asr_units, lang, log=print, min_norm=0.45, asr_times=None, vocal_spans=None):
    """lines: [{"line", "section", "stanza"}] (text order); asr_units: normalised ASR unit stream;
    asr_times: the time of each unit (optional: then a gap between two anchored lines also counts as room
    for the unheard lines between them when it is long enough in seconds, not only in ASR units);
    vocal_spans: [(start, end)] of all ASR segments before filtering (optional: the seconds of singing in a
    gap - also before the first / after the last anchored line - are the room, so a verse Whisper
    hallucinated over still gets its lines, confined to that singing by bound_fills).

    Returns (sung, dropped): sung = [{"line", "section", "stanza", "src": text index,
    "asr": (a_start, a_end) | None}] in the order they are heard (repeats included), dropped = text
    indices never heard."""
    n_lines = len(lines)
    units = [_units(l["line"], lang) for l in lines]
    sizes = [len(u) for u in units]
    sim_cache, occ_cache = {}, {}
    cands = []  # (a_start, a_end, value, line_idx, matched)
    def plausible(s, e, n):
        """An occurrence's time span is one line's worth, not two passages glued by a sparse transcript."""
        if asr_times is None:
            return True
        return asr_times[min(e, len(asr_times)) - 1] - asr_times[s] <= MAX_SECONDS_PER_UNIT * n + 3.0

    for i, lu in enumerate(units):
        n = len(lu)
        if n < 4:
            continue  # too short to pin down on its own; placed between its neighbours later
        key = tuple(lu)
        if key not in occ_cache:
            min_match = max(3, int(np.ceil(0.5 * n)))
            thr = min_norm if n >= 6 else 0.6
            occ_cache[key] = [o for o in _occurrences(lu, asr_units, sim_cache, thr, min_match) if plausible(o[0], o[1], n)]
        for s, e, sc, mt in occ_cache[key]:
            cands.append((s, e, sc * n, i, mt))
    if not cands:
        return [], list(range(n_lines))
    cands.sort()
    chain = _best_chain(cands, lines)
    seq = [{"src": i, "asr": (s, e)} for s, e, _, i, _ in chain]

    def span_s(u0, u1):
        """Seconds of singing inside stream units [u0, u1) (first to last unit), when times are known."""
        if asr_times is None or u1 - u0 < 2:
            return 0.0
        return asr_times[min(u1, len(asr_times)) - 1] - asr_times[u0]

    # ---- second pass: text lines never placed are looked for once more, with a lower bar, but only inside
    # long stretches of singing that no anchored line claims (a bridge Whisper garbled); a line is placed
    # there only when its match lies wholly inside that stretch - never force-fitted
    placed = {e["src"] for e in seq}
    missing = [i for i in range(n_lines) if i not in placed and sizes[i] >= 4]
    if missing:
        edges = [0] + [u for e in seq for u in e["asr"]] + [len(asr_units)]
        gaps = [(edges[k], edges[k + 1]) for k in range(0, len(edges), 2)]
        extra = []
        for u0, u1 in gaps:
            long_gap = span_s(u0, u1) > SECOND_PASS_GAP_S if asr_times is not None else u1 - u0 > 20
            if not long_gap:
                continue
            c2 = []
            for i in missing:
                n = sizes[i]
                for s, e, sc, mt in _occurrences(units[i], asr_units, sim_cache, SECOND_PASS_NORM,
                                                 max(3, math.ceil(0.4 * n)), lo=u0, hi=u1):
                    if plausible(s, e, n):
                        c2.append((s, e, sc * n, i, mt))
            if c2:
                c2.sort()
                extra += _best_chain(c2, lines)
        if extra:
            seq += [{"src": i, "asr": (s, e)} for s, e, _, i, _ in extra]
            seq.sort(key=lambda e: e["asr"][0])
            log(f"  second pass: {len(extra)} line(s) found in long stretches the first pass left unmatched")

    # ---- fill short / unheard lines into the gaps between anchored neighbours
    def need(idx):
        return sum(sizes[i] for i in idx)

    def seconds(u0, u1):
        """Room in seconds between ASR unit u0 (exclusive end) and unit u1: the seconds of singing there
        (vocal_spans) when known, else the plain time between the two units; 0 without times."""
        if asr_times is None:
            return 0.0
        ta = asr_times[min(u0, len(asr_times)) - 1] if u0 > 0 else 0.0
        tb = asr_times[u1] if u1 < len(asr_times) else float("inf")
        if vocal_spans is not None:
            return sum(max(0.0, min(b, tb) - max(a, ta)) for a, b in vocal_spans)
        if u0 <= 0 or u1 >= len(asr_times):
            return 0.0
        return max(0.0, tb - ta)

    def fits(idx, gap_units, gap_s):
        """The lines of idx that fit into a gap of gap_units ASR units / gap_s seconds: all of them, else the
        short ones alone (they never anchor themselves, so an unheard long neighbour must not sink them)."""
        if not idx or len(idx) > 4:
            return []
        for cand in (idx, [i for i in idx if sizes[i] < 4]):
            if cand and (gap_units >= 0.4 * need(cand) or gap_s >= SECONDS_PER_UNIT * need(cand)):
                return cand
        return []

    filled = []
    first = seq[0]
    lead = [i for i in range(first["src"]) if lines[i]["stanza"] == lines[first["src"]]["stanza"]]
    # before the first anchor only singing counts (vocal_spans), never the length of the intro
    filled += [{"src": i, "asr": None} for i in fits(lead, first["asr"][0],
                                                    seconds(0, first["asr"][0]) if vocal_spans else 0.0)]
    for a, b in zip(seq, seq[1:] + [None]):
        filled.append(a)
        ia = a["src"]
        if b is None:
            tail = [i for i in range(ia + 1, n_lines) if lines[i]["stanza"] == lines[ia]["stanza"]]
            filled += [{"src": i, "asr": None} for i in fits(tail, len(asr_units) - a["asr"][1],
                                                            seconds(a["asr"][1], len(asr_units)) if vocal_spans else 0.0)]
            break
        ib = b["src"]
        gap_units = max(0, b["asr"][0] - a["asr"][1])
        gap_s = seconds(a["asr"][1], b["asr"][0])
        if ib > ia + 1:
            between = list(range(ia + 1, ib))
            filled += [{"src": i, "asr": None} for i in fits(between, gap_units, gap_s)]
        elif ib <= ia:  # a jump back: finish a's stanza, then start b's stanza from its top
            tail = [i for i in range(ia + 1, n_lines) if lines[i]["stanza"] == lines[ia]["stanza"]]
            head = [i for i in range(ib) if lines[i]["stanza"] == lines[ib]["stanza"]]
            got = fits(tail[:3], gap_units, gap_s) if len(tail) <= 3 else []
            filled += [{"src": i, "asr": None} for i in got]
            if got:
                gap_units -= need(got)
                gap_s -= SECONDS_PER_UNIT * need(got)
            if len(head) <= 3:
                filled += [{"src": i, "asr": None} for i in fits(head, gap_units, gap_s)]
    used = {f["src"] for f in filled}
    dropped = [i for i in range(n_lines) if i not in used]
    sung = [dict(lines[f["src"]], src=f["src"], asr=f["asr"]) for f in filled]
    return sung, dropped


def name_sections(stanzas, seq):
    """stanzas: list (index = stanza id) of {"name"}; seq: [(stanza_idx, ...)] occurrences in order.

    User names are kept. Of the unnamed stanzas the most repeated one is the Chorus (ties: the one sung twice
    in a row, else the later one - V1 V2 C V1 V2 C C), the ones before it Verse 1, 2 ...; a new stanza after
    the chorus is another Verse when the chorus follows it again within the first two thirds of the song
    (V1 C V2 C B C), else the Bridge."""
    counts = {}
    for k, *_ in seq:
        counts[k] = counts.get(k, 0) + 1
    names = {k: s["name"] for k, s in enumerate(stanzas) if s.get("name")}
    order = list(dict.fromkeys(k for k, *_ in seq))
    unnamed = [k for k in order if k not in names]
    ids = [k for k, *_ in seq]
    twice = {k for a, k in zip(ids, ids[1:]) if a == k}
    chorus = max(unnamed, key=lambda k: (counts[k], k in twice, order.index(k))) if unnamed else None
    if chorus is not None and counts[chorus] < 2:
        chorus = None
    first_chorus = ids.index(chorus) if chorus in ids else len(ids)
    v = b = 0
    for i, k in enumerate(ids):
        if k in names:
            continue
        if k == chorus:
            names[k] = "Chorus"
        elif i < first_chorus or (chorus in ids[i + 1:] and i < 2 * len(ids) / 3):
            v += 1
            names[k] = f"Verse {v}"
        else:
            b += 1
            names[k] = "Bridge" if b == 1 else f"Bridge {b}"
    for k, s in enumerate(stanzas):
        names.setdefault(k, f"Part {k + 1}")
    return names


def label_sections(lines, sung):
    """Give every sung line a section name (user headers kept; the rest Verse/Chorus/Bridge) and an
    occurrence number `occ` (a stanza sung again starts a new occurrence)."""
    n_st = (max(l["stanza"] for l in lines) + 1) if lines else 0
    stanzas = [{"name": None} for _ in range(n_st)]
    for l in lines:
        if l["section"]:
            stanzas[l["stanza"]]["name"] = l["section"]
    seq = []
    for s in sung:
        if not seq or seq[-1][0] != s["stanza"] or s["src"] < seq[-1][1]:  # the same line again: no new block
            seq.append([s["stanza"], s["src"]])
        else:
            seq[-1][1] = s["src"]
        s["occ"] = len(seq) - 1
    names = name_sections(stanzas, [tuple(x) for x in seq])
    for s in sung:
        s["section"] = names[s["stanza"]]
    return sung


def arrangement_report(lines, sung, dropped) -> list[str]:
    msgs = []
    order, last = [], None
    for s in sung:
        if s.get("occ") != last:
            if not order or order[-1] != s["section"]:  # two stanzas under one user header: one name
                order.append(s["section"])
            last = s.get("occ")
    msgs.append("sung order: " + " → ".join(order))
    if dropped:
        msgs.append("not heard in the recording (dropped): " + " | ".join(lines[i]["line"] for i in dropped))
    return msgs


def build_lyrics_txt(sung) -> str:
    out, last = [], None
    for s in sung:
        if s.get("occ") != last:
            if out:
                out.append("")
            out.append(f"[{s['section']}]")
            last = s.get("occ")
        out.append(s["line"])
    return "\n".join(out).strip() + "\n"


def arrange_lyrics(raw_text: str, asr_segments, lang: str = "auto", title: str | None = None, log=print):
    """Raw text + Whisper segments -> (lang, sung lines with sections and time spans, dropped text lines).

    sung[i]["time"] = (start, end) seconds of the ASR evidence, or None for a line placed between its
    neighbours; sung[i]["window"] = the aligner's window: the evidence span, or for a placed line the span of
    vocal activity between its neighbours (bound_fills), or None (the neighbours' bounds)."""
    lang, lines = clean_lyrics(raw_text, lang, title)
    if not lines:
        raise ValueError("沒有找到歌詞行（請確認貼上的文字含有歌詞）")
    clean = clean_segments(asr_segments, lang)
    if len(clean) < len(asr_segments):
        log(f"  ASR: {len(asr_segments) - len(clean)} of {len(asr_segments)} segments dropped as hallucination / smear")
    units, times = asr_unit_stream(clean, lang)
    spans = [(float(sg["start"]), float(sg["end"])) for sg in asr_segments]
    sung, dropped = arrange_lines(lines, units, lang, log=log, asr_times=times, vocal_spans=spans)
    located = bool(sung)
    if not sung:
        log("  could not locate any line in the recording; keeping the given order")
        sung = [dict(l, src=i, asr=None) for i, l in enumerate(lines)]
        dropped = []
    for s in sung:
        a = s.get("asr")
        s["time"] = (times[a[0]], times[min(a[1], len(times)) - 1]) if a and times else None
        s["window"] = s["time"]
    if located:
        bound_fills(sung, asr_segments)
    label_sections(lines, sung)
    for m in arrangement_report(lines, sung, dropped):
        log("  " + m)
    return lang, sung, dropped


def bound_fills(sung, segments):
    """Lines placed between their anchored neighbours (time None) get the span of vocal activity - the raw ASR
    segments, hallucinated ones included - inside that gap as their "window", so the aligner cannot spread
    them over an intro or interlude where nobody sings (a verse whose transcript Whisper hallucinated must
    still land on the singing). A gap without any ASR segment keeps None (the neighbours' bounds)."""
    spans = [(float(sg["start"]), float(sg["end"])) for sg in segments]
    i, n = 0, len(sung)
    while i < n:
        if sung[i]["time"] is not None:
            i += 1
            continue
        j = i
        while j < n and sung[j]["time"] is None:
            j += 1
        ta = sung[i - 1]["time"][1] if i > 0 else 0.0
        tb = sung[j]["time"][0] if j < n else float("inf")
        inside = [(max(a, ta), min(b, tb)) for a, b in spans if a < tb and b > ta]
        if inside:
            lo, hi = min(a for a, _ in inside), max(b for _, b in inside)
            if hi - lo >= 0.5:
                for k in range(i, j):
                    sung[k]["window"] = (lo, hi)
        i = j


def prepare_lyrics(audio_path, raw_text: str, work_dir, device: str = "auto", lang: str = "auto",
                   asr_model: str = "large-v3", title: str | None = None, log=print) -> str:
    """Raw (possibly multilingual, unordered) lyrics -> lyrics.txt text in sung order.

    work_dir should be the analysis work dir (<out-dir>/<stem>_work) so the separated stems and
    the ASR transcript are cached and reused by analyze.py.
    """
    from .audio import pick_device
    from .separate import separate

    lang0, lines = clean_lyrics(raw_text, lang, title)
    if not lines:
        raise ValueError("沒有找到歌詞行（請確認貼上的文字含有歌詞）")
    log(f"  {len(lines)} lyric lines ({lang0}) after cleaning")
    device = pick_device(device)
    work_dir = Path(work_dir)
    vocals, _ = separate(Path(audio_path), work_dir, device=device, log=log)
    segs = cached_asr(vocals, work_dir, lang0, device, asr_model, hotwords=asr_hotwords([l["line"] for l in lines]),
                      log=log)
    _, sung, _ = arrange_lyrics(raw_text, segs, lang0, title, log=log)
    return build_lyrics_txt(sung)


ASR_CACHE_VERSION = 4  # 2: faster-whisper segments with word times; 3: + no_speech_prob / avg_logprob /
#                           compression_ratio per segment, hotwords (hash in the cache); 4: no Silero VAD
#                           (align.ASR_REGIONS) - the transcripts of 3 missed much of the singing


def cached_asr(vocals_path, work_dir, lang, device, asr_model="large-v3", hotwords=None, log=print):
    """Whisper segments for the vocals, cached in work_dir/asr.json (shared by prepare_lyrics and analyze.py).
    The cache is keyed by model, language and the hotwords (the lyric lines): other lyrics -> a new run."""
    from .align import run_asr
    from .audio import load_audio

    cache = Path(work_dir) / "asr.json"
    vp = Path(vocals_path)
    hw = hashlib.sha1((hotwords or "").encode("utf-8")).hexdigest()[:10]
    if cache.exists() and cache.stat().st_mtime > vp.stat().st_mtime:
        d = json.loads(cache.read_text(encoding="utf-8"))
        if (d.get("model") == asr_model and d.get("lang") == lang and d.get("version") == ASR_CACHE_VERSION
                and d.get("hotwords") == hw):
            log("  [cache] asr.json")
            return d["segments"]
    audio, _ = load_audio(vp, sr=16000)
    segs = run_asr(audio, lang, device, asr_model, hotwords=hotwords, log=log)
    cache.write_text(json.dumps({"version": ASR_CACHE_VERSION, "model": asr_model, "lang": lang, "hotwords": hw,
                                 "segments": segs}, ensure_ascii=False), encoding="utf-8")
    return segs
