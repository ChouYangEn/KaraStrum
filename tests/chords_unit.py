"""Unit tests for A3 chords: --chord-source stems | mix and --chord-complexity: no model, ~5 s.

    python tests/chords_unit.py [-v]

Synthetic harmonic tones written as stem files: the builtin backend must read the chord tones
from guitar + piano + other and the bass note from the bass stem when given stems, and only the
mix otherwise; other backends always get the mix. analyze.py: the chords.json cache key holds
the source and --chord-complexity, and --chord-source stems falls back to the mix without usable
htdemucs_6s stems. --chord-complexity simple vs full on synthetic note activations: short blips,
weak 7ths and weak slash basses are smoothed away only in simple, the local key follows a
modulation, and a bar is split only when each half's chord holds its half. Chord confidence (builtin):
segments carry (conf, runner-up), a near tie between two chord families is below chords.CHORD_LOW, inversions
are one chord, a half bar's conf = share covered x time-weighted segment conf, a whole-bar chord keeps the
smaller half, alt only below the threshold, the chords never change; an uploaded timeline keeps good conf /
alt and drops bad ones. analyze.py: one chords cache per source (chords.json / chords.stems.json),
--strum-analysis defaults to off.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import analyze  # noqa: E402
from karastrum import chords as C  # noqa: E402
from karastrum import separate as SEP  # noqa: E402
from karastrum.audio import save_wav  # noqa: E402

VERBOSE = "-v" in sys.argv
SR = 22050
fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and (VERBOSE or not cond) else ""))
    if not cond:
        fails.append(name)


def tone(midi, dur, amp=0.2):
    """A plucked harmonic tone (6 partials, decay 0.7 per partial) of dur seconds."""
    t = np.arange(int(dur * SR)) / SR
    f0 = 440.0 * 2 ** ((midi - 69) / 12)
    y = sum(0.7 ** (h - 1) * np.sin(2 * np.pi * h * f0 * t) for h in range(1, 7) if h * f0 < SR / 2)
    return (amp * y * np.exp(-t / 1.5)).astype(np.float32)


def track(*parts, dur=3.0):
    """parts: one list of midi notes per dur-second slot (empty = silence)."""
    return np.concatenate([sum((tone(m, dur) for m in notes), np.zeros(int(dur * SR), np.float32))
                           for notes in parts])


def write(d: Path, name, y):
    p = d / f"{name}.wav"
    save_wav(p, y, SR)
    return p


def majority(segs, a, b):
    acc = defaultdict(float)
    for s, e, lab, *_ in segs:
        acc[lab] += max(0.0, min(e, b) - max(s, a))
    return max(acc.items(), key=lambda kv: kv[1])[0] if acc else None


def labels(segs, n_slots, dur=3.0):
    return [majority(segs, i * dur + 0.5, (i + 1) * dur - 0.5) for i in range(n_slots)]


C4, E4, G4, A3, B3, D4, C2, E2, A1, G2 = 60, 64, 67, 57, 59, 62, 36, 40, 33, 43
with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    silent = np.zeros(int(6 * SR), np.float32)
    mix = write(d, "no_vocals", track([G2, 55, B3, D4], [G2, 55, B3, D4]))  # G major all along
    stems = {"guitar": write(d, "guitar", track([C4, E4, G4], [A3, C4, E4])),
             "piano": write(d, "piano", silent), "other": write(d, "other", silent),
             "bass": write(d, "bass", track([C2], [A1]))}

    # ---- builtin: stems vs mix
    segs, name = C.detect_chords(mix, 6.0, "builtin", log=lambda *_: None)
    check("mix: builtin reads no_vocals", labels(segs, 2) == ["G", "G"], str(labels(segs, 2)))
    segs, name = C.detect_chords(mix, 6.0, "builtin", log=lambda *_: None, stems=stems)
    check("stems: chords from the stems, not the mix", name == "builtin" and labels(segs, 2) == ["C", "Am"],
          str(labels(segs, 2)))

    # chord tones split over guitar / piano / other are summed
    split = {"guitar": write(d, "g2", track([C4], [A3])), "piano": write(d, "p2", track([E4], [C4])),
             "other": write(d, "o2", track([G4], [E4])), "bass": stems["bass"]}
    segs, _ = C.detect_chords(mix, 6.0, "builtin", log=lambda *_: None, stems=split)
    check("stems: guitar + piano + other summed", labels(segs, 2) == ["C", "Am"], str(labels(segs, 2)))

    # the bass note comes from the bass stem: C triad over an E bass -> C/E, over C -> C
    slash = dict(stems, guitar=write(d, "g3", track([C4, E4, G4], [C4, E4, G4])),
                 bass=write(d, "b3", track([E2], [C2])))
    segs, _ = C.detect_chords(mix, 6.0, "builtin", log=lambda *_: None, stems=slash)
    check("stems: bass stem decides the slash bass", labels(segs, 2) == ["C/E", "C"], str(labels(segs, 2)))

    # other backends take one file: they get the mix even when stems are given
    got = []
    orig = C.BACKENDS["chordino"]
    C.BACKENDS["chordino"] = lambda path, duration, log: got.append(Path(path)) or [(0.0, 6.0, "D")]
    try:
        segs, name = C.detect_chords(mix, 6.0, "chordino", log=lambda *_: None, stems=stems)
    finally:
        C.BACKENDS["chordino"] = orig
    check("non-builtin backend reads the mix", name == "chordino" and got == [mix], str(got))

    # ---- analyze.py: cache key and fallbacks
    args = argparse.Namespace(chord_backend="auto", strum_analysis="on", shifts=1, force=False)
    k_mix, k_st = analyze.chord_key(args, None), analyze.chord_key(args, stems)
    check("cache key: mix key = backend + code + complexity", k_mix == "auto" + analyze._code("chords") + "|simple", k_mix)
    check("cache key: stems key differs", k_st != k_mix, k_st)
    k_full = analyze.chord_key(argparse.Namespace(**dict(vars(args), chord_complexity="full")), None)
    check("cache key: --chord-complexity full differs", k_full not in (k_mix, k_st), k_full)
    cj = d / "chords.json"
    analyze._save(cj, {"segments": [[0, 6, "C"]], "backend": "builtin"}, key=k_mix)
    check("cache: mix chords not reused for stems", analyze._cache(cj, [mix], key=k_st) is None)
    check("cache: mix chords reused for mix", analyze._cache(cj, [mix], key=k_mix) is not None)

    def fake_sep(present=True, fail=False):
        def f(audio, out_dir, **kw):
            if fail:
                raise RuntimeError("CUDA out of memory")
            paths = {s: d / f"{s}.wav" for s in SEP.STEMS_6S}
            return paths, {"guitar": {"present": present, "presence": 0.9 if present else 0.0}}
        return f

    orig = SEP.separate_stems
    try:
        off = argparse.Namespace(**dict(vars(args), strum_analysis="off"))
        SEP.separate_stems = fake_sep(fail=True)  # must not even be called
        check("fallback: --strum-analysis off", analyze.chord_stems(d, d, "cpu", off) == (None, "strum_analysis_off"))
        check("fallback: separation error", analyze.chord_stems(d, d, "cpu", argparse.Namespace(**vars(args))) == (None, "error"))
        # offline with htdemucs_6s not downloaded, every try waits ~37 s for the download: A5 reuses
        # A3's failure (same log line, same strum_analysis) instead of trying a second time
        calls = []

        def offline(audio, out_dir, **kw):
            calls.append(out_dir)
            raise OSError("<urlopen error [Errno 11001] getaddrinfo failed>")

        SEP.separate_stems = offline
        bars = [{"index": 0, "start": 0.0, "end": 2.0, "beats": [0.0, 0.5, 1.0, 1.5]}]
        secs = [{"name": "Verse", "start": 0.0, "end": 2.0}]
        lines = []
        log0, analyze.log = analyze.log, lines.append
        try:
            a3 = argparse.Namespace(**dict(vars(args), strum="D-DU-UDU"))
            first = analyze.chord_stems(d, d, "cpu", a3)
            meta, pats, res = analyze.strum_analysis(d, d, "cpu", a3, bars, 4, secs)
            check("offline: A3 + A5 try the htdemucs_6s separation once", first == (None, "error") and len(calls) == 1, len(calls))
            check("offline: A5 still reports the failure (strum_analysis error, default pattern, its log line)",
                  meta["source"] == "none" and meta["reason"] == "error" and meta["error"] == "OSError" and res is None
                  and [p.source for p in pats] == ["preset"] and pats[0].pattern == "D-DU-UDU"
                  and any(x.startswith("  strum analysis failed: OSError: <urlopen error") for x in lines), (meta, lines))
            calls.clear()
            a5 = argparse.Namespace(**dict(vars(args), strum="D-DU-UDU"))  # --chord-source mix: A3 did not try
            meta, _, _ = analyze.strum_analysis(d, d, "cpu", a5, bars, 4, secs)
            check("offline, A3 did not separate (--chord-source mix): A5 tries itself", len(calls) == 1 and meta["reason"] == "error")
        finally:
            analyze.log = log0
        SEP.separate_stems = fake_sep(present=False)
        check("fallback: no usable guitar", analyze.chord_stems(d, d, "cpu", args) == (None, "no_guitar"))
        SEP.separate_stems = fake_sep(present=True)
        a2 = argparse.Namespace(**vars(args))
        st, why = analyze.chord_stems(d, d, "cpu", a2)
        check("stems: the four chord stems", why is None and sorted(st) == sorted(C.CHORD_STEMS), str(st))
        check("stems: A5 will not separate again", getattr(a2, "stems6_fresh", False))
    finally:
        SEP.separate_stems = orig

# ---- --chord-complexity simple vs full on synthetic note activations (no audio, no model)
def act(slots, frames=20):
    """(notes 24..95, H) for slots of (treble midi notes, bass midi), `frames` frames each
    (~93 ms per frame at the builtin hop)."""
    notes = np.arange(24, 96)
    H = np.zeros((len(notes), frames * len(slots)))
    for i, (tre, bass) in enumerate(slots):
        for m in list(tre) + [bass]:
            H[m - 24, i * frames:(i + 1) * frames] = 1.0
    return notes, H


def rec(notes, H, cx):
    return [lab for _, _, lab, *_ in C._recognise(notes, H, H, 22050, 2048, H.shape[1] * 2048 / 22050, complexity=cx)]


D_, G_, A_, Bm_ = ([62, 66, 69], 38), ([67, 71, 74], 43), ([69, 73, 76], 45), ([71, 74, 78], 47)
for cx in ("full", "simple"):
    got = rec(*act([D_, G_, A_, Bm_] * 4), cx)
    check(f"{cx}: clean I-IV-V-vi progression read exactly", got == ["D", "G", "A", "Bm"] * 4, " ".join(got))
# 3-frame (~0.3 s) blips of another chord inside a held D: full follows them, simple holds D
blips = ([D_] * 8 + [([68, 71, 75], 44)] * 3 + [D_] * 9) * 16
labs = {cx: rec(*act(blips, frames=1), cx) for cx in ("full", "simple")}
check("simple: no sub-beat chord for short blips", labs["simple"] == ["D"] and len(labs["full"]) > 1,
      str({k: v[:5] for k, v in labs.items()}))
# a weak maj7 (C# at 0.6 of the triad, like the 3rd harmonic of F#): full says Dmaj7, simple D;
# a full-strength maj7 stays Dmaj7
labs = {}
for amp in (0.6, 1.0):
    notes, H = act([D_] * 8)
    H[73 - 24] += amp
    labs[amp] = {cx: rec(notes, H, cx) for cx in ("full", "simple")}
check("simple: weak maj7 -> triad, clear maj7 kept", labs == {0.6: {"full": ["Dmaj7"], "simple": ["D"]},
                                                         1.0: {"full": ["Dmaj7"], "simple": ["Dmaj7"]}}, str(labs))
# A in the bass but the root D half as strong: full says D/A, simple needs a clearer bass
notes, H = act([([62, 66, 69], 45)] * 8)
H[38 - 24] += 0.37
labs = {cx: rec(notes, H, cx) for cx in ("full", "simple")}
check("simple: 2nd-inversion slash needs a clear bass", labs == {"full": ["D/A"], "simple": ["D"]}, str(labs))
# the local key follows a modulation: D major for 60 s, then F major (40 s window)
F_, Bb_, C_, Dm_ = ([65, 69, 72], 41), ([70, 74, 77], 46), ([72, 76, 79], 48), ([62, 65, 69], 38)
w = np.zeros((1280, 12))
for i, (tre, _) in enumerate([D_, G_, A_, Bm_] * 8 + [F_, Bb_, C_, Dm_] * 8):
    for m in tre:
        w[i * 20:(i + 1) * 20, m % 12] += 1
tonic, minor = C.local_keys(w, 430)
got = (int(tonic[300]), bool(minor[300]), int(tonic[1000]), bool(minor[1000]))
check("local key: D before, F after the modulation", got == (2, False, 5, False), str(got))
# snapping: a bar is split only when each half's chord clearly holds its half
bar = [{"beats": [0.0, 1.0, 2.0, 3.0], "end": 4.0}]
C.snap_to_bars([(0.0, 2.0, "D"), (2.0, 4.0, "G")], bar, complexity="simple")
check("snap simple: clean half-bar change kept", [c["chord"] for c in bar[0]["chord_changes"]] == ["D", "G"],
      str(bar[0]["chord_changes"]))
segs = [(0.0, 2.0, "D"), (2.0, 2.8, "G"), (2.8, 3.4, "A"), (3.4, 4.0, "Bm")]  # G: 40 % of its half < split_cover
C.snap_to_bars(segs, bar, complexity="full")
full_ch = [c["chord"] for c in bar[0]["chord_changes"]]
C.snap_to_bars(segs, bar, complexity="simple")
check("snap simple: a half held by a plurality only -> one chord for the bar",
      full_ch == ["D", "G"] and [c["chord"] for c in bar[0]["chord_changes"]] == ["D"],
      str((full_ch, bar[0]["chord_changes"])))

# ---- chord confidence (builtin): never changes a chord; margin -> segment conf; coverage x conf per half bar
for cx in ("full", "simple"):
    notes, H = act([D_, G_, A_, Bm_] * 4)
    segs5 = C._recognise(notes, H, H, 22050, 2048, H.shape[1] * 2048 / 22050, complexity=cx)
    check(f"{cx}: builtin segments carry (conf 0..1, runner-up)", all(len(s) == 5 and 0 <= s[3] <= 1 and isinstance(s[4], str)
                                                                     for s in segs5), str(segs5[:2]))
    check(f"{cx}: a clean progression is certain", min(s[3] for s in segs5) >= C.CHORD_LOW, str([s[3] for s in segs5]))
# _segment_confidence on a hand-made score: C clearly ahead, then C barely ahead of Cm (one family each:
# C and C/E are both "C")
fam = np.array([0, 0, 12, 24])
score = np.zeros((4, 20))
score[0, :10], score[1, :10], score[2, :10] = 1.0, 0.95, 0.2  # C/E close behind C: same chord, no doubt
score[1, 10:], score[2, 10:] = 0.52, 0.5
score[3] = -0.3
got = C._segment_confidence(score, np.array([0] * 10 + [1] * 10), [(0, 10), (10, 20)], fam, ["C", "C/E", "Cm", "N"], "simple")
check("segment conf: a clear margin ~1, a near tie below CHORD_LOW with the rival as runner-up",
      got[0][0] > 0.99 and got[1][0] < C.CHORD_LOW and got[1][1] == "Cm", str(got))
check("segment conf: inversions are one chord (C/E is not C's rival)", got[0][1] == "Cm", str(got))
# snapping: conf per half bar = share covered x time-weighted segment conf, a whole-bar chord keeps the smaller
# half, alt only below CHORD_LOW; the chords are exactly those of the same segments without a confidence
bar8 = lambda: [{"beats": [0.0, 1.0, 2.0, 3.0], "end": 4.0}]  # noqa: E731
segs = [(0.0, 2.0, "D", 0.9, "Bm"), (2.0, 3.0, "G", 0.8, "Em"), (3.0, 3.4, "A", 0.5, "F#m"), (3.4, 4.0, "G", 0.6, "Em")]
for cx in ("full", "simple"):
    b5, b3 = bar8(), bar8()
    C.snap_to_bars(segs, b5, complexity=cx)
    C.snap_to_bars([s[:3] for s in segs], b3, complexity=cx)
    check(f"snap {cx}: chords identical with and without a confidence",
          [(c["at_beat"], c["chord"]) for c in b5[0]["chord_changes"]] == [(c["at_beat"], c["chord"]) for c in b3[0]["chord_changes"]]
          and all("conf" not in c for c in b3[0]["chord_changes"]), str((b5, b3)))
b = bar8()
C.snap_to_bars(segs, b, complexity="full")
# D holds its half at 0.9; G holds 1.6 s of 2 s: (1.0 * 0.8 + 0.6 * 0.6) / 2 = 0.58
check("snap: conf = share x time-weighted segment conf per half",
      b[0]["chord_changes"] == [{"at_beat": 0, "chord": "D", "conf": 0.9}, {"at_beat": 2, "chord": "G", "conf": 0.58}],
      str(b[0]["chord_changes"]))
b = bar8()
C.snap_to_bars([(0.0, 2.0, "D", 0.9, "Bm"), (2.0, 4.0, "D", 0.3, "Bm")], b, complexity="full")
check("snap: a whole-bar chord keeps the smaller half, alt below CHORD_LOW",
      b[0]["chord_changes"] == [{"at_beat": 0, "chord": "D", "conf": 0.3, "alt": "Bm"}], str(b[0]["chord_changes"]))
b = bar8()
C.snap_to_bars([(0.0, 2.0, "D", 0.9, "Bm"), (2.0, 2.8, "G", 0.9, "Em"), (2.8, 3.4, "Em", 0.9, "G"), (3.4, 4.0, "A", 0.9, "G")],
               b, complexity="simple")
check("snap simple: a bar left whole (weak split) -> the half it does not hold makes it 0, the other chord is alt",
      b[0]["chord_changes"] == [{"at_beat": 0, "chord": "D", "conf": 0.0, "alt": "G"}], str(b[0]["chord_changes"]))
check("normalize_segments: label and runner-up normalised, 3-tuples kept",
      C.normalize_segments([(0, 1, "Cmaj", 0.5, "Amin"), (1, 2, "C")]) == [(0, 1, "C", 0.5, "Am"), (1, 2, "C")],
      str(C.normalize_segments([(0, 1, "Cmaj", 0.5, "Amin"), (1, 2, "C")])))
# analyze.py: one cache file per source, so --strum-analysis off -> on -> off finds the mix chords again
with tempfile.TemporaryDirectory() as td:
    w = Path(td)
    check("chords cache: chords.json (no_vocals) and chords.stems.json (6s stems)",
          analyze.chord_cache(w, None) == w / "chords.json" and analyze.chord_cache(w, {"guitar": "g.wav"}) == w / "chords.stems.json")
# an uploaded timeline (exporters.validate_timeline): the confidence fields are optional, bad values dropped
from karastrum.exporters import validate_timeline  # noqa: E402

up = {"duration": 8.0, "lyrics": [], "analysis": {"chord_backend": "builtin", "chord_confidence": "yes"},
      "bars": [{"start": 0.0, "beats": [0.0, 1.0, 2.0, 3.0], "chord_changes": [
          {"at_beat": 0, "chord": "D", "conf": 0.8}, {"at_beat": 2, "chord": "G", "conf": 0.3, "alt": "F#m7/C#"}]},
               {"start": 4.0, "beats": [4.0, 5.0, 6.0, 7.0], "chord_changes": [
          {"at_beat": 0, "chord": "A", "conf": 1.5, "alt": "<b>x</b>"},
          {"at_beat": 2, "chord": "Bm", "conf": "low", "alt": 7}]}]}
orig = json.dumps(up)
v = validate_timeline(up)
check("validate_timeline: good conf / alt kept, bad ones (markup, out of range) dropped, chord_confidence must be 1",
      v["bars"][0] == up["bars"][0] and v["bars"][1]["chord_changes"] == [{"at_beat": 0, "chord": "A"}, {"at_beat": 2, "chord": "Bm"}]
      and "chord_confidence" not in v["analysis"] and json.dumps(up) == orig, json.dumps(v["bars"][1]))
m = re.search(r'"--strum-analysis", default="(\w+)"', (ROOT / "analyze.py").read_text(encoding="utf-8"))
check("analyze.py: --strum-analysis defaults to off", m is not None and m.group(1) == "off", m and m.group(0))

print(f"\n{len(fails)} failure(s)" if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
