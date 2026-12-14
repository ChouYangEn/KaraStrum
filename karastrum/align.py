"""Step A4: lyrics forced alignment (text from lyrics.txt is ground truth).

Pipeline
  1. wav2vec2 CTC emissions for the whole vocals track (WhisperX's alignment model).
  2. WhisperX ASR -> rough segments. The recognised *text is never output*; it is only
     matched (pinyin-aware DP) against the lyrics to find approximate line positions.
  3. One global CTC Viterbi forced alignment of the full lyric token sequence, where every
     line is constrained to a (generous) time window derived from step 2.
  4. Token end times extended by vocal activity; low-confidence lines are linearly
     interpolated from neighbouring lines and flagged ``uncertain``.
Chinese / Japanese / Korean: one character (syllable) = one token. Other scripts (Latin, Cyrillic, Greek,
Arabic ...): one word = one token. Languages and their alignment models: autostrum/languages.py.
"""
from __future__ import annotations

import math
import os
import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache

import numpy as np

from . import languages

FRAME = 0.02  # wav2vec2 frame hop (320 samples @ 16 kHz)

CJK = r"[㐀-䶿一-鿿豈-﫿぀-ヿ가-힯]"
# letters of a word: Latin (+ Vietnamese, combining marks), Greek, Cyrillic, Armenian, Hebrew, Arabic, Indic,
# Thai, Georgian; punctuation of those scripts (Greek ;, Hebrew maqaf, Arabic comma, danda ...) is left out
_LETTERS = ("A-Za-z0-9À-ÖØ-öø-ɏ\u0300-\u036fḀ-ỿ\u0370-\u037d\u037f-\u0386\u0388-\u03ffἀ-῿Ѐ-ԯԱ-և"
            "\u05b0-\u05bd\u05bf-\u05f4\u0610-\u061a\u0620-\u065f\u066e-\u06d3\u06d5-\u06ffݐ-ݿࢠ-ࣿﭐ-﷽ﹰ-ﻼ"
            "\u0900-\u0963\u0966-\u0dff\u0e00-\u0e7fႠ-ჿ'’")
WORD = f"[{_LETTERS}]+(?:-[{_LETTERS}]+)*"
UNIT_RE = re.compile(f"{CJK}|{WORD}")
CJK_RE = re.compile(CJK)
SECTION_RE = re.compile(r"^\s*[\[【]\s*([^\]】]+?)\s*[\]】]\s*$")


# ------------------------------------------------------------------ lyrics parsing
def tokenize_line(line: str):
    """Split a line into tokens whose display texts concatenate back to the exact line.

    Returns list of (display_text, core_unit). Punctuation / spaces are glued to the
    neighbouring unit so the karaoke text is 100% identical to the input.
    """
    units = list(UNIT_RE.finditer(line))
    if not units:
        return [(line, line.strip())] if line.strip() else []
    toks = []
    for k, m in enumerate(units):
        start = 0 if k == 0 else m.start()
        end = units[k + 1].start() if k + 1 < len(units) else len(line)
        toks.append((line[start:end], m.group(0)))
    return toks


def parse_lyrics(text: str):
    lines, section = [], None
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        m = SECTION_RE.match(s)
        if m:
            section = m.group(1).strip()
            continue
        toks = tokenize_line(s)
        if toks:
            lines.append({"line": s, "section": section, "tokens": toks})
    return lines


def detect_language(lines) -> str:
    """Language of the lyrics from their characters (autostrum.languages.detect)."""
    return languages.detect("\n".join(l["line"] for l in lines))


# ------------------------------------------------------------------ normalisation
@lru_cache(maxsize=1)
def _t2s():
    try:
        import opencc

        cc = opencc.OpenCC("t2s")
        return cc.convert
    except Exception:  # noqa: BLE001
        return lambda s: s


def norm_unit(u: str, lang: str) -> str:
    if CJK_RE.fullmatch(u):
        return _t2s()(u)[:1] if lang == "zh" else u
    return unicodedata.normalize("NFC", u).lower().replace("’", "'")


def word_breaks(text: str, spans) -> list[bool]:
    """For units found at spans [(start, end)] of text: True where a unit starts a new word (whitespace
    or punctuation before it, or either side is not CJK). Korean syllables of one word are not split."""
    out = []
    for k, (a, _) in enumerate(spans):
        if k == 0:
            out.append(False)
            continue
        between = text[spans[k - 1][1]:a]
        prev, cur = text[spans[k - 1][0]:spans[k - 1][1]], text[a:spans[k][1]]
        out.append(bool(between.strip() or between) or not (CJK_RE.fullmatch(prev) and CJK_RE.fullmatch(cur)))
    return out


@lru_cache(maxsize=20000)
def _pinyins(ch: str):
    try:
        from pypinyin import Style, pinyin

        return frozenset(pinyin(ch, style=Style.NORMAL, heteronym=True)[0])
    except Exception:  # noqa: BLE001
        return frozenset()


def unit_similarity(a: str, b: str) -> float:
    if a == b:
        return 2.0
    if CJK_RE.fullmatch(a) and CJK_RE.fullmatch(b):
        pa, pb = _pinyins(a), _pinyins(b)
        return 1.3 if pa and pa & pb else -1.0
    if len(a) > 1 and len(b) > 1 and SequenceMatcher(None, a, b).ratio() >= 0.6:
        return 1.0
    return -1.0


# ------------------------------------------------------------------ model / emissions
class AlignModel:
    def __init__(self, lang: str, device: str, model_name: str | None = None, log=print):
        import torch

        if model_name is None:
            # a permissively licensed model per language (languages.ALIGN_MODELS); ValueError if there is none
            model_name = languages.align_model(lang)

        # The HF wav2vec2 models (zh, ja) have only pytorch_model.bin on their main branch.
        # When transformers 4.x loads such a .bin online it also starts a background
        # "auto_conversion" thread that downloads the safetensors bot's PR copy
        # (model.safetensors, +1.2 GB for zh) which is never used. Switch that off; the .bin
        # loads exactly as before. An explicit user setting of the variable is respected.
        os.environ.setdefault("DISABLE_SAFETENSORS_CONVERSION", "true")

        self.torch = torch
        self.device = device
        self.kind = None
        try:
            import whisperx

            self.model, meta = whisperx.load_align_model(language_code=lang, device=device,
                                                         model_name=model_name)
            self.dictionary = {k.lower(): v for k, v in meta["dictionary"].items()}
            self.kind = meta["type"]
            log(f"  align model: whisperx/{self.kind} ({lang})")
        except Exception as e:  # noqa: BLE001 - fall back to plain transformers
            from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

            name = model_name or "jonatasgrosman/wav2vec2-large-xlsr-53-english"  # en only (Apache-2.0)
            log(f"  whisperx align model unavailable ({e}); using transformers {name}")
            proc = Wav2Vec2Processor.from_pretrained(name)
            self.model = Wav2Vec2ForCTC.from_pretrained(name).to(device)
            self.dictionary = {k.lower(): v for k, v in proc.tokenizer.get_vocab().items()}
            self.kind = "huggingface"
        self.model.eval()
        self.blank = 0
        for cand in ("[pad]", "<pad>"):
            if cand in self.dictionary:
                self.blank = self.dictionary[cand]
                break
        self.sep = self.dictionary.get("|")

    def emissions(self, audio16k: np.ndarray, chunk_s: float = 12.0, ctx_s: float = 2.0,
                  offsets=(0.0, 1 / 3, 2 / 3), log=print):
        """Log-posteriors for the whole track. wav2vec2 degrades on long inputs, so the track
        is cut into short chunks (+context); grids shifted by a fraction of a chunk are
        averaged to smooth out chunk-boundary effects."""
        outs = [self._emissions_grid(audio16k, chunk_s, ctx_s, o * chunk_s) for o in offsets]
        return np.mean(outs, axis=0) if len(outs) > 1 else outs[0]

    def _emissions_grid(self, audio16k, chunk_s, ctx_s, offset):
        torch = self.torch
        sr = 16000
        n = len(audio16k)
        total = int(math.ceil(n / sr / FRAME))
        out = None
        dur = n / sr
        cs = 0.0
        first = True
        while cs < dur:
            ce = min(dur, cs + (chunk_s - offset if first and offset > 0 else chunk_s))
            first = False
            a = max(0.0, cs - ctx_s)
            b = min(dur, ce + ctx_s)
            x = audio16k[int(a * sr): int(b * sr)].astype(np.float32)
            if len(x) < 800:
                x = np.pad(x, (0, 800 - len(x)))
            if self.kind == "huggingface":
                x = (x - x.mean()) / (x.std() + 1e-7)
            with torch.inference_mode():
                t = torch.from_numpy(x)[None].to(self.device)
                if self.kind == "torchaudio":
                    em, _ = self.model(t)
                else:
                    em = self.model(t).logits
                em = torch.log_softmax(em.float(), dim=-1)[0].cpu().numpy()
            if out is None:
                out = np.full((total, em.shape[1]), -1e4, dtype=np.float32)
                out[:, self.blank] = 0.0
            f0, f1 = int(round(cs / FRAME)), min(total, int(round(ce / FRAME)))
            local = np.clip(np.arange(f0, f1) - int(round(a / FRAME)), 0, len(em) - 1)
            out[f0:f1] = em[local]
            cs = ce
        return out

    def unit_ids(self, unit: str, lang: str):
        """Model label ids for one lyric unit; [-1] (wildcard) if nothing is in the vocabulary."""
        u = norm_unit(unit, lang)
        ids = []
        for c in u:
            if c in self.dictionary:
                ids.append(self.dictionary[c])
                continue
            # not in the vocabulary: its decomposition (é -> e + accent, a Hangul syllable -> jamo) often is
            ids.extend(self.dictionary[d] for d in unicodedata.normalize("NFD", c) if d in self.dictionary)
        return ids or [-1]


# ------------------------------------------------------------------ CTC forced alignment
def ctc_viterbi(logp: np.ndarray, seq, blank: int, lo=None, hi=None, star_penalty: float = 1.0):
    """Viterbi CTC alignment. seq: label ids (-1 = wildcard). lo/hi: allowed frame range per
    label (inclusive). Returns per-label (first_frame, last_frame, mean_prob) or None."""
    T = logp.shape[0]
    L = len(seq)
    if L == 0 or T < L:
        return None
    seq = np.asarray(seq)
    nonblank = np.ones(logp.shape[1], bool)
    nonblank[blank] = False
    star = logp[:, nonblank].max(1) - star_penalty
    em_tok = np.where(seq[None, :] >= 0, logp[:, np.maximum(seq, 0)], star[:, None]).astype(np.float32)
    em_blank = logp[:, blank].astype(np.float32)
    S = 2 * L + 1
    NEG = np.float32(-1e30)
    skip = np.zeros(S, bool)
    for k in range(1, L):
        skip[2 * k + 1] = seq[k] < 0 or seq[k - 1] < 0 or seq[k] != seq[k - 1]
    if lo is None:
        lo = np.zeros(L, int)
        hi = np.full(L, T - 1, int)
    lo, hi = np.asarray(lo), np.asarray(hi)
    delta = np.full(S, NEG, np.float32)
    delta[0] = em_blank[0]
    if lo[0] <= 0:
        delta[1] = em_tok[0, 0]
    back = np.zeros((T, S), np.int8)
    tok_states = np.arange(1, S, 2)
    em = np.empty(S, np.float32)
    for t in range(1, T):
        c1 = np.empty(S, np.float32)
        c1[0] = NEG
        c1[1:] = delta[:-1]
        c2 = np.full(S, NEG, np.float32)
        c2[2:] = np.where(skip[2:], delta[:-2], NEG)
        best = delta.copy()
        bp = np.zeros(S, np.int8)
        m = c1 > best
        best[m] = c1[m]
        bp[m] = 1
        m = c2 > best
        best[m] = c2[m]
        bp[m] = 2
        em[0::2] = em_blank[t]
        allowed = (lo <= t) & (t <= hi)
        em[tok_states] = np.where(allowed, em_tok[t], NEG)
        delta = best + em
        back[t] = bp
    s = S - 1 if delta[S - 1] >= delta[S - 2] else S - 2
    if delta[s] < -1e29:
        return None
    states = np.empty(T, np.int32)
    for t in range(T - 1, -1, -1):
        states[t] = s
        s -= int(back[t, s])  # python int: avoid int8 overflow under NumPy 2 promotion
    res = []
    probs = np.exp(em_tok)
    for k in range(L):
        fr = np.flatnonzero(states == 2 * k + 1)
        if len(fr) == 0:
            return None
        res.append((int(fr[0]), int(fr[-1]), float(probs[fr, k].mean())))
    return res


def _build_sequence(model: AlignModel, token_units, lang, breaks=None):
    """token_units: list of unit strings (one per token); breaks[k]: a word boundary before token k
    (default: before every token). -> (seq ids, seq->token map)."""
    seq, owner = [], []
    use_sep = model.sep is not None and lang not in ("zh", "ja")
    for k, u in enumerate(token_units):
        if use_sep and k > 0 and (breaks is None or breaks[k]):
            seq.append(model.sep)
            owner.append(-1)
        for i in model.unit_ids(u, lang):
            seq.append(i)
            owner.append(k)
    return seq, owner


def token_breaks(flat) -> list[bool]:
    """flat: [(line, token, display, unit)] -> word boundary before each token: a new line, something after
    the previous token's unit (space, punctuation), or a non-CJK side (words of other scripts)."""
    out = []
    for k, (li, _, _, u) in enumerate(flat):
        if k == 0 or flat[k - 1][0] != li:
            out.append(True)
            continue
        pd, pu = flat[k - 1][2], flat[k - 1][3]
        tail = pd[pd.find(pu) + len(pu):] if pu in pd else ""
        out.append(bool(tail) or not (CJK_RE.fullmatch(pu) and CJK_RE.fullmatch(u)))
    return out


def _token_spans(res, owner, n_tokens):
    spans = [None] * n_tokens
    for (f0, f1, p), k in zip(res, owner):
        if k < 0:
            continue
        if spans[k] is None:
            spans[k] = [f0, f1, [p]]
        else:
            spans[k][1] = f1
            spans[k][2].append(p)
    return [(s[0], s[1], float(np.mean(s[2]))) for s in spans]


# ------------------------------------------------------------------ ASR (rough positions)
# Which parts of the vocal stem Whisper decodes: "all" = the whole stem; "energy" = only the clips where it sounds
# (karastrum.vocal_activity). On 12 worship songs with a hand-made sung sequence, the pipeline found 94 % of the
# sung lines with "all" and 87 % with "energy" (97 % / 95 % of the placed lines right); Silero VAD (before) 63 %.
# What "all" hallucinates over silence (credits, subtitle lines) is dropped by lyrics_prep.clean_segments.
ASR_REGIONS = "all"


def run_asr(audio16k, lang, device, model_name="large-v3", prompt=None, hotwords=None, log=print):
    """Whisper transcription of the vocals -> [{"start", "end", "text", "words": [{"word","start","end"}],
    "no_speech_prob", "avg_logprob", "compression_ratio"}] (the three scores feed lyrics_prep.clean_segments,
    which drops hallucinated segments). hotwords: the lyric lines (faster-whisper puts them in every window's
    prompt, so garbled passages are transcribed with the song's own words more often).

    faster-whisper directly. Which parts of the vocal stem Whisper decodes: ASR_REGIONS "energy" = the clips of
    karastrum.vocal_activity (where the separated vocal stem carries sound), "all" = the whole stem. The
    built-in Silero VAD (vad_filter) is not used: trained on speech, it dropped most of some songs' singing
    (see vocal_activity). WhisperX's own ASR path was used before 0.3; its VAD step downloads the Silero
    repository from GitHub on every run and, when that stalls, the alignment silently went on without any ASR
    windows. Falls back to whisperx when faster-whisper is missing."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return _run_asr_whisperx(audio16k, lang, device, model_name, prompt, log)
    compute = "float16" if device == "cuda" else "int8"
    log(f"  ASR: faster-whisper {model_name} ({device}, {compute})")

    def load():
        return WhisperModel(model_name, device=device, compute_type=compute)

    try:
        asr = load()
    except OSError as e:
        # Windows without Developer Mode: the first HF download can trip over symlink
        # creation (WinError 1314) even though the files arrived; a second load works.
        log(f"  ASR model load failed once ({str(e)[:120]}); retrying")
        asr = load()
    try:
        kw = {"hotwords": hotwords} if hotwords else {}
        if ASR_REGIONS == "energy":
            from .vocal_activity import asr_clips, singing_spans

            clips = asr_clips(singing_spans(audio16k))
            log(f"  ASR: {len(clips)} clips of singing, {sum(b - a for a, b in clips):.0f} s")
            if not clips:
                return []
            kw["clip_timestamps"] = [x for c in clips for x in c]
        segs_iter, _ = asr.transcribe(
            np.ascontiguousarray(audio16k, dtype=np.float32), language=lang, beam_size=5, vad_filter=False,
            condition_on_previous_text=False,  # a sung repeat must not be "corrected" into the previous text
            initial_prompt=prompt, word_timestamps=True, **kw)
        segs = []
        for sg in segs_iter:
            text = (sg.text or "").strip()
            if not text:
                continue
            words = [{"word": w.word, "start": float(w.start), "end": float(w.end)} for w in (sg.words or [])]
            segs.append({"start": float(sg.start), "end": float(sg.end), "text": text, "words": words,
                         "no_speech_prob": float(sg.no_speech_prob), "avg_logprob": float(sg.avg_logprob),
                         "compression_ratio": float(sg.compression_ratio)})
    finally:
        del asr
        try:
            import gc

            import torch

            gc.collect()
            torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass
    return segs


def _run_asr_whisperx(audio16k, lang, device, model_name, prompt, log):
    import whisperx

    compute = "float16" if device == "cuda" else "int8"
    opts = {"initial_prompt": prompt} if prompt else None
    log(f"  ASR: whisperx {model_name} ({device})")
    try:
        asr = whisperx.load_model(model_name, device, compute_type=compute, language=lang, asr_options=opts,
                                  vad_method="silero")
    except TypeError:  # older whisperx without vad_method
        asr = whisperx.load_model(model_name, device, compute_type=compute, language=lang, asr_options=opts)
    res = asr.transcribe(audio16k, batch_size=8, language=lang)
    segs = [{"start": float(s["start"]), "end": float(s["end"]), "text": s["text"].strip(), "words": []}
            for s in res.get("segments", []) if s.get("text", "").strip()]
    del asr
    return segs


def asr_token_times(segs, model: AlignModel, logp, lang):
    """Align each ASR segment's own text inside its window -> [(unit_norm, time)]."""
    out = []
    T = logp.shape[0]
    for sg in segs:
        ms = list(UNIT_RE.finditer(sg["text"]))
        units = [m.group(0) for m in ms]
        if not units:
            continue
        a = max(0, int((sg["start"] - 0.5) / FRAME))
        b = min(T, int((sg["end"] + 0.5) / FRAME))
        seq, owner = _build_sequence(model, units, lang, word_breaks(sg["text"], [m.span() for m in ms]))
        res = ctc_viterbi(logp[a:b], seq, model.blank)
        if res is None:  # fall back to linear spread
            for i, u in enumerate(units):
                out.append((norm_unit(u, lang), sg["start"] + (sg["end"] - sg["start"]) * i / len(units)))
            continue
        for (f0, _, _), u in zip(_token_spans(res, owner, len(units)), units):
            out.append((norm_unit(u, lang), (a + f0) * FRAME))
    return out


def dp_match(lyr, asr, gap=-0.6):
    """Needleman-Wunsch over unit strings. Returns {lyric_index: asr_index} for positive matches."""
    n, m = len(lyr), len(asr)
    if n == 0 or m == 0:
        return {}
    keys = {k: i for i, k in enumerate(set(lyr) | set(asr))}
    li = np.array([keys[x] for x in lyr])
    ai = np.array([keys[x] for x in asr])
    sim = np.where(li[:, None] == ai[None, :], 2.0, np.nan)
    uniq_l, uniq_a = sorted(set(lyr)), sorted(set(asr))
    simtab = {(a, b): unit_similarity(a, b) for a in uniq_l for b in uniq_a if a != b}
    for i in range(n):
        row = sim[i]
        for j in np.flatnonzero(np.isnan(row)):
            row[j] = simtab[(lyr[i], asr[j])]
    H = np.zeros((n + 1, m + 1))
    H[1:, 0] = gap * np.arange(1, n + 1)
    H[0, 1:] = gap * np.arange(1, m + 1)
    P = np.zeros((n + 1, m + 1), np.int8)
    for i in range(1, n + 1):
        Hi, Hp, si = H[i], H[i - 1], sim[i - 1]
        diag = Hp[:-1] + si
        up = Hp[1:] + gap
        for j in range(1, m + 1):
            d, u, l = diag[j - 1], up[j - 1], Hi[j - 1] + gap
            if d >= u and d >= l:
                Hi[j], P[i, j] = d, 0
            elif u >= l:
                Hi[j], P[i, j] = u, 1
            else:
                Hi[j], P[i, j] = l, 2
    i, j, match = n, m, {}
    while i > 0 and j > 0:
        if P[i, j] == 0:
            if sim[i - 1, j - 1] > 0:
                match[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif P[i, j] == 1:
            i -= 1
        else:
            j -= 1
    return match


def _token_ranks(logp, seq, res, owner, n_tokens, blank):
    """Median (over a token's labels) of the best rank of the label among non-blank labels
    within +-2 frames of its aligned position."""
    nb = np.ones(logp.shape[1], bool)
    nb[blank] = False
    per = [[] for _ in range(n_tokens)]
    T = logp.shape[0]
    for (f0, f1, _), lab, k in zip(res, seq, owner):
        if k < 0 or lab < 0:
            continue
        a, b = max(0, f0 - 2), min(T, f1 + 3)
        win = logp[a:b]
        r = (win[:, nb] > win[:, lab:lab + 1]).sum(1).min()
        per[k].append(int(r))
    big = float(logp.shape[1])
    return np.array([float(np.median(p)) if p else big for p in per])


def _repair_outliers(starts, ends, line_of, units, nlines, pinned=None):
    """Fix two CTC pathologies in place; returns a mask of re-timed tokens.

    1. head/tail tokens of a line flung far away (huge gap vs. the line's median gap) - unless a token of the
       part that would move is pinned (Whisper heard it there, align_lyrics anchors): then the gap is a held
       note, not a stray part (跟随你的脚……步: the head moved 5 s late onto the tail)
    2. repeated identical characters (e.g. 輕輕, 啦啦) collapsed onto one emission spike
    """
    rep = np.zeros(len(starts), bool)
    if pinned is None:
        pinned = np.zeros(len(starts), bool)
    for li in range(nlines):
        idx = np.flatnonzero(line_of == li)
        n = len(idx)
        if n < 3:
            continue
        gaps = np.diff(starts[idx])
        med = max(0.15, float(np.median(gaps)))
        g = int(np.argmax(gaps))
        if gaps[g] > max(2.5, 5 * med):
            if pinned[idx[g + 1:]].any() if n - g - 1 <= g + 1 else pinned[idx[:g + 1]].any():
                pass  # the part that would move is where Whisper heard it: a held note, not a stray part
            elif n - g - 1 <= g + 1:  # tail is the stray part -> extrapolate forward
                for q in range(g + 1, n):
                    starts[idx[q]] = starts[idx[q - 1]] + med
                    ends[idx[q]] = starts[idx[q]] + 0.9 * med
                    rep[idx[q]] = True
            else:  # head is stray -> extrapolate backward
                for q in range(g, -1, -1):
                    starts[idx[q]] = starts[idx[q + 1]] - med
                    ends[idx[q]] = starts[idx[q]] + 0.9 * med
                    rep[idx[q]] = True
        for q in range(1, n - 1):
            a, b, c = idx[q - 1], idx[q], idx[q + 1]
            if (units[a] == units[b] and starts[c] - starts[a] > 0.3
                    and starts[b] - starts[a] < 0.3 * (starts[c] - starts[b])):
                starts[b] = 0.5 * (starts[a] + starts[c])
                ends[a] = min(ends[a], starts[b])
                rep[b] = True
    return rep


# ------------------------------------------------------------------ main entry
ANCHOR_BEFORE = 1.0  # a unit Whisper heard over [a, b] is placed in [a - ANCHOR_BEFORE, b + ANCHOR_AFTER] (Whisper's
ANCHOR_AFTER = 2.0   # word times run ~0.3-0.8 s early on singing); the relaxed pass triples both, the last drops them


def align_lyrics(lines, vocals_path, duration, lang="auto", device="cpu", asr_model="large-v3",
                 use_asr=True, asr_prompt=False, min_conf=0.25, window_pad=2.5, work_dir=None,
                 windows=None, anchors=None, log=print):
    """lines: parse_lyrics() output. windows: optional list, one entry per line, (start, end) seconds where
    the line was heard (lyrics_prep.arrange_lyrics) or None; given, it replaces the ASR text matching as the
    rough line estimate (still padded by window_pad and checked for monotonicity); None lines get the gap
    between their anchored neighbours. anchors: optional list, one entry per line, [(unit index, start, end)] of
    the units Whisper heard (lyrics_prep._anchors) or None: those units stay near that span (ANCHOR_*)."""
    from .audio import load_audio

    if lang == "auto":
        lang = detect_language(lines)
    log(f"  lyrics language: {lang}")
    if not lines:
        return [], lang
    audio, _ = load_audio(vocals_path, sr=16000, mono=True)
    model = AlignModel(lang, device, log=log)
    logp = model.emissions(audio, log=log)
    T = logp.shape[0]

    flat = []  # (line_idx, token_idx_in_line, display, unit)
    for li, l in enumerate(lines):
        for ti, (disp, unit) in enumerate(l["tokens"]):
            flat.append((li, ti, disp, unit))
    units = [u for _, _, _, u in flat]
    line_of = np.array([f[0] for f in flat])
    breaks = token_breaks(flat)
    nlines = len(lines)

    # ---- rough line windows from ASR
    win = [(0.0, duration)] * nlines
    anchored = [False] * nlines
    if windows is not None and len(windows) != nlines:
        log(f"  WARNING: {len(windows)} windows for {nlines} lines; ignoring them")
        windows = None
    if windows is None or anchors is None or len(anchors) != nlines:
        anchors = None
    tok_anchor = np.full(len(flat), np.nan)  # where Whisper heard a token: [tok_anchor, tok_anchor_end]
    tok_anchor_end = np.full(len(flat), np.nan)
    if anchors is not None:
        first_tok = {}
        for k, (li, ti, _, _) in enumerate(flat):
            first_tok.setdefault(li, k)
        for li, an in enumerate(anchors):
            for ui, t0, t1 in an or []:
                k = first_tok.get(li, -1) + int(ui)
                if 0 <= k < len(flat) and flat[k][0] == li:
                    tok_anchor[k], tok_anchor_end[k] = float(t0), max(float(t0), float(t1))
    if windows is not None or use_asr:
        try:
            if windows is not None:
                est = [(float(w[0]), max(float(w[1]), float(w[0]) + 0.3)) if w else None for w in windows]
                log(f"  line windows from the lyrics arrangement: {sum(e is not None for e in est)}/{nlines}")
            else:
                prompt = "".join(l["line"] for l in lines)[:200] if asr_prompt else None
                from .lyrics_prep import asr_hotwords, cached_asr, clean_segments

                hot = asr_hotwords([l["line"] for l in lines])
                if work_dir is not None and not prompt:
                    segs = cached_asr(vocals_path, work_dir, lang, device, asr_model, hotwords=hot, log=log)
                else:
                    segs = run_asr(audio, lang, device, asr_model, prompt=prompt, hotwords=hot, log=log)
                n_raw = len(segs)
                segs = clean_segments(segs, lang)
                log(f"  ASR: {len(segs)} segments (used for rough positions only"
                    + (f"; {n_raw - len(segs)} dropped as hallucination / smear)" if n_raw > len(segs) else ")"))
                asr_units = asr_token_times(segs, model, logp, lang)
                match = dp_match([norm_unit(u, lang) for u in units], [u for u, _ in asr_units])
                est = [None] * nlines
                for li in range(nlines):
                    idx = np.flatnonzero(line_of == li)
                    hits = [(k, asr_units[match[k]][1]) for k in idx if k in match]
                    if len(hits) >= max(1, math.ceil(0.25 * len(idx))):
                        t_first = hits[0][1] - (hits[0][0] - idx[0]) * 0.35
                        t_last = hits[-1][1] + (idx[-1] - hits[-1][0]) * 0.35 + 0.5
                        est[li] = (t_first, max(t_last, t_first + 0.3))
            # discard non-monotonic anchors
            last_start = -1e9
            for li in range(nlines):
                if est[li] is not None:
                    if est[li][0] < last_start - 1.0:
                        est[li] = None
                    else:
                        last_start = est[li][0]
            for li in range(nlines):
                if est[li] is not None:
                    win[li] = (est[li][0] - window_pad, est[li][1] + window_pad)
                    anchored[li] = True
            for li in range(nlines):
                if not anchored[li]:
                    prev = max([est[k][0] for k in range(li) if est[k]], default=0.0)
                    nxt = min([est[k][1] for k in range(li + 1, nlines) if est[k]], default=duration)
                    win[li] = (prev, nxt)
            log(f"  anchored {sum(anchored)}/{nlines} lines from ASR")
        except Exception as e:  # noqa: BLE001
            log(f"  ASR unavailable ({type(e).__name__}: {str(e)[:200]}); global alignment only")

    wild = [model.unit_ids(u, lang) == [-1] for u in units]
    k_rank = max(1.0, 20.0 * logp.shape[1] / 3500.0)  # vocabulary-size scaling
    n_tok = len(units)

    def align_pass(active_lines):
        """Constrained global CTC alignment of the tokens of active_lines only."""
        toks = [k for k in range(n_tok) if line_of[k] in active_lines]
        seq, own = _build_sequence(model, [units[k] for k in toks], lang, [breaks[k] for k in toks])
        res = None
        for pad_mult in (1, 3, None):
            if pad_mult is None:
                lo = hi = None
            else:
                extra = (pad_mult - 1) * window_pad
                lo = np.array([max(0, int((win[line_of[toks[o]]][0] - extra) / FRAME)) if o >= 0 else 0
                               for o in own])
                hi = np.array([min(T - 1, int((win[line_of[toks[o]]][1] + extra) / FRAME))
                               if o >= 0 else T - 1 for o in own])
                for q, o in enumerate(own):  # units Whisper heard stay near their time
                    t = tok_anchor[toks[o]] if o >= 0 else np.nan
                    if not np.isnan(t):
                        a = max(lo[q], int((t - pad_mult * ANCHOR_BEFORE) / FRAME))
                        b = min(hi[q], int((tok_anchor_end[toks[o]] + pad_mult * ANCHOR_AFTER) / FRAME))
                        if a < b:
                            lo[q], hi[q] = a, b
            res = ctc_viterbi(logp, seq, model.blank, lo, hi)
            if res is not None:
                break
            log("  constrained alignment infeasible, relaxing windows")
        if res is None:
            raise RuntimeError("forced alignment failed (audio shorter than lyrics?)")
        spans = _token_spans(res, own, len(toks))
        rk = _token_ranks(logp, seq, res, own, len(toks), model.blank)
        return toks, spans, rk

    def line_conf_of(rank_arr, li):
        good = [rank_arr[k] for k in np.flatnonzero(line_of == li) if not wild[k]]
        # Rank-based confidence: where the lyric character ranks among all labels at its
        # CTC spike. Absolute posteriors vary wildly with voice / singing style; the rank
        # does not (correct text: median rank ~0-30, wrong text: ~100-3000 for zh).
        return float(1.0 / (1.0 + np.median(good) / k_rank)) if good else 0.0

    starts = np.zeros(n_tok)
    ends = np.zeros(n_tok)
    rank = np.full(n_tok, float(logp.shape[1]))
    active_lines = set(range(nlines))
    low = [False] * nlines
    line_conf = [0.0] * nlines
    for attempt in range(2):
        toks, spans, rk = align_pass(active_lines)
        for j, k in enumerate(toks):
            starts[k] = spans[j][0] * FRAME
            ends[k] = (spans[j][1] + 1) * FRAME
            rank[k] = rk[j]
        newly_low = []
        for li in sorted(active_lines):
            idx = np.flatnonzero(line_of == li)
            line_conf[li] = line_conf_of(rank, li)
            # a sung syllable / word rarely averages over 1.5 s: a 5-character line spread over 17 s was
            # stretched across an interlude or an unlisted passage, not aligned
            implausible = ends[idx[-1]] - starts[idx[0]] > 2.0 * len(idx) + 3.0
            if line_conf[li] < min_conf or implausible:
                newly_low.append(li)
        if not newly_low or len(newly_low) == len(active_lines):
            break
        for li in newly_low:
            low[li] = True
        active_lines -= set(newly_low)
        # unsung / misaligned lines may have stolen audio from their neighbours:
        # re-align without them, then interpolate them into the remaining gaps
        log(f"  re-aligning without {len(newly_low)} low-confidence line(s)")
    force_uncertain = False
    if not active_lines or (len(newly_low) == len(active_lines) and attempt == 0):
        log("  WARNING: every line is low-confidence; keeping raw alignment (flagged uncertain)")
        force_uncertain = True
        low = [False] * nlines
    score = 1.0 / (1.0 + rank / k_rank)  # 1 = target is the top label at its spike

    # a token Whisper heard within its anchor window is where it was sung: never re-timed as a stray part
    pinned = (~np.isnan(tok_anchor) & (starts >= np.nan_to_num(tok_anchor) - ANCHOR_BEFORE)
              & (starts <= np.nan_to_num(tok_anchor_end) + ANCHOR_AFTER))
    repaired = _repair_outliers(starts, ends, line_of, units, nlines, pinned)
    for li in range(nlines):
        if low[li]:
            repaired[line_of == li] = False
    if repaired.any():
        log(f"  timing outliers repaired: {int(repaired.sum())} tokens")

    # ---- interpolate low-confidence lines between their confident neighbours
    li = 0
    while li < nlines:
        if not low[li]:
            li += 1
            continue
        lj = li
        while lj < nlines and low[lj]:
            lj += 1
        idx = np.flatnonzero((line_of >= li) & (line_of < lj))
        pe = ends[np.flatnonzero(line_of == li - 1)[-1]] if li > 0 else 0.0
        ns = starts[np.flatnonzero(line_of == lj)[0]] if lj < nlines else duration
        avail = max(0.2, ns - pe - 0.4)
        n = len(idx)
        step = min(avail / n, 0.6)
        block = step * n
        hint = 0.5 * (pe + ns) - 0.5 * block  # centre the block in the gap
        t0 = max(pe + 0.2, min(hint, ns - 0.2 - block))
        for q, k in enumerate(idx):
            starts[k] = t0 + q * step
            ends[k] = starts[k] + step * 0.95
        li = lj
    log(f"  low-confidence lines interpolated: {sum(low)}")

    # ---- end times: extend through vocal activity; continuous wipe inside a line
    hop = 160
    fr = audio[: len(audio) // hop * hop].reshape(-1, hop)
    rms = np.sqrt((fr ** 2).mean(1) + 1e-12)
    active = rms > 0.12 * np.percentile(rms, 95)
    for k in range(n_tok):
        if low[line_of[k]]:
            continue
        nxt = starts[k + 1] if k + 1 < n_tok else duration
        same_line = k + 1 < n_tok and line_of[k + 1] == line_of[k]
        cap = min(nxt, ends[k] + 2.5)
        j = int(ends[k] / 0.01)
        while j < len(active) and j * 0.01 < cap and active[j]:
            j += 1
        e = max(ends[k], min(cap, j * 0.01))
        if same_line and nxt - e < 1.0:  # continuous karaoke wipe unless a real rest
            e = nxt
        ends[k] = max(starts[k] + 0.05, min(e, nxt) if same_line else e)

    out_lines = []
    for li, l in enumerate(lines):
        idx = np.flatnonzero(line_of == li)
        words = []
        for k in idx:
            unc = bool(low[li] or wild[k] or repaired[k] or force_uncertain)
            words.append({"text": flat[k][2], "start": round(float(starts[k]), 3),
                          "end": round(float(ends[k]), 3), "uncertain": unc,
                          "score": float(f"{score[k]:.3g}")})
        out_lines.append({"line": l["line"], "section": l["section"],
                          "uncertain": bool(low[li] or force_uncertain),
                          "confidence": float(f"{line_conf[li]:.3g}"), "words": words})
    return out_lines, lang
