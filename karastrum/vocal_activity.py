"""Where the separated vocal stem carries singing: an energy detector, and Whisper clips built from it.

Silero VAD (faster-whisper's vad_filter) is trained on speech: on separated singing (held vowels, vibrato,
choir) it scores most of a song below its threshold and the transcription never sees those passages - on 29
worship songs the default threshold left 19 % of the lyric lines unheard and 30 % of the sung occurrences
(docs/architecture.md). The vocal stem has no accompaniment left, so its energy alone tells singing from
silence: frames within REL_DB of the loud part of the stem are active; short gaps are closed, short blips
dropped. The active spans are grouped into clips of at most CLIP_MAX_S seconds (Whisper's window) that the
ASR decodes one by one; a long silence (an interlude) ends a clip so Whisper is not fed minutes of nothing.
"""
from __future__ import annotations

import numpy as np

HOP_S = 0.01         # frame hop of the energy curve
WIN_S = 0.03         # frame length
REL_DB = -32.0       # active: within this many dB of the stem's loud level (97th percentile of the frames)
ABS_FLOOR_DB = -50.0  # ... and above this level (dBFS): a stem holding only separation bleed has no singing (on
#                       29 songs the relative threshold lay at -41 .. -50 dBFS, no frame between it and this)
CLOSE_S = 0.6        # gaps shorter than this inside singing are closed (breaths, consonants)
MIN_SPAN_S = 0.25    # active blips shorter than this are dropped (bleed, clicks)
PAD_S = 0.2          # each span is widened by this on both sides
CLIP_MAX_S = 28.0    # a Whisper clip holds at most this much audio (the window is 30 s)
CLIP_GAP_S = 6.0     # a silence longer than this starts a new clip


def frame_db(audio16k: np.ndarray, sr: int = 16000) -> np.ndarray:
    """RMS level per frame in dB (HOP_S hop, WIN_S window)."""
    h, w = int(HOP_S * sr), int(WIN_S * sr)
    n = max(1, (len(audio16k) - w) // h + 1)
    out = np.empty(n)
    x = audio16k.astype(np.float64)
    for k in range(0, n, 4096):  # in blocks: a 10 min song has 60 000 frames
        idx = np.arange(w)[None, :] + h * np.arange(k, min(n, k + 4096))[:, None]
        fr = x[np.minimum(idx, len(x) - 1)]
        out[k:k + len(fr)] = 20 * np.log10(np.sqrt((fr ** 2).mean(1) + 1e-12) + 1e-9)
    return out


def singing_spans(audio16k: np.ndarray, sr: int = 16000) -> list[tuple[float, float]]:
    """[(start, end)] seconds where the vocal stem is active (see the module doc)."""
    if len(audio16k) == 0:
        return []
    db = frame_db(audio16k, sr)
    on = db > max(np.percentile(db, 97) + REL_DB, ABS_FLOOR_DB)
    spans, i, n = [], 0, len(on)
    while i < n:
        if not on[i]:
            i += 1
            continue
        j = i
        while j < n and on[j]:
            j += 1
        if spans and i * HOP_S - spans[-1][1] < CLOSE_S:
            spans[-1][1] = j * HOP_S
        else:
            spans.append([i * HOP_S, j * HOP_S])
        i = j
    dur = len(audio16k) / sr
    return [(max(0.0, a - PAD_S), min(dur, b + PAD_S)) for a, b in spans if b - a >= MIN_SPAN_S]


def asr_clips(spans) -> list[tuple[float, float]]:
    """Active spans -> Whisper clips: consecutive spans joined while the clip stays within CLIP_MAX_S and no
    silence inside it is longer than CLIP_GAP_S; a span longer than CLIP_MAX_S is cut into pieces."""
    out: list[list[float]] = []
    for a, b in spans:
        while b - a > CLIP_MAX_S:
            out.append([a, a + CLIP_MAX_S])
            a += CLIP_MAX_S
        if out and b - out[-1][0] <= CLIP_MAX_S and a - out[-1][1] <= CLIP_GAP_S:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [(float(a), float(b)) for a, b in out]
