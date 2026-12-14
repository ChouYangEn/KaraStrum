"""Turn raw lyrics (e.g. a YouTube description) into the lines that are actually SUNG, in sung order.

1. clean_lyrics(): keep only real lyric lines of one language. Drops titles (《...》, the song title),
   credits (詞／曲／編曲／© / CCLI / "translated by" ...), links, prose paragraphs, bare section names
   ("Verse1", "Chorus", "副歌" -> become [Section] headers), instructions ("Repeat Chorus x2", "副歌重複兩次")
   and interleaved translation lines. A label in front of a lyric ("[Verse] 在乾旱…", "Chorus: …", "副歌：…",
   "男：…") is taken off (a section label starts that section); a row holding several lyric lines
   ("[Verse] l1 l2 l3 l4") is split into lines. Lines are told apart by script
   (karastrum.languages.line_script); two languages of the same script (e.g. Spanish lyrics + English
   translation) by stop words.
2. arrange_lines(): descriptions list every stanza once, but songs repeat them; a text that already lists
   every repeat is followed as given. The text lines form a grammar (next line free, back to a stanza start
   cheap, anything else dear) and ONE best path through it explains the whole Whisper transcript of the
   vocals (dynamic programme): a line matches a stretch of the transcript (pinyin-aware alignment), or is
   inserted between its neighbours without evidence when the structure says it was sung and there is
   singing to put it on, and transcript the lyrics do not explain (talk, ad-libs, hallucinations) is
   garbage. Lines never on the path are dropped (not heard). Each matched line carries the time span of its
   ASR evidence, which the forced alignment uses as window.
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
# a label in front of the lyric on the same line: "[Verse] 在乾旱…", "【副歌】住在…", "Chorus: …", "Chour: …" (typos
# are short Latin words), "V1: …", "副歌：…", and singer labels ("男：", "女：", "合：", "(All)") that name no section
_LABEL = rf"{SECTION_WORD}\s*[\d一二三四五六七八九]*|[A-Za-z]{{1,8}}\s*\d{{0,2}}"
SINGER_WORD = r"男|女|合|眾|众|領|领|齊|齐|all|men|women|solo|leader"
SECTION_CODE = re.compile(r"(?:[VCBTI]|PC|CH|Ch|Pre|Vs)\s*\d{0,2}")  # V1, C, B2, PC, Pre
CODE_NAMES = {"V": "Verse", "VS": "Verse", "C": "Chorus", "CH": "Chorus", "B": "Bridge", "T": "Tag", "I": "Intro",
              "PC": "Pre-Chorus", "PRE": "Pre-Chorus"}
# ... or a clear section name and a space: "Verse 1 在乾旱…", "副歌 住在…"
_PLAIN_LABEL = (r"(?:pre[\s\-]?chorus|verse|chorus|bridge|tag|refrain|主歌|副歌|導歌|导歌|橋段|桥段|前副歌|預備副歌)"
                r"\s*[\d一二三四五六七八九]*")
INLINE_LABEL = re.compile(
    rf"^\s*(?:[\[【(（]\s*(?P<b>{_LABEL}|{SINGER_WORD})\s*[\]】)）]\s*[:：]?|(?P<c>{_LABEL}|{SINGER_WORD})\s*[:：]"
    rf"|(?P<d>{_PLAIN_LABEL})\s+(?=[^\x00-\x7f]))\s*(?P<rest>\S.*)$", re.I)
# instructions, not lyrics: "Repeat Chorus x2", "(重複副歌)", "副歌重複兩次", "Chorus x2", "x2"
INSTRUCTION = re.compile(
    rf"^[\(（\[【]?\s*(?:repeat\b|重複|重复|反覆|反复|[xX×]\s*\d+\s*[\)）\]】]?$)"
    rf"|(?:{SECTION_WORD}).*(?:重複|重复|反覆|反复|[xX×]\s*\d|\d\s*[xX×]|[一兩两二三四2-4]\s*[次遍]|again)", re.I)
INSTRUCTION_MAX_UNITS = 12
# a singer label inside the line: "讚美祢 女：敬拜祢", "(合) 哈利路亞"
SINGER_ANY = re.compile(rf"(?:^|(?<=\s))(?:[\(（\[【]\s*(?:{SINGER_WORD})\s*[\)）\]】]\s*[:：]?|(?:{SINGER_WORD})\s*[:：])\s*",
                        re.I)
# several lyric lines written on one row ("[Verse] 在乾旱無水之地 我渴慕祢 在曠野無人之處 我尋求祢 …"): a CJK line
# longer than ROW_MIN_UNITS made of >= 3 short chunks (spaces / punctuation, each <= ROW_CHUNK_MAX units) is
# split between chunks into lines as close to ROW_LINE_UNITS units as possible (at most ROW_LINE_MAX). A prose
# sentence has longer clauses.
ROW_MIN_UNITS = 20
ROW_CHUNK_MAX = 16          # 12 when the row reads like a sentence (comma and full stop, PROSE_SENTENCE)
ROW_CHUNK_MAX_SENTENCE = 12
ROW_LINE_UNITS = 12
ROW_LINE_MAX = 16
# ... and where the recording shows the singer's pauses (resplit_rows), a break at a pause longer than
# ROW_PAUSE_REF times the row's usual gap between two units is cheaper by ROW_PAUSE_W per unit of excess
# (measured on 15 songs: between two lines the pause is 2.3x the usual gap, inside a line 1.3x)
ROW_PAUSE_REF = 1.8
ROW_PAUSE_CAP = 4.0
ROW_PAUSE_W = 10.0
_ROW_CHUNK = re.compile(r"[^\s，,、；;。！!？?]+[，,、；;。！!？?]*")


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


def _section_name(m: re.Match | str) -> str:
    name = re.sub(r"^[\(（\[【]|[\)）\]】]|[:：]$", "", m if isinstance(m, str) else m.group(1)).strip()
    name = re.sub(r"\s*[xX×]\s*\d+$", "", name).strip()
    name = re.sub(r"(?<=[A-Za-z])(\d)", r" \1", name)  # Verse1 -> Verse 1
    return name


def _is_instruction(line: str) -> bool:
    return bool(INSTRUCTION.search(line)) and len(UNIT_RE.findall(line)) <= INSTRUCTION_MAX_UNITS


def _inline_label(line: str, title: str | None = None):
    """"[Verse] 在乾旱…" -> ("Verse", "在乾旱…"); singer labels ("男：…") -> ("", rest); no label -> (None, line).
    Credits ("詞曲：…") are not labels (clean_lyrics drops them before)."""
    m = INLINE_LABEL.match(line)
    if not m or not UNIT_RE.search(m.group("rest")):
        return None, line
    lab = (m.group("b") or m.group("c") or m.group("d")).strip()
    rest = m.group("rest")
    section_word = bool(re.search(SECTION_WORD, lab, re.I))
    if (not section_word and not re.fullmatch(SINGER_WORD, lab, re.I) and not SECTION_CODE.fullmatch(lab)
            and not re.search(r"[^\x00-\x7f]", rest)):
        return None, line  # "Key: G", "Tempo: 72" in an English description: a typo label only before CJK lyrics
    if _is_title(rest, title) and not section_word:
        return None, line  # "【MV】歌名" is a title line
    if re.fullmatch(SINGER_WORD, lab, re.I):
        return "", m.group("rest").strip()
    code = SECTION_CODE.fullmatch(lab)
    if code and not section_word:  # V1 -> Verse 1, PC -> Pre-Chorus
        head = re.match(r"[A-Za-z]+", lab).group(0)
        lab = CODE_NAMES[head.upper() if len(head) > 1 and head.upper() in CODE_NAMES else head[0].upper()] + lab[len(head):]
    return _section_name(lab), m.group("rest").strip()


def _row_chunks(line: str, script: str):
    """[(start, end, units)] of the chunks of a row holding several lyric lines (see ROW_MIN_UNITS), else None."""
    if script not in ("zh", "ja", "ko") or len(UNIT_RE.findall(line)) <= ROW_MIN_UNITS or PROSE_WORDS.search(line):
        return None
    chunks = [(m.start(), m.end(), len(UNIT_RE.findall(m.group(0)))) for m in _ROW_CHUNK.finditer(line)]
    chunks = [c for c in chunks if c[2]]
    if len(chunks) < 3 or max(c[2] for c in chunks) > (ROW_CHUNK_MAX_SENTENCE if PROSE_SENTENCE.search(line)
                                                        else ROW_CHUNK_MAX):
        return None
    return chunks


def _split_chunks(line: str, chunks, pauses=None) -> list[str]:
    """Split a row between its chunks into lines near ROW_LINE_UNITS units (at most ROW_LINE_MAX); a line costs
    (units - target)^2. pauses[b] (optional): the sung pause between chunk b and b + 1 relative to the row's
    usual gap between two units; a break where the singer pauses longer than ROW_PAUSE_REF is cheaper."""
    n = len(chunks)
    best = [0.0] + [math.inf] * n  # best[j]: cost of splitting chunks[:j]
    back = [0] * (n + 1)
    for j in range(1, n + 1):
        brk = 0.0
        if pauses is not None and j < n and pauses[j - 1] is not None:
            brk = -ROW_PAUSE_W * (min(pauses[j - 1], ROW_PAUSE_CAP) - ROW_PAUSE_REF)
        k = 0
        for i in range(j - 1, -1, -1):
            k += chunks[i][2]
            if k > ROW_LINE_MAX and i < j - 1:
                break
            c = best[i] + (k - ROW_LINE_UNITS) ** 2 + brk
            if c < best[j]:
                best[j], back[j] = c, i
    out, j = [], n
    while j:
        i = back[j]
        out.append(line[chunks[i][0]:chunks[j - 1][1]].strip())
        j = i
    return out[::-1]


def _split_row(line: str, script: str) -> list[str]:
    """A row holding several lyric lines -> the lines (see ROW_MIN_UNITS); any other line -> [line]."""
    chunks = _row_chunks(line, script)
    return [line] if chunks is None else _split_chunks(line, chunks)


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
        return (i > 0 and link[i - 1]) or (i + 1 < n and link[i + 1])  # the caption of a link

    def prose(l):
        n_units = len(UNIT_RE.findall(l))
        return n_units > MAX_LINE_UNITS or (n_units >= PROSE_SENTENCE_UNITS and PROSE_SENTENCE.search(l)
                                            and (n_units >= PROSE_LONG_UNITS or PROSE_WORDS.search(l)))

    def lyric(i, l, script):
        """-> (section label or None, [lyric lines]) of a raw line that is not a header ([] = junk)."""
        if CREDIT.search(l) or LINK.search(l):
            return None, []
        lab, rest = _inline_label(l, title)
        rest = SINGER_ANY.sub("", rest).strip()
        if not rest or (lab is None and _is_instruction(l)) or junk(i, rest):
            return None, []
        return lab, [p for p in _split_row(rest, script) if not prose(p)]

    if lang == "auto":
        counts, by_script = {}, {}
        for i, l in enumerate(raw_lines):
            if not l or SECTION_RE.match(l) or BARE_SECTION.match(l):
                continue
            lg0 = _line_lang(_inline_label(l, title)[1])
            for p in lyric(i, l, lg0)[1]:
                lg = _line_lang(p)
                if lg and not _is_title(p, title):
                    counts[lg] = counts.get(lg, 0) + 1
                    by_script.setdefault(lg, []).append(p)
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
                lab, pieces = lyric(i, l, script)
                pieces = [p for p in pieces if _keep_line(p, lang, script)]
                if not pieces:
                    continue
                if lab:  # "[Verse] 在乾旱…": the label starts its section
                    if seen_in_stanza:
                        stanza += 1
                        seen_in_stanza = False
                    section = lab
                row = re.sub(r"\s+", " ", " ".join(pieces)) if len(pieces) > 1 else None
                for p in pieces:
                    cands.append({"line": re.sub(r"\s+", " ", p), "section": section, "stanza": stanza,
                                  "title": _is_title(p, title), "row": row})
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
        if c["row"]:
            out[-1]["row"] = c["row"]  # split from this row (resplit_rows may split it again)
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


def asr_unit_stream(segments, lang, ends=False):
    """ASR segments -> ([normalised unit], [time of each unit][, [end of each unit]]). Word timestamps when the
    backend gave them (a word of several units is spread over its span), else spread linearly inside the
    segment."""
    units, times, until = [], [], []
    for sg in segments:
        words = _fix_word_times([w for w in (sg.get("words") or []) if _units(w["word"], lang)])
        spans = [(w["word"], float(w["start"]), float(w["end"])) for w in words] or [
            (sg["text"], float(sg["start"]), float(sg["end"]))]
        for text, a, b in spans:
            wu = _units(text, lang)
            for i, u in enumerate(wu):
                units.append(u)
                times.append(a + (b - a) * i / len(wu))
                until.append(a + (b - a) * (i + 1) / len(wu))
    return (units, times, until) if ends else (units, times)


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


# ------------------------------------------------------------------ the sung order: one global best match
# The text lines are a grammar: after line j the singer goes on with line j+1 (free), goes back to a stanza's
# first line (a repeat), skips ahead to a stanza, repeats the line, or anything else (dearest). The Whisper unit
# stream is explained from left to right by one path through that grammar (dynamic programme over the stream):
#   - a line MATCHES a stretch of the stream: its fuzzy alignment score (_semi_global: 2 per same unit, 1.3 per
#     homophone, -1 per other, GAP per gap) minus MATCH_COST per unit of the line;
#   - a line is INSERTED without evidence (Whisper missed it, the structure says it was sung): INSERT_COST per
#     unit - kept only if there is singing to put it on (_room);
#   - a stream unit no line explains is GARBAGE (talk, ad-libs, hallucinations): GARBAGE_COST each.
# Text lines never on the path are dropped (not heard). Measured on 15 worship songs with a hand-made sung
# sequence (docs/architecture.md), the whole analysis with the description text as pasted: 98.5 % of the
# placed lines right, 96 % of the sung lines found (0.3.0: 87 % / 63 %).
MATCH_COST = 0.9
INSERT_COST = 0.6
GARBAGE_COST = 0.3
TRANS = {"start_stanza": 1.0, "start_any": 4.0, "jump": 1.0, "skip": 2.0, "repeat": 2.0, "any": 4.0}
MIN_MATCH = 0.3            # a match needs this share of the line's units (and all units of a line < 4 units)
SHORT_LINE = 4
INSERT_ROUNDS = 4          # at most this many lines inserted one after the other
SECONDS_PER_UNIT = 0.22    # an inserted line needs this much singing per unit between its matched neighbours
UNITS_PER_UNIT = 0.4       # ... or, without times, this many unclaimed stream units per unit
MAX_SECONDS_PER_UNIT = 1.0  # a match spanning more than this per unit (+ 3 s) is two passages glued by a sparse
#                             transcript, not one line


def _transitions(lines):
    """trans[j, i]: score of going on with line i after line j - 1 (row 0: the start of the song)."""
    L = len(lines)
    first = [i == 0 or lines[i]["stanza"] != lines[i - 1]["stanza"] for i in range(L)]
    tr = np.full((L + 1, L), -TRANS["any"])
    for i in range(L):
        tr[0, i] = 0.0 if i == 0 else -TRANS["start_stanza"] if first[i] else -TRANS["start_any"]
    for j in range(L):
        for i in range(L):
            tr[j + 1, i] = (0.0 if i == j + 1 else -TRANS["repeat"] if i == j else
                            -TRANS["jump"] if first[i] and i <= j else -TRANS["skip"] if first[i] else -TRANS["any"])
    return tr


def _sung_clock(a_times, vocal_spans):
    """Seconds of singing (vocal_spans) before each stream unit's time; without spans, the time itself."""
    t = np.asarray(a_times, float)
    if vocal_spans is None:
        return t
    sp = np.array(sorted((float(a), float(b)) for a, b in vocal_spans), float).reshape(-1, 2)
    return np.clip(t[:, None] - sp[:, 0][None, :], 0.0, (sp[:, 1] - sp[:, 0])[None, :]).sum(axis=1)


def _line_matches(units, a_units, a_times, vocal_spans=None):
    """Per text line: (score of the best match of the whole line ending just before stream unit e, for e in
    0..M (-inf where none is allowed), its first stream unit). A match may span MAX_SECONDS_PER_UNIT per unit
    (+ 3 s) of SINGING (vocal_spans): an interlude inside a slow line does not count, a verse Whisper missed
    between two glued passages does."""
    M = len(a_units)
    clock = _sung_clock(a_times, vocal_spans) if a_times is not None else None
    sim_cache, by_key, out = {}, {}, []
    for u in units:
        key = tuple(u)
        if key not in by_key:
            if not u or not M:
                by_key[key] = (np.full(M + 1, -np.inf), np.zeros(M + 1, int))
            else:
                h, s, m = _semi_global(u, a_units, sim_cache)
                need = len(u) if len(u) < SHORT_LINE else max(1, math.ceil(MIN_MATCH * len(u)))
                ok = m >= need
                ok[0] = False
                if clock is not None:
                    t = clock
                    e = np.arange(1, M + 1)
                    span = np.zeros(M + 1)
                    span[1:] = t[e - 1] - t[np.minimum(s[1:], M - 1)]
                    ok &= span <= MAX_SECONDS_PER_UNIT * len(u) + 3.0
                by_key[key] = (np.where(ok, h - MATCH_COST * len(u), -np.inf), s)
        out.append(by_key[key])
    return out


def _best_path(lines, units, a_units, a_times, vocal_spans=None):
    """The best path (see above) -> [(line, first stream unit, end stream unit)], first = None when inserted."""
    L, M = len(lines), len(a_units)
    n = np.array([len(u) for u in units], float)
    tr = _transitions(lines)
    matches = _line_matches(units, a_units, a_times, vocal_spans)
    G = np.full((M + 1, L + 1), -np.inf)       # best score with stream units [0, e) explained, last line j - 1
    kind = np.zeros((M + 1, L + 1), np.int8)   # 0 start, 1 garbage (from e - 1), 2 matched line
    from_s = np.zeros((M + 1, L + 1), int)     # matched: its first stream unit
    from_j = np.zeros((M + 1, L + 1), int)     # matched: the state before it
    ins = np.full((M + 1, INSERT_ROUNDS, L + 1), -1, int)  # inserted in round r: the state before it
    ar = np.arange(L)
    for e in range(M + 1):
        if e == 0:
            cur = np.full(L + 1, -np.inf)
            cur[0] = 0.0
        else:
            cur = G[e - 1] - GARBAGE_COST
            kind[e] = 1
            for i in range(L):
                v = matches[i][0][e]
                if v == -np.inf:
                    continue
                s = int(matches[i][1][e])
                cand = G[s] + tr[:, i]
                j = int(np.argmax(cand))
                if cand[j] + v > cur[i + 1]:
                    cur[i + 1] = cand[j] + v
                    kind[e, i + 1], from_s[e, i + 1], from_j[e, i + 1] = 2, s, j
        for r in range(INSERT_ROUNDS):
            cand = cur[:, None] + tr - INSERT_COST * n[None, :]
            j = np.argmax(cand, 0)
            val = cand[j, ar]
            better = val > cur[1:] + 1e-9
            if not better.any():
                break
            cur = cur.copy()
            cur[1:][better] = val[better]
            ins[e, r, 1:][better] = j[better]
        G[e] = cur
    path = []
    e, j = M, int(np.argmax(G[M]))
    while True:
        for r in range(INSERT_ROUNDS - 1, -1, -1):  # undo the insertions at e, last round first
            if j > 0 and ins[e, r, j] >= 0:
                path.append((j - 1, None, e))
                j = int(ins[e, r, j])
        if e == 0 or j == 0 and kind[e, 0] == 0:
            break
        if kind[e, j] == 1:
            e -= 1
        elif kind[e, j] == 2:
            path.append((j - 1, int(from_s[e, j]), e))
            e, j = int(from_s[e, j]), int(from_j[e, j])
        else:
            break
    path.reverse()
    return path


def _room(path, units, a_times, vocal_spans):
    """Inserted lines need singing to sit on: per run of inserted lines between two matched ones (or the start /
    end of the song), the seconds of singing in between (vocal_spans; else the time between the neighbours'
    stream units) must give SECONDS_PER_UNIT per unit - without times, the unclaimed stream units UNITS_PER_UNIT
    per unit. Lines of a run that do not fit are dropped from its end."""
    keep = [True] * len(path)
    k = 0
    while k < len(path):
        if path[k][1] is not None:
            k += 1
            continue
        m = k
        while m < len(path) and path[m][1] is None:
            m += 1
        u0 = path[k - 1][2] if k > 0 else 0
        u1 = path[m][1] if m < len(path) else None
        if a_times is not None and len(a_times):
            ta = a_times[u0 - 1] if u0 > 0 else 0.0
            tb = a_times[u1] if u1 is not None and u1 < len(a_times) else float("inf")
            if vocal_spans is not None:
                room = sum(max(0.0, min(b, tb) - max(a, ta)) for a, b in vocal_spans)
            else:
                room = (tb - ta) if u0 > 0 and u1 is not None else 0.0
            per = SECONDS_PER_UNIT
        else:
            room = ((u1 if u1 is not None else u0) - u0)
            per = UNITS_PER_UNIT
        need = 0.0
        for q in range(k, m):
            need += per * len(units[path[q][0]])
            keep[q] = need <= room
        k = m
    return [p for p, ok in zip(path, keep) if ok]


def arrange_lines(lines, asr_units, lang, log=print, asr_times=None, vocal_spans=None):
    """lines: [{"line", "section", "stanza"}] (text order); asr_units: normalised ASR unit stream;
    asr_times: the time of each unit (optional); vocal_spans: [(start, end)] of singing (optional, all ASR
    segments before filtering): the room for lines inserted without evidence.

    Returns (sung, dropped): sung = [{"line", "section", "stanza", "src": text index,
    "asr": (a_start, a_end) | None}] in the order they are sung (repeats included), dropped = text
    indices never sung."""
    units = [_units(l["line"], lang) for l in lines]
    path = _best_path(lines, units, asr_units, asr_times, vocal_spans) if asr_units else []
    if not any(s is not None for _, s, _ in path):
        return [], list(range(len(lines)))  # nothing heard: no structure to insert into
    path = _room(path, units, asr_times, vocal_spans)
    n_ins = sum(1 for _, s, _ in path if s is None)
    if n_ins:
        log(f"  {n_ins} line(s) placed between their neighbours without being heard (the song's structure)")
    sung = [dict(lines[i], src=i, asr=(s, e) if s is not None else None) for i, s, e in path]
    used = {i for i, _, _ in path}
    return sung, [i for i in range(len(lines)) if i not in used]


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
    # a text that writes every repeat out has copies of a line the path did not need: not "not heard"
    heard = {s["line"] for s in sung}
    unheard = list(dict.fromkeys(lines[i]["line"] for i in dropped if lines[i]["line"] not in heard))
    if unheard:
        msgs.append("not heard in the recording (dropped): " + " | ".join(unheard))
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


def _anchors(line_units, a_units, a_times, span, a_ends):
    """The units of a matched line that Whisper heard: [(unit index in the line, start, end of the ASR unit it
    matched)] for the same unit or a homophone (global alignment of the line against its matched ASR stretch).
    The forced alignment keeps these units near that span: on a long held note wav2vec2 often sees no character
    and would squeeze the first words of the line against the next ones, seconds late. The end matters: Whisper
    stretches the first word after a rest back over the rest (你 25.04-26.94, sung at 26.96)."""
    a0, a1 = span
    b = a_units[a0:a1]
    n, m = len(line_units), len(b)
    if not n or not m:
        return []
    sim = np.array([[unit_similarity(x, y) for y in b] for x in line_units])
    gap = -0.6
    H = np.zeros((n + 1, m + 1))
    H[1:, 0] = gap * np.arange(1, n + 1)
    H[0, 1:] = gap * np.arange(1, m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            H[i, j] = max(H[i - 1, j - 1] + sim[i - 1, j - 1], H[i - 1, j] + gap, H[i, j - 1] + gap)
    out, i, j = [], n, m
    while i > 0 and j > 0:
        if H[i, j] == H[i - 1, j - 1] + sim[i - 1, j - 1]:
            if sim[i - 1, j - 1] > 0:
                out.append((i - 1, float(a_times[a0 + j - 1]), float(a_ends[a0 + j - 1])))
            i, j = i - 1, j - 1
        elif H[i, j] == H[i - 1, j] + gap:
            i -= 1
        else:
            j -= 1
    return out[::-1]


def resplit_rows(lines, lang, a_units, a_times, a_ends):
    """Lines split from one row (clean_lyrics: "row") are split again where the recording shows the singer's
    pauses: the row's best match in the transcript gives each chunk boundary's pause (start of the next
    chunk's first unit minus start of the chunk's last unit, over the row's median gap between two units)."""
    if not a_units or not any(l.get("row") for l in lines):
        return lines
    out, i, cache = [], 0, {}
    while i < len(lines):
        row = lines[i].get("row")
        j = i + 1
        while row and j < len(lines) and lines[j].get("row") == row and lines[j]["stanza"] == lines[i]["stanza"]:
            j += 1
        if not row:
            out.append(lines[i])
            i = j
            continue
        script = languages.script_of(lang)
        chunks = _row_chunks(row, script)
        pieces = None
        if chunks:
            units = _units(row, lang)
            H, S, M = _semi_global(units, a_units, cache)
            e = int(np.argmax(H))
            if M[e] >= 0.5 * len(units):
                t = {ui: a for ui, a, _ in _anchors(units, a_units, a_times, (int(S[e]), e), a_ends)}
                gaps = [t[u + 1] - t[u] for u in range(len(units) - 1) if u in t and u + 1 in t]
                usual = float(np.median(gaps)) if gaps else 0.0
                last, pauses = -1, []
                for _, _, k in chunks:
                    last += k
                    pauses.append((t[last + 1] - t[last]) / usual
                                  if usual > 0 and last in t and last + 1 in t else None)
                pieces = _split_chunks(row, chunks, pauses[:-1])
        if pieces is None:
            out.extend(lines[i:j])
        else:
            out.extend(dict(lines[i], line=p) for p in pieces)
        i = j
    return out


def _arrange_with(lines, asr_segments, lang, singing, log):
    """arrange_lyrics() on one transcript -> (lines (rows re-split), sung, dropped, located, spans, explained):
    explained = the share of the transcript's units inside matched lines; the rest is talk, ad-libs and
    hallucination (the segments clean_segments drops count as unexplained too)."""
    clean = clean_segments(asr_segments, lang)
    n_dropped = sum(len(_units(sg.get("text", ""), lang)) for sg in asr_segments) - sum(
        len(_units(sg.get("text", ""), lang)) for sg in clean)
    if len(clean) < len(asr_segments):
        log(f"  ASR: {len(asr_segments) - len(clean)} of {len(asr_segments)} segments dropped as hallucination / smear")
    units, times, ends = asr_unit_stream(clean, lang, ends=True)
    lines = resplit_rows(lines, lang, units, times, ends)
    spans = ([(float(a), float(b)) for a, b in singing] if singing is not None
             else [(float(sg["start"]), float(sg["end"])) for sg in asr_segments])
    sung, dropped = arrange_lines(lines, units, lang, log=log, asr_times=times, vocal_spans=spans)
    located = bool(sung)
    if not sung:
        sung = [dict(l, src=i, asr=None) for i, l in enumerate(lines)]
        dropped = []
    for s in sung:
        a = s.get("asr")
        s["time"] = (times[a[0]], times[min(a[1], len(times)) - 1]) if a and times else None
        s["window"] = s["time"]
        s["anchors"] = _anchors(_units(s["line"], lang), units, times, a, ends) if a and times else None
    explained = sum(s["asr"][1] - s["asr"][0] for s in sung if s.get("asr")) / max(1, len(units) + max(0, n_dropped))
    return lines, sung, dropped, located, spans, explained


RETIME_MAX_S = 20.0  # a line both transcripts heard: the two times may differ this much and still be one occurrence


def _retime(sung, ref):
    """sung: the arrangement from the second transcript; ref: the one from Whisper. Lines both heard (same
    text, the same order, times <= RETIME_MAX_S apart: a longest common subsequence) take Whisper's time,
    window and anchors - its word times are closer to the singing than the aligner times of the second
    transcript, which on a repeated line ("住在祢裡面 住在祢裡面") can land on the neighbouring repeat. Lines only
    the second transcript heard keep its time when it lies between their re-timed neighbours, else they are
    placed between them (time None, bound_fills). Returns the number of lines re-timed."""
    n, m = len(sung), len(ref)

    def ok(i, j):
        a, b = sung[i], ref[j]
        return (a["line"] == b["line"] and a["time"] is not None and b["time"] is not None
                and abs(a["time"][0] - b["time"][0]) <= RETIME_MAX_S)

    H = np.zeros((n + 1, m + 1), int)
    for i in range(n):
        for j in range(m):
            H[i + 1, j + 1] = H[i, j] + 1 if ok(i, j) else max(H[i, j + 1], H[i + 1, j])
    pairs, i, j = [], n, m
    while i and j:
        if ok(i - 1, j - 1) and H[i, j] == H[i - 1, j - 1] + 1:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif H[i - 1, j] >= H[i, j - 1]:
            i -= 1
        else:
            j -= 1
    took = dict(pairs)
    for i, j in took.items():
        for k in ("time", "window", "anchors"):
            sung[i][k] = ref[j][k]
    # the second transcript's own times must stay in order with the re-timed lines around them
    prev_end = -math.inf
    for i, s in enumerate(sung):
        if s["time"] is None:
            continue
        if i not in took:
            nxt = next((sung[k]["time"][0] for k in range(i + 1, n) if k in took), math.inf)
            if not (s["time"][0] >= prev_end - 0.5 and s["time"][1] <= nxt + 0.5):
                s["time"] = s["window"] = s["anchors"] = None
                continue
        prev_end = s["time"][1]
    return len(took)


def arrange_lyrics(raw_text: str, asr_segments, lang: str = "auto", title: str | None = None, log=print,
                   singing=None, alt_segments=None, names=("Whisper", "Qwen3-ASR")):
    """Raw text + Whisper segments -> (lang, sung lines with sections and time spans, dropped text lines).

    sung[i]["time"] = (start, end) seconds of the ASR evidence, or None for a line placed between its
    neighbours; sung[i]["window"] = the aligner's window: the evidence span, or for a placed line the span of
    vocal activity between its neighbours (bound_fills), or None (the neighbours' bounds); sung[i]["anchors"] =
    [(unit index, start, end)] of the units Whisper heard (_anchors), None for a placed line.
    singing: [(start, end)] where the vocal stem sounds (vocal_activity.singing_spans): the room for placed
    lines; without it the ASR segments stand in (Whisper also writes text over silence, so they overstate it).
    alt_segments: a second transcript (karastrum.qwen_asr_backend): the lyrics are arranged with each and the
    one whose transcript the lyrics explain best (_arrange_with's "explained") is kept - Whisper and Qwen3-ASR
    each hear some songs better; when the second one wins, the lines both heard take Whisper's times (_retime).
    15 songs, whole analyze.py: lines placed right / found 98.5 / 96.1 % with Whisper alone, 98.9 / 97.8 %."""
    lang, lines0 = clean_lyrics(raw_text, lang, title)
    if not lines0:
        raise ValueError("沒有找到歌詞行（請確認貼上的文字含有歌詞）")
    cands = [(names[0], asr_segments)] + ([(names[1], alt_segments)] if alt_segments else [])
    results = []
    for name, segs in cands:
        logs = []
        results.append((name, logs, _arrange_with(lines0, segs, lang, singing, logs.append)))
    best = max(range(len(results)), key=lambda k: (results[k][2][3], results[k][2][5], -k))
    name, logs, (lines, sung, dropped, located, spans, explained) = results[best]
    if len(results) > 1:
        log("  transcript used: " + name + " (" + ", ".join(
            f"{n}: lyrics explain {r[5]:.0%}" for n, _, r in results) + ")")
        if best != 0 and results[0][2][3]:
            k = _retime(sung, results[0][2][1])
            log(f"  {k} of {len(sung)} lines timed by {results[0][0]} (heard by both)")
    for m in logs:
        log(m)
    if not located:
        log("  could not locate any line in the recording; keeping the given order")
    if located:
        bound_fills(sung, spans)
    label_sections(lines, sung)
    for m in arrangement_report(lines, sung, dropped):
        log("  " + m)
    return lang, sung, dropped


def bound_fills(sung, segments):
    """Lines placed between their anchored neighbours (time None) get the span of vocal activity - the singing
    spans of the vocal stem, or the raw ASR segments (hallucinated ones included) - inside that gap as their
    "window", so the aligner cannot spread them over an intro or interlude where nobody sings (a verse whose
    transcript Whisper hallucinated must still land on the singing). A gap without any keeps None (the
    neighbours' bounds). segments: ASR segments ({"start", "end"}) or (start, end) spans."""
    spans = [(float(sg["start"]), float(sg["end"])) if isinstance(sg, dict) else (float(sg[0]), float(sg[1]))
             for sg in segments]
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
    from .audio import load_audio
    from .vocal_activity import singing_spans

    singing = singing_spans(load_audio(vocals, sr=16000)[0])
    alt = cached_second_asr(vocals, work_dir, lang0, device, log=log)
    _, sung, _ = arrange_lyrics(raw_text, segs, lang0, title, log=log, singing=singing, alt_segments=alt)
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


SECOND_ASR_CACHE_VERSION = 1


def cached_second_asr(vocals_path, work_dir, lang, device, log=print):
    """The second transcript (Qwen3-ASR, karastrum.qwen_asr_backend) cached in work_dir/asr_qwen.json, or None
    where it cannot run (not Chinese, no CUDA GPU with enough memory, models not downloaded) or fails - the
    lyrics are then arranged with Whisper alone."""
    from . import qwen_asr_backend as Q

    ok, why = Q.usable(lang, device)
    if not ok:
        if lang in Q.LANGS:
            log(f"  second transcript (Qwen3-ASR) not used: {why}")
        return None
    cache = Path(work_dir) / "asr_qwen.json"
    vp = Path(vocals_path)
    if cache.exists() and cache.stat().st_mtime > vp.stat().st_mtime:
        d = json.loads(cache.read_text(encoding="utf-8"))
        if d.get("model") == Q.MODEL_NAME and d.get("lang") == lang and d.get("version") == SECOND_ASR_CACHE_VERSION:
            log("  [cache] asr_qwen.json")
            return d["segments"]
    from .audio import load_audio

    audio, _ = load_audio(vp, sr=16000)
    try:
        segs = Q.run_qwen_asr(audio, lang, device, log=log)
    except Exception as e:  # noqa: BLE001  (out of GPU memory, a broken model download ...)
        log(f"  second transcript (Qwen3-ASR) failed ({type(e).__name__}: {str(e)[:160]}); using Whisper alone")
        return None
    cache.write_text(json.dumps({"version": SECOND_ASR_CACHE_VERSION, "model": Q.MODEL_NAME, "lang": lang,
                                 "segments": segs}, ensure_ascii=False), encoding="utf-8")
    return segs
