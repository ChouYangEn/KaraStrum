"""Singing activity on a vocal stem and the Whisper clips built from it (karastrum.vocal_activity), and the
transcript filter that must not throw away a repeated tag (lyrics_prep.clean_segments). Synthetic audio, no
models, about a second.

    python tests/vocal_activity_unit.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from karastrum import vocal_activity as V  # noqa: E402
from karastrum.lyrics_prep import clean_segments  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        fails.append(name)


SR = 16000
rng = np.random.default_rng(0)


def stem(parts, bleed_db=-60.0):
    """parts: [(seconds, level dB or None for silence)] -> a vocal-stem-like signal: sung parts are a vibrato
    tone at that level, silent parts carry separation bleed (noise) bleed_db below full scale."""
    out = []
    for sec, db in parts:
        n = int(sec * SR)
        t = np.arange(n) / SR
        bleed = rng.standard_normal(n) * 10 ** (bleed_db / 20)
        if db is None:
            out.append(bleed)
        else:
            f = 220 * (1 + 0.01 * np.sin(2 * np.pi * 5 * t))
            out.append(10 ** (db / 20) * np.sin(2 * np.pi * np.cumsum(f) / SR) + bleed)
    return np.concatenate(out).astype(np.float32)


# ---- spans: intro silence, two phrases with a breath, an interlude, a quieter phrase (soft singing counts)
a = stem([(5, None), (4, -12), (0.3, None), (3, -14), (20, None), (6, -30), (4, None)])
sp = V.singing_spans(a)
check("spans: two sung passages (the 0.3 s breath does not split a phrase, the interlude does)", len(sp) == 2,
      repr(sp))
check("spans: start of the first phrase ~5 s (padded)", sp and abs(sp[0][0] - (5 - V.PAD_S)) < 0.1, repr(sp))
check("spans: the soft phrase (18 dB quieter) is singing too", len(sp) == 2 and abs(sp[1][0] - (32.3 - V.PAD_S)) < 0.15,
      repr(sp))
check("spans: no span in the intro or the interlude", all(not (a0 < 4.5 or 12.6 < a0 < 32.0) for a0, _ in sp), repr(sp))
check("spans: a stem holding only bleed (-60 dBFS noise, the level of real stems between phrases) has no singing", V.singing_spans(stem([(10, None)])) == [],
      repr(V.singing_spans(stem([(10, None)]))[:3]))
check("spans: empty audio", V.singing_spans(np.zeros(0, np.float32)) == [])
blip = stem([(3, None), (0.1, -10), (3, None), (2, -12), (3, None)])
check("spans: a 0.1 s blip is not singing", len(V.singing_spans(blip)) == 1, repr(V.singing_spans(blip)))

# ---- clips
cl = V.asr_clips(sp)
check("clips: the interlude (> CLIP_GAP_S) separates clips", len(cl) == 2, repr(cl))
long = [(0.0, 70.0)]
cl = V.asr_clips(long)
check("clips: one 70 s span is cut into pieces of <= CLIP_MAX_S", all(b - x <= V.CLIP_MAX_S + 1e-9 for x, b in cl)
      and abs(cl[0][0]) < 1e-9 and abs(cl[-1][1] - 70.0) < 1e-9, repr(cl))
many = [(k * 5.0, k * 5.0 + 3.0) for k in range(20)]
cl = V.asr_clips(many)
check("clips: short phrases with short gaps are grouped, each clip <= CLIP_MAX_S",
      len(cl) < len(many) and all(b - x <= V.CLIP_MAX_S + 1e-9 for x, b in cl), repr(cl))
check("clips: every span is inside a clip", all(any(x <= s0 and e0 <= b for x, b in cl) for s0, e0 in many))

# ---- clean_segments keeps a tag sung over and over (Whisper's window compression ratio is high there)
tag = "你爱不失败 永不放弃 永远不会离开"
segs = [{"start": 300.0 + 7 * k, "end": 306.0 + 7 * k, "text": tag, "words": [], "no_speech_prob": 0.1,
         "avg_logprob": -0.3, "compression_ratio": 2.9} for k in range(5)]
check("clean: a repeated tag (window compression 2.9) is kept", len(clean_segments(segs, "zh")) == 5)
loop = [{"start": 10.0, "end": 30.0, "text": "哈利路亚" * 30, "words": [], "no_speech_prob": 0.1, "avg_logprob": -0.3,
         "compression_ratio": 1.0}]
check("clean: a segment looping on itself is dropped", clean_segments(loop, "zh") == [])
credit = [{"start": 0.0, "end": 2.0, "text": "詞曲 李宗盛", "words": []}, {"start": 5.0, "end": 8.0, "text": "作曲 李宗盛",
                                                                     "words": []}]
check("clean: credits Whisper writes over silence are dropped", clean_segments(credit, "zh") == [])

print()
print("ALL PASS" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
