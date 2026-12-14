"""Step A3: chord recognition on no_vocals.wav and snapping to the bar grid.

Backend priority (spec): Chordino (vamp) -> madmom CNN+CRF -> autochord -> builtin.
"builtin" is a pure numpy/librosa CQT-chroma + template + Viterbi recogniser so the
pipeline always works even where vamp / madmom cannot be installed (e.g. Windows without
a C compiler).

Chord source (analyze.py --chord-source): "stems" (default) = the htdemucs_6s stems of A5,
builtin only: treble chroma from guitar + piano + other (HARM_STEMS, no drums), bass chroma from
the bass stem (BASS_STEM); "mix" = no_vocals.wav (htdemucs, drums included), also the fallback
without usable stems. The other backends take one file and always read the mix.
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np

from .audio import load_audio
from .chordutil import QUALITIES, chord_name, normalize_label


def _segments_from_changes(changes, duration):
    """[(t, label), ...] change points -> [(start, end, label)]."""
    segs = []
    for i, (t, lab) in enumerate(changes):
        end = changes[i + 1][0] if i + 1 < len(changes) else duration
        if end > t:
            segs.append((float(t), float(end), lab))
    return segs


# ------------------------------------------------------------------ backends
def _chordino(path, duration, log):
    import vamp

    y, sr = load_audio(path, sr=44100)
    out = vamp.collect(y, sr, "nnls-chroma:chordino", output="simplechord")
    changes = []
    for f in out["list"]:
        ts = f["timestamp"]
        t = ts.to_float() if hasattr(ts, "to_float") else float(ts)
        changes.append((t, f.get("label", "N")))
    return _segments_from_changes(changes, duration)


def _madmom(path, duration, log):
    from madmom.features.chords import CNNChordFeatureProcessor, CRFChordRecognitionProcessor

    feats = CNNChordFeatureProcessor()(str(path))
    res = CRFChordRecognitionProcessor()(feats)
    return [(float(s), float(e), str(l)) for s, e, l in res]


def _autochord(path, duration, log):
    import autochord

    return [(float(s), float(e), str(l)) for s, e, l in autochord.recognize(str(path))]


HARM_DECAY = 0.7  # partial amplitude decay of the note templates (Chordino uses 0.7)
# log-prior per quality (added to the template cosine); slash chords get SLASH_PRIOR extra
QPRIOR = {"": 0.0, "m": 0.0, "7": 0.0, "maj7": -0.005, "m7": 0.0, "sus4": -0.10, "sus2": -0.11}  # tuned: see CHANGELOG
SLASH_PRIOR = -0.05
BASS_W = 0.6        # weight of the bass-register evidence for the chord's bass note. 0.15 before: on 29 worship songs
#                     with sheet chords per lyric line, 0.6 raised majmin F1 0.481 -> 0.548 (24 songs better, none
#                     worse by > 0.02); flat from 0.45 to 1.0 (docs/architecture.md)
SWITCH_PEN = 0.5    # Viterbi penalty for changing chord
# --chord-complexity (analyze.py): "full" = the recogniser above exactly as tuned on the reference
# song (every chord tone may be the bass, 7ths free, SWITCH_PEN). "simple" (default) = a lead sheet a
# band can read: SIMPLE replaces the slash prior, adds priors against 7ths / sus over the triad, a
# larger switching penalty (a frame is ~93 ms), then re-decodes with a bonus for chords diatonic to
# the local key (sliding window, so a modulation keeps its own key) and for the chords the song
# already uses often; snap_to_bars only splits a bar when each half's chord clearly holds its half.
# Measured with tests/chord_bench.py (docs/architecture.md).
COMPLEXITIES = ("simple", "full")
SIMPLE = {
    "switch_pen": 1.0,       # Viterbi penalty per chord change (full: SWITCH_PEN). 3.0 before: it dropped ~1 chord per
                             # lyric line on real songs (recall 0.46 -> 0.39 vs 0.2.0); 1.0-1.5 measured best
    # the priors below scale with BASS_W (0.6; they were set for 0.15): with the stronger bass evidence a slash
    # chord, a 7th and a sus need that much more to win. On the 29 songs the lead sheets hold 11 % slash chords,
    # 7 % 7ths, 1 % sus; these priors give 11 / 11 / 1 % (without them 21 / 17 / 20 %) at the same F1
    "slash3_prior": -0.20,   # replaces SLASH_PRIOR for a major triad over its 3rd (D/F#, G/B) ...
    "slash_prior": -0.48,    # ... and any other slash chord: the bass must clearly beat the root
    "seventh_prior": -0.12,  # dominant 7: kept when the 7th is clearly there
    "third7_prior": -0.15,   # maj7 / m7: their 7th is the 3rd harmonic of the chord's 3rd, which the
                             # transcription leaves partly in place (A -> Amaj7, Em -> Em7)
    "sus_prior": -0.40,      # on top of QPRIOR: an F read as Csus4 (the 4th = F's root) was the common error
    "key_bonus": 0.12,       # added to chords inside the local key (every tone and the bass). With the settings
                             # here 0.12 vs 0.06 on the 29 songs: F1 0.548 vs 0.546, 16 vs 19 distinct chords (sheets
                             # 9); the synthetic test song 91 / 96 % vs 78 / 83 % (exact / majmin); 0 is worse
    "key_win": 40.0,         # seconds, the local key window (~16 bars at 96 BPM)
    "leading_tone": 0,       # 1: a minor key's scale also holds its leading tone (major V)
    "vocab_bonus": 0.12,     # song vocabulary: chord families (root + maj / min) the previous pass used ...
    "vocab_var_bonus": 0.12, # ... and the exact chords it used, ...
    "vocab_share": 0.03,     # ... full bonus from this share of the sounding frames on
    "passes": 3,             # re-decoding passes: key prior, then key + vocabulary (x2)
    "split_cover": 0.45,     # snap: a half-bar change needs this share of its half (0.6 before: F1 -0.011 with
                             # the settings above, 1.33 instead of 1.47 chords per bar)
    "min_frames": 4,         # a chord shorter than this many frames (~0.37 s) joins a neighbour (_merge_short_runs)
}
# --chord-source stems (htdemucs_6s, see separate.separate_stems): the chord tones are read from
# the sum of HARM_STEMS (everything but drums, vocals and bass), the bass note from BASS_STEM
HARM_STEMS = ("guitar", "piano", "other")
BASS_STEM = "bass"
CHORD_STEMS = HARM_STEMS + (BASS_STEM,)
# Chord confidence (builtin only; it never changes a label, see docs/architecture.md). Per frame the margin
# of the chosen chord over the best other chord on the scores the last Viterbi pass decoded, a chord being
# its family (root + major / minor: 7ths, sus, inversions and slash basses of D are all "D"), so that the
# runner-up is a chord a player would actually play instead; per Viterbi segment the mean margin (clipped
# to +-CONF_CLIP) through a logistic, CONF[complexity] = (margin at conf 0.5, scale); per half bar in
# snap_to_bars: the share of the half the chord covers x the time-weighted confidence of its segments
# there; a chord over a whole bar keeps the smaller half. Calibrated on the songs with a chord answer
# (tests/chord_bench.py --conf, table in docs/architecture.md): it is a ranking for the one display level
# CHORD_LOW, not a probability. "simple" decodes with key / vocabulary bonuses, so its margins run higher.
CONF = {"simple": (0.03, 0.04), "full": (-0.03, 0.04)}
CONF_CLIP = 0.3
CHORD_LOW = 0.45   # the one display level: a chord with conf < CHORD_LOW is shown as unsure


def _note_activations(y, sr, hop, log=print, tuning=None):
    """Chordino-style approximate transcription: log-frequency spectrum (CQT, 3 bins per
    semitone), spectral whitening, then a fixed-dictionary NMF with harmonic note templates.
    Removes the upper partials of low notes that otherwise fake chord tones (e.g. the 5th
    harmonic of a bass B looking like a D#, turning Bm into B).
    tuning: deviation from A440 in bins (None: estimated from y)."""
    import librosa

    bpo, n_oct = 36, 7
    if tuning is None:
        tuning = float(librosa.estimate_tuning(y=y, sr=sr, bins_per_octave=bpo))
    C = np.abs(librosa.cqt(y, sr=sr, hop_length=hop, fmin=librosa.note_to_hz("C1"),
                           n_bins=bpo * n_oct, bins_per_octave=bpo, tuning=tuning))
    nb = C.shape[0]
    V = np.sqrt(C)
    # whitening: remove the running mean over ~1 octave of frequency
    from scipy.ndimage import uniform_filter1d

    V = np.maximum(0.0, V - uniform_filter1d(V, size=bpo, axis=0, mode="nearest"))
    notes = np.arange(24, 96)  # C1 .. B6
    bins = np.arange(nb)[:, None]
    W = np.zeros((nb, len(notes)))
    for j, n in enumerate(notes):
        for h in range(1, 11):
            pos = 3 * (n - 24) + bpo * np.log2(h)
            if pos > nb:
                break
            W[:, j] += (HARM_DECAY ** (h - 1)) * np.exp(-0.5 * ((bins[:, 0] - pos) / 0.8) ** 2)
    W /= np.linalg.norm(W, axis=0, keepdims=True) + 1e-12
    H = np.full((len(notes), V.shape[1]), 0.1)
    WtV = W.T @ V
    WtW = W.T @ W
    for _ in range(80):
        H *= WtV / (WtW @ H + 1e-9)
    return notes, H


def _stem_activations(stems, sr, hop, log=print):
    """--chord-source stems: note activations of the harmonic stems (HARM_STEMS summed, for the
    treble chroma) and of the bass stem (bass chroma), both at the harmonic stems' tuning.
    stems: {name: wav path} holding at least CHORD_STEMS. Returns (notes, H_treble, H_bass)."""
    import librosa

    ys = [load_audio(stems[s], sr=sr)[0] for s in HARM_STEMS]
    yb = load_audio(stems[BASS_STEM], sr=sr)[0]
    n = min(len(v) for v in ys + [yb])
    harm = librosa.effects.harmonic(np.sum([v[:n] for v in ys], axis=0), margin=3.0)
    bass = librosa.effects.harmonic(yb[:n], margin=3.0)
    tuning = float(librosa.estimate_tuning(y=harm, sr=sr, bins_per_octave=36))
    notes, Ht = _note_activations(harm, sr, hop, log, tuning=tuning)
    _, Hb = _note_activations(bass, sr, hop, log, tuning=tuning)
    return notes, Ht, Hb


def _builtin(path, duration, log, stems=None, complexity="simple"):
    import librosa

    sr, hop = 22050, 2048
    if stems is None:
        y, _ = load_audio(path, sr=sr)
        y_h = librosa.effects.harmonic(y, margin=3.0)
        notes, H = _note_activations(y_h, sr, hop, log)
        Ht = Hb = H
    else:
        notes, Ht, Hb = _stem_activations(stems, sr, hop, log)
    return _recognise(notes, Ht, Hb, sr, hop, duration, complexity=complexity)


def _states():
    """Chord states: every root x quality, in root position and with each other chord tone in the
    bass. Returns (labels, templates (S, 12), quality, root pc, bass pc per state, slash flags,
    pitch-class sets (S, 12) incl. the bass)."""
    labels, temps, quals, roots, bass_pc, slash, pcs = [], [], [], [], [], [], []
    for q, ivs in QUALITIES.items():
        for r in range(12):
            v = np.zeros(12)
            for iv in ivs:
                v[(r + iv) % 12] = 1.0
            mask = v > 0
            v = v - v.mean()
            v /= np.linalg.norm(v)
            for bi, biv in enumerate(ivs):
                b = (r + biv) % 12
                temps.append(v)
                labels.append(chord_name(r, q, None if bi == 0 else b))
                quals.append(q)
                roots.append(r)
                bass_pc.append(b)
                slash.append(bi != 0)
                pcs.append(mask)
    return labels, np.array(temps), quals, np.array(roots), np.array(bass_pc), np.array(slash), np.array(pcs)


def _viterbi(em, pen):
    """Best state path through em (S, F) with a flat penalty pen for every change of state."""
    S, F = em.shape
    delta = em[:, 0].copy()
    back = np.zeros((F, S), dtype=np.int32)
    ar = np.arange(S)
    for f in range(1, F):
        best = int(np.argmax(delta))
        switch = delta[best] - pen
        use_switch = switch > delta
        back[f] = np.where(use_switch, best, ar)
        delta = np.where(use_switch, switch, delta) + em[:, f]
    path = np.zeros(F, dtype=np.int32)
    path[-1] = int(np.argmax(delta))
    for f in range(F - 1, 0, -1):
        path[f - 1] = back[f, path[f]]
    return path


def _recognise(notes, Ht, Hb, sr, hop, duration, complexity="simple"):
    """Note activations (treble source Ht, bass source Hb; the same array for the mix) ->
    treble / bass chroma -> template scores -> Viterbi -> [(start, end, label)].
    complexity: "full" = the recogniser as tuned on the reference song (CHANGELOG); "simple" =
    the SIMPLE priors, a longer minimum chord and a local-key prior (see SIMPLE)."""
    import librosa
    from scipy.ndimage import median_filter

    if complexity not in COMPLEXITIES:
        raise ValueError(f"chord complexity {complexity!r} not in {COMPLEXITIES}")
    simple = complexity == "simple"
    pc = notes % 12
    tw = np.where((notes >= 48) & (notes <= 84), 1.0, 0.0)  # treble C3..C6
    bw = np.clip(1.0 - np.abs(notes - 40) / 14.0, 0, 1)      # bass, centred on E2
    treble = np.stack([(Ht * tw[:, None])[pc == k].sum(0) for k in range(12)])
    bass = np.stack([(Hb * bw[:, None])[pc == k].sum(0) for k in range(12)])
    treble = median_filter(treble, size=(1, 5))
    bass = median_filter(bass, size=(1, 5))
    energy = treble.sum(0) + bass.sum(0)
    t_frames = librosa.frames_to_time(np.arange(Ht.shape[1]), sr=sr, hop_length=hop)

    labels, T, quals, roots, bass_pc, slash, pcs = _states()
    prior = np.array([QPRIOR[q] for q in quals]) + np.where(slash, SLASH_PRIOR, 0.0)
    if simple:
        prior += np.array([SIMPLE["seventh_prior"] if q == "7" else
                           SIMPLE["third7_prior"] if q in ("maj7", "m7") else
                           SIMPLE["sus_prior"] if q in ("sus4", "sus2") else 0.0 for q in quals])
        # major triad over its 3rd (D/F#, G/B: walking bass lines) vs any other bass note
        inv3 = np.array([q == "" for q in quals]) & (bass_pc == np.array(
            [(r + QUALITIES[q][1]) % 12 for r, q in zip(roots, quals)]))
        prior += np.where(slash, np.where(inv3, SIMPLE["slash3_prior"], SIMPLE["slash_prior"]) - SLASH_PRIOR, 0.0)
    X = treble - treble.mean(0, keepdims=True)
    X = X / (np.linalg.norm(X, axis=0, keepdims=True) + 1e-9)
    bn = bass / (bass.max(0, keepdims=True) + 1e-9)
    em = T @ X + prior[:, None] + BASS_W * bn[bass_pc]
    ref = np.median(energy[energy > 0]) if np.any(energy > 0) else 1.0
    silent = energy < 0.05 * ref
    em = np.vstack([em, np.where(silent, 2.0, -0.3)[None]])
    labels = labels + ["N"]

    score = em  # what the last Viterbi pass decoded: the confidence is measured on it
    if not simple:
        path = _viterbi(em, SWITCH_PEN)
    else:
        pen = SIMPLE["switch_pen"]
        path = _viterbi(em, pen)
        win = max(1, int(round(SIMPLE["key_win"] * sr / hop)))
        sounding = ~silent
        # chord family = root + major / minor (sus counts as major): the vocabulary prior keeps the
        # song's chords, the variant (7th, slash, sus) is left to the evidence and the priors above
        family = np.array([r + 12 * (q in ("m", "m7")) for r, q in zip(roots, quals)])
        for it in range(int(SIMPLE["passes"])):
            extra = np.zeros_like(em)
            if SIMPLE["key_bonus"]:
                extra += SIMPLE["key_bonus"] * _local_diatonic(path, pcs, bass_pc, win)
            if it == 0 and SIMPLE["passes"] > 1:  # the vocabulary is counted on a key-aware pass
                path = _viterbi(em + extra, pen)
                continue
            share = np.bincount(path[sounding], minlength=len(labels)) / max(1, sounding.sum())
            fam_share = np.bincount(family, weights=share[:-1], minlength=24)[family]
            vs = SIMPLE["vocab_share"]
            vb = SIMPLE["vocab_bonus"] * np.minimum(1.0, fam_share / vs) + (
                SIMPLE["vocab_var_bonus"] * np.minimum(1.0, share[:-1] / vs))
            extra += np.append(vb, SIMPLE["vocab_bonus"] + SIMPLE["vocab_var_bonus"])[:, None]
            score = em + extra
            path = _viterbi(score, pen)
        path = _merge_short_runs(path, score, int(SIMPLE["min_frames"]))

    F = len(path)
    runs, start = [], 0
    for f in range(1, F + 1):
        if f == F or path[f] != path[start]:
            runs.append((start, f))
            start = f
    conf = _segment_confidence(score, path, runs, _chord_family(roots, quals), labels, complexity)
    segs = []
    for (a, b), (c, alt) in zip(runs, conf):
        t0 = float(t_frames[a])
        t1 = float(t_frames[b]) if b < F else duration
        segs.append((t0, t1, labels[path[a]], c, alt))
    return segs


def _merge_short_runs(path, score, min_frames):
    """Runs of the path shorter than min_frames take the label of the neighbouring run that scores better over
    them (repeated until none is left): the lower switching penalty of "simple" follows real changes, and a
    sub-beat blip of another chord is not one."""
    path = path.copy()
    for _ in range(len(path)):
        cuts = np.flatnonzero(np.diff(path)) + 1
        starts = np.concatenate([[0], cuts])
        ends = np.concatenate([cuts, [len(path)]])
        if len(starts) < 2:
            break
        lens = ends - starts
        k = int(np.argmin(lens))
        if lens[k] >= min_frames:
            break
        a, b = starts[k], ends[k]
        cand = [path[a - 1]] if k > 0 else []
        cand += [path[b]] if k + 1 < len(starts) else []
        path[a:b] = max(cand, key=lambda s: score[s, a:b].sum())
    return path


def _chord_family(roots, quals):
    """Chord family per state (+ N, the last state): root + major / minor (sus and 7 count as major), the
    unit of the confidence margin - and of the vocabulary prior of "simple"."""
    return np.array([int(r) + 12 * (q in ("m", "m7")) for r, q in zip(roots, quals)] + [24])


def _segment_confidence(score, path, runs, fam, labels, complexity="simple"):
    """Per run of the Viterbi path (frames [a, b)): (confidence 0..1, runner-up label).
    margin per frame = best score of the chosen chord's family - best score of any other family;
    confidence = logistic of the run's mean margin (clipped to +-CONF_CLIP; CONF[complexity]); runner-up =
    the family that is second most often over the run, named by its best-scoring state there."""
    F = score.shape[1]
    best = np.full((25, F), -np.inf)
    for k in np.unique(fam):
        best[k] = score[fam == k].max(0)
    fr = np.arange(F)
    sel = fam[path]
    top = best[sel, fr]
    best[sel, fr] = -np.inf
    rival = best.argmax(0)
    margin = np.clip(top - best[rival, fr], -CONF_CLIP, CONF_CLIP)
    mid, scale = CONF[complexity]
    out = []
    for a, b in runs:
        c = 1.0 / (1.0 + np.exp(-(float(margin[a:b].mean()) - mid) / scale))
        r = int(np.bincount(rival[a:b]).argmax())
        states = np.flatnonzero(fam == r)
        alt = labels[int(states[np.argmax(score[states, a:b].sum(1))])]
        out.append((round(float(c), 4), alt))
    return out


# Krumhansl-Kessler profiles (as chordutil.estimate_key), z-scored, for the local key of "simple"
_KK = np.array([[6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
                [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]])
_MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)


def local_keys(hist, win):
    """Pitch-class weights per frame (F, 12) -> local key per frame over a centred window of win
    frames: (tonic pc array, minor flag array). Krumhansl correlation like chordutil.estimate_key,
    but over a sliding window so a modulation moves the key with it."""
    F = hist.shape[0]
    cs = np.vstack([np.zeros((1, 12)), np.cumsum(hist, axis=0)])
    lo = np.clip(np.arange(F) - win // 2, 0, F)
    hi = np.clip(np.arange(F) + win - win // 2, 0, F)
    h = cs[hi] - cs[lo]
    h = h - h.mean(1, keepdims=True)
    h /= np.linalg.norm(h, axis=1, keepdims=True) + 1e-9
    profs = []
    for m in range(2):
        for t in range(12):
            p = np.roll(_KK[m], t)
            p = p - p.mean()
            profs.append(p / np.linalg.norm(p))
    k = np.argmax(h @ np.array(profs).T, axis=1)  # (F,) in 0..23
    return k % 12, k >= 12


def scale_mask(tonic, minor):
    """12-bool mask of the key's diatonic notes: the major scale; natural minor plus its leading
    tone (the major V of a minor key)."""
    m = np.zeros(12, bool)
    root = (tonic + 3) % 12 if minor else tonic
    for iv in _MAJOR_SCALE:
        m[(root + iv) % 12] = True
    if minor and SIMPLE["leading_tone"]:
        m[(tonic + 11) % 12] = True
    return m


def _local_diatonic(path, pcs, bass_pc, win):
    """(S+1, F) 1.0 where state s is diatonic in the local key of frame f (every chord tone and
    the bass in the scale); the N state counts as diatonic so it keeps its place. The local key
    comes from the first-pass chord path (chord tones weighted like estimate_key)."""
    S = len(pcs)
    w = pcs.astype(float)
    w[np.arange(S), bass_pc] += 0.5
    wN = np.vstack([w, np.zeros((1, 12))])
    tonic, minor = local_keys(wN[path], win)
    masks = np.array([scale_mask(t, m) for m in (False, True) for t in range(12)])  # (24, 12)
    inside = np.all(~pcs[None] | masks[:, None, :], axis=2).astype(float)       # (24, S)
    inside = np.hstack([inside, np.ones((24, 1))])
    return inside[tonic + 12 * minor].T


BACKENDS = {"chordino": _chordino, "madmom": _madmom, "autochord": _autochord, "builtin": _builtin}


def normalize_segments(segs):
    """normalize_label on every segment's label (and the builtin's runner-up label)."""
    return [(s, e, normalize_label(l), *rest[:1], *(normalize_label(a) for a in rest[1:2]))
            for s, e, l, *rest in segs]


def detect_chords(path, duration, backend="auto", log=print, stems=None, complexity="simple"):
    """path: the mix (no_vocals.wav). stems: None, or {name: wav path} with CHORD_STEMS for
    --chord-source stems, which only the builtin backend reads (the others get path).
    Returns (segments, backend name); the source was the stems iff stems and name == "builtin".
    A segment is (start, end, label); the builtin backend adds (confidence 0..1, runner-up label)."""
    order = ["chordino", "madmom", "autochord", "builtin"] if backend == "auto" else [backend]
    last = None
    for name in order:
        try:
            if name == "builtin":
                segs = _builtin(path, duration, log, stems=stems, complexity=complexity)
            else:
                segs = [tuple(s[:3]) for s in BACKENDS[name](path, duration, log)]
            if not segs:
                raise RuntimeError("no chords returned")
            segs = normalize_segments(segs)
            log(f"  chord backend: {name} ({len(segs)} segments)")
            return segs, name
        except Exception as e:  # noqa: BLE001
            last = e
            log(f"  chord backend {name} unavailable: {type(e).__name__}: {str(e)[:200]}")
    raise RuntimeError(f"no chord backend worked: {last}")


# ------------------------------------------------------------------ snapping
def _coverage(segs, a, b):
    """{label: seconds of [a, b] it covers}."""
    acc = defaultdict(float)
    for s, e, lab, *_ in segs:
        ov = min(e, b) - max(s, a)
        if ov > 0:
            acc[lab] += ov
    return acc


def _majority(segs, a, b):
    acc = _coverage(segs, a, b)
    if not acc:
        return "N"
    return max(acc.items(), key=lambda kv: kv[1])[0]


def _part_confidence(segs, a, b, lab):
    """Confidence of chord lab over [a, b] (segments with a confidence): the share of [a, b] it covers x the
    time-weighted confidence of its segments there. Also the runner-up: the chord covering the next largest
    share (at least a quarter), else the runner-up its segments name most. Returns (conf, alt or None)."""
    cov, wc, alts = defaultdict(float), 0.0, defaultdict(float)
    for s, e, l, c, alt in segs:
        ov = min(e, b) - max(s, a)
        if ov > 0:
            cov[l] += ov
            if l == lab:
                wc += ov * c
                alts[alt] += ov
    if b <= a:
        return 0.0, None
    other = sorted(((v, l) for l, v in cov.items() if l not in (lab, "N")), reverse=True)
    if cov.get(lab, 0.0) <= 0:  # a whole-bar chord that does not sound in this half at all
        return 0.0, other[0][1] if other else None
    conf = wc / (b - a)  # = (held / (b - a)) x (wc / held): share covered x time-weighted segment confidence
    alt = other[0][1] if other and other[0][0] >= 0.25 * (b - a) else max(alts.items(), key=lambda kv: kv[1])[0]
    return conf, alt


def snap_to_bars(segs, bars, complexity="simple"):
    """Per half bar take the chord with the longest coverage; merge if the bar is uniform.
    complexity "simple": a bar is split only when each half's chord covers at least
    SIMPLE["split_cover"] of its half; otherwise the whole bar gets its majority chord.
    Segments with a confidence (the builtin backend) give every chord change "conf" (0..1, two decimals; per
    half bar, see _part_confidence; over two halves the smaller one) and, below CHORD_LOW, "alt" = the
    runner-up chord when it is another chord. The chords themselves never depend on it."""
    scored = bool(segs) and all(len(s) >= 5 for s in segs)
    for bar in bars:
        b = bar["beats"]
        n = len(b)
        if n >= 4 and n % 2 == 0:
            parts = [(0, b[0], b[n // 2]), (n // 2, b[n // 2], bar["end"])]
        else:
            parts = [(0, b[0], bar["end"])]
        labs = [(at, _majority(segs, s, e)) for at, s, e in parts]
        if complexity == "simple" and len(parts) == 2 and labs[0][1] != labs[1][1]:
            weak = False
            for (at, s, e), (_, lab) in zip(parts, labs):
                weak |= _coverage(segs, s, e).get(lab, 0.0) < SIMPLE["split_cover"] * (e - s)
            if weak:
                labs = [(0, _majority(segs, b[0], bar["end"]))]
        changes = [{"at_beat": labs[0][0], "chord": labs[0][1]}]
        for at, lab in labs[1:]:
            if lab != changes[-1]["chord"]:
                changes.append({"at_beat": at, "chord": lab})
        if scored:
            for i, ch in enumerate(changes):
                end_at = changes[i + 1]["at_beat"] if i + 1 < len(changes) else n
                # the halves this chord covers: a whole-bar chord takes the less certain half
                got = [_part_confidence(segs, s, e, ch["chord"]) for at, s, e in parts
                       if ch["at_beat"] <= at < end_at]
                conf, alt = min(got, key=lambda x: x[0])
                ch["conf"] = round(conf, 2)
                if ch["conf"] < CHORD_LOW and alt not in (None, "N", ch["chord"]):
                    ch["alt"] = alt
        bar["chord"] = changes[0]["chord"]
        bar["chord_changes"] = changes
    return bars
