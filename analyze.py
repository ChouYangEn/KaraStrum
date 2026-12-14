#!/usr/bin/env python
"""KaraStrum analysis (stage A).

    python analyze.py song.mp3 lyrics.txt [--out-dir DIR] [--device cuda|cpu] [--strum-analysis on|off]
                      [--arrange auto|on|off] [--offline auto|on|off]

Outputs <stem>.timeline.json, <stem>.lrc, <stem>.ass, <stem>.mst next to the song (or in
--out-dir). Intermediate stems and caches go to <out-dir>/<stem>_work/.
lyrics.txt may be raw (a YouTube description): --arrange (default auto) drops the title / credits /
translation lines and orders the lyric lines as they are sung (Whisper transcript of the vocals,
karastrum/lyrics_prep.py), writes the result back to lyrics.txt (the original is kept next to it as
<stem>.lyrics.raw.txt) and aligns that; a lyrics.txt this program wrote is arranged again from that original.
Lyrics written out in sung order stay as given where the recording agrees. auto = on; off = align the text as
given.
Steps: A1 vocal separation, A2 beats / bars, A4 lyrics alignment, A3 chords (--chord-source stems,
the default: on the htdemucs_6s stems that A5 also uses; on no_vocals when there are none, with
--strum-analysis off or with --chord-source mix), A5 strum analysis, only with --strum-analysis on
(htdemucs_6s guitar stem -> strokes per bar + a pattern per section, see docs/strum.md; the default off
writes no strum fields at all). The builtin chord backend also rates every chord (conf 0..1).
--offline (default auto): when every model this run loads is already downloaded, huggingface_hub runs in
offline mode (HF_HUB_OFFLINE=1) and loads them from the cache without asking the Hub first, which
without a network costs ~25 s of retries per file (karastrum/setup_api.py hub_offline).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import os
import time
import warnings
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=FutureWarning)

from karastrum import __version__
from karastrum.export import DEFAULT_STRUM


def log(msg):
    print(msg, flush=True)


def _cache(path: Path, deps, key=None):
    """Return cached JSON at path if it is newer than all deps (and key matches)."""
    if not path.exists():
        return None
    mt = path.stat().st_mtime
    if any(Path(d).stat().st_mtime > mt for d in deps):
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if key is not None and data.get("_key") != key:
        return None
    return data


def _code(*modules):
    """Hash of analysis source files, so caches are invalidated when the code changes. Only the bytes
    count, not the folder: the rename AutoStrum -> KaraStrum (legacy package autostrum/) left these files
    (and melody.py, see melody._code_hash) byte for byte unchanged, so no song is analysed again."""
    h = hashlib.sha1()
    for m in modules:
        h.update((Path(__file__).parent / "karastrum" / f"{m}.py").read_bytes())
    return h.hexdigest()[:10]


def _save(path: Path, data, key=None):
    if key is not None:
        data = dict(data, _key=key)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def chord_key(args, stems):
    """chords.json cache key: backend, chords.py's code, the source actually read and
    --chord-complexity, so switching --chord-source (or falling back to the mix) or the complexity
    never reuses the other setting's chords."""
    return (args.chord_backend + _code("chords") + ("|stems" if stems else "")
            + "|" + getattr(args, "chord_complexity", "simple"))


def chord_cache(work: Path, stems) -> Path:
    """One chords cache per source: chords.json (no_vocals) and chords.stems.json (the 6s stems), so turning
    --strum-analysis on and off again (the A3 source follows it) finds the other source's chords still cached."""
    return work / ("chords.stems.json" if stems else "chords.json")


def chord_stems(audio: Path, work: Path, device: str, args):
    """--chord-source stems: the htdemucs_6s stems A3 reads (the same separation and cache as A5,
    which then finds them cached). Returns ({stem: path}, None), or (None, why A3 reads
    no_vocals instead): "strum_analysis_off" (no 6s separation), "no_guitar" (guitar presence
    below the threshold A5 uses), "error" (the separation failed; A5 reports it without a second
    try: args.stems6_error keeps the exception - offline, every try waits ~37 s for the download)."""
    if args.strum_analysis == "off":
        return None, "strum_analysis_off"
    try:
        from karastrum.chords import CHORD_STEMS
        from karastrum.separate import separate_stems

        stems, info = separate_stems(audio, work, device=device, model_name="htdemucs_6s",
                                     shifts=args.shifts, force=args.force, log=log)
    except Exception as e:  # noqa: BLE001 - the mix is always there
        log(f"  htdemucs_6s separation failed: {type(e).__name__}: {str(e)[:200]}")
        args.stems6_error = e  # the same separation in A5 would fail the same way: it reuses this
        return None, "error"
    args.stems6_fresh = True  # already separated in this run: A5 must not redo it under --force
    if not info["guitar"]["present"]:
        return None, "no_guitar"
    return {s: stems[s] for s in CHORD_STEMS}, None


def strum_analysis(audio: Path, work: Path, device: str, args, bars, ts, sections):
    """Step A5: htdemucs_6s guitar stem -> strokes per bar (karastrum.strum) -> a pattern per
    section (karastrum.strum_pattern). Never fails the analysis: on any error the sections fall
    back to the song's default pattern and strum_analysis says why.
    Returns (strum_analysis dict, [SectionStrum], StrumResult | None)."""
    from karastrum import strum as S
    from karastrum import strum_pattern as P

    meta = {"version": 1, "source": "none", "backend": S.BACKEND, "pattern_backend": P.BACKEND,
            "separation": "htdemucs_6s"}
    secs = {}
    try:
        from karastrum.separate import separate_stems

        failed = getattr(args, "stems6_error", None)
        if failed is not None:  # A3 already tried in this run (offline: the model download): same log, same meta
            raise failed
        t = time.time()
        stems, info = separate_stems(audio, work, device=device, model_name="htdemucs_6s", shifts=args.shifts,
                                     force=args.force and not getattr(args, "stems6_fresh", False), log=log)
        secs["separation"] = time.time() - t
        gp = info["guitar"]
        meta.update(guitar_presence=gp["presence"], guitar_share=gp["share"],
                    guitar_activity=gp["activity"], stem_shares=gp["shares"])
        log(f"  guitar stem: energy share {100 * gp['share']:.1f}%, active {100 * gp['activity']:.0f}% "
            f"-> presence {gp['presence']:.2f} ({'usable' if gp['present'] else 'no usable guitar'})")
        result = None
        if gp["present"]:
            t = time.time()
            timing = [(b["beats"], b["end"], b.get("beat_offset", 0)) for b in bars]
            parts = [(s["start"], s["end"]) for s in sections]  # the grid is chosen per section
            key = _code("strum", "grid") + hashlib.sha1(json.dumps([ts, timing, parts]).encode()).hexdigest()[:10]
            sc = None if args.force else _cache(work / "strums.json", [stems["guitar"]], key=key)
            if sc:
                log("  [cache] strums.json")
                result = S.StrumResult.from_cache(sc["result"])
            else:
                result = S.detect_strums(stems["guitar"], bars, ts, presence=gp, sections=sections, log=log)
                _save(work / "strums.json", {"result": result.to_cache()}, key=key)
            secs["detection"] = time.time() - t
            meta.update(source="guitar_stem", grid=result.grid, swing=result.swing)
        else:
            meta["reason"] = "no_guitar"
        t = time.time()
        patterns = P.summarize_sections(sections, bars, result, ts, args.strum, presence=gp)
        secs["patterns"] = time.time() - t
    except Exception as e:  # noqa: BLE001 - strum analysis is optional, the rest of the timeline is not
        log(f"  strum analysis failed: {type(e).__name__}: {str(e)[:200]}")
        meta.update(source="none", reason="error", error=type(e).__name__)  # no message: it may hold local paths
        result = None
        patterns = [P.fallback(args.strum, ts, "error") for _ in sections]
    meta["seconds"] = {k: round(v, 1) for k, v in secs.items()}
    auto = sum(1 for p in patterns if p.source == "auto")
    log(f"  sections: {auto}/{len(patterns)} with a detected pattern, the rest use {args.strum}")
    return meta, patterns, result


def attach_strum(tl: dict, meta: dict, patterns, result):
    """Write A5's result into the timeline (docs/strum.md): strum_analysis right after
    "analysis", sections[i].strum, and bars[i].strum when there is a stroke detection."""
    items = list(tl.items())
    at = next(i for i, (k, _) in enumerate(items) if k == "analysis") + 1
    tl.clear()
    tl.update(items[:at] + [("strum_analysis", meta)] + items[at:])
    for s, p in zip(tl["sections"], patterns):
        s["strum"] = p.to_json()
    if result is not None:
        for b, r in zip(tl["bars"], result.bars):
            b["strum"] = r.to_json()


def arrange_lyrics_file(lyrics_path: Path, text: str, vocals: Path, work: Path, lang: str, device: str, args,
                        title: str):
    """--arrange: Whisper transcript of the vocals (cached in work/asr.json) -> the lyric lines in sung order
    with [Section] headers (karastrum.lyrics_prep). The arranged text replaces lyrics_path (the text as given
    is kept as <stem>.raw.txt) so the workspace shows what was aligned. Returns (arranged text, per-line
    (start, end) windows or None for lines placed between their neighbours, per-line Whisper anchors)."""
    from karastrum.lyrics_prep import (arrange_lyrics, asr_hotwords, build_lyrics_txt, cached_asr, cached_second_asr,
                                       clean_lyrics, needs_arrangement)

    _, cleaned = clean_lyrics(text, lang, title)
    log(f"  arranging: {len(cleaned)} lyric lines ({lang}) after cleaning")
    segs = cached_asr(vocals, work, lang, device, args.asr_model, hotwords=asr_hotwords([l["line"] for l in cleaned]),
                      log=log)
    from karastrum.audio import load_audio
    from karastrum.vocal_activity import singing_spans

    singing = singing_spans(load_audio(vocals, sr=16000)[0])
    alt = None if args.second_asr == "off" else cached_second_asr(vocals, work, lang, device, log=log)
    _, sung, _ = arrange_lyrics(text, segs, lang, title, log=log, singing=singing, alt_segments=alt)
    arranged = build_lyrics_txt(sung)
    windows = [s.get("window") for s in sung]
    anchors = [s.get("anchors") for s in sung]

    def lyric_lines(t):  # the lines as they are aligned: blank lines and spacing are only layout
        return [" ".join(l.split()) for l in t.splitlines() if l.strip()]

    if lyric_lines(arranged) != lyric_lines(text):
        raw_path = lyrics_path.with_name(lyrics_path.stem + ".raw" + lyrics_path.suffix)
        # keep the text the user gave; an arranged text run again (--arrange on) must not replace it
        if not raw_path.exists() or (needs_arrangement(text, title)
                                     and raw_path.read_text(encoding="utf-8-sig") != text):
            raw_path.write_text(text, encoding="utf-8")
        # unchanged files keep their time: the alignment cache (align.json) stays valid
        if lyrics_path.read_text(encoding="utf-8-sig") != arranged:
            lyrics_path.write_text(arranged, encoding="utf-8")
            log(f"  arranged lyrics written to {lyrics_path.name} (the text as given: {raw_path.name})")
    return arranged, windows, anchors


def harmony_stage(audio: Path, work: Path, rest: Path, duration: float, device: str, args, stems, why, log=log):
    """A2 beats / bars and A3 chords (snapped to the bars). Runs in a second process (start_harmony) while
    the main one does A4: both read only the A1 stems. stems / why: chord_stems() of the main process.
    Returns {"bars", "ts", "tempo", "beat_backend", "chord_backend", "chord_src", "timings"}."""
    from karastrum.beats import build_bars, onset_envelope, track_beats

    timings = {}
    # ---------------- A2 beats / bars
    t0 = time.time()
    log("  beats & downbeats")
    bc = None if args.force else _cache(work / "beats.json", [rest], key=args.beat_backend + _code("beats"))
    if bc:
        log(f"  [cache] beats.json ({bc['backend']})")
        beats, downbeats, beat_backend = bc["beats"], bc["downbeats"], bc["backend"]
    else:
        beats, downbeats, beat_backend = track_beats(rest, args.beat_backend, device, log=log)
        beats, downbeats = [float(b) for b in beats], [float(d) for d in downbeats]
        _save(work / "beats.json", {"beats": beats, "downbeats": downbeats, "backend": beat_backend},
              key=args.beat_backend + _code("beats"))
    try:  # the tempo-level check of build_bars listens to the accompaniment
        onset = onset_envelope(rest)
    except Exception as e:  # noqa: BLE001
        onset = None
        log(f"  onset envelope unavailable ({type(e).__name__}): tempo level from the downbeats only")
    bst = {}
    bars, ts = build_bars(beats, downbeats, duration, stats=bst, onset=onset)
    for r in bst.get("tempo_level", []):
        ev = f"onset 2-beat/1-beat periodicity {r['period_ratio']}, accent kept/dropped {r['accent']}, " \
             f"downbeats every {r['db_period']} tracked beats, {r['start']:.0f}-{r['end']:.0f} s"
        if r["halved"]:
            log(f"  tempo {r['from']:.0f} → {r['to']:.0f} (halved: eighth-note beats; {ev})")
        else:
            log(f"  tempo {r['from']:.0f} kept (not halved; {ev})")
    bpms = sorted(b["bpm"] for b in bars if not b.get("pickup"))
    tempo = bpms[len(bpms) // 2] if bpms else 90.0
    log(f"  {len(bars)} bars, {ts}/4, median tempo {tempo:.1f} BPM")
    timings["A2_beats"] = time.time() - t0

    # ---------------- A3 chords
    t0 = time.time()
    chord_backend = None
    # analysis.chord_source = "stems" only when A3 read the stems; absent = no_vocals, as before,
    # so the fallbacks (and --chord-source mix) write the same timeline as without this option;
    # analysis.chord_complexity = --chord-complexity whenever the builtin backend produced the chords
    chord_src = {}
    if args.no_chords:
        log("[A3] chords skipped (--no-chords)")
        for b in bars:
            b["chord"] = "N"
            b["chord_changes"] = [{"at_beat": 0, "chord": "N"}]
    else:
        log("[A3] chord recognition")
        from karastrum.chords import detect_chords, snap_to_bars

        if args.chord_source == "stems":
            log("  chord source: " + ("htdemucs_6s guitar+piano+other / bass" if stems else f"no_vocals ({why})"))
        ckey = chord_key(args, stems)
        cpath = chord_cache(work, stems)
        deps = [rest] + (list(stems.values()) if stems else [])
        cc = None if args.force else _cache(cpath, deps, key=ckey)
        if cc:
            log(f"  [cache] {cpath.name} ({cc['backend']})")
            segs, chord_backend = [tuple(s) for s in cc["segments"]], cc["backend"]
        else:
            segs, chord_backend = detect_chords(rest, duration, args.chord_backend, log=log, stems=stems,
                                                complexity=args.chord_complexity)
            _save(cpath, {"segments": segs, "backend": chord_backend}, key=ckey)
        # --chord-complexity is a builtin option: other backends are snapped as before
        complexity = args.chord_complexity if chord_backend == "builtin" else "full"
        snap_to_bars(segs, bars, complexity=complexity)
        if chord_backend == "builtin":
            chord_src["chord_complexity"] = complexity
        if stems and chord_backend == "builtin":
            chord_src["chord_source"] = "stems"
        elif stems:
            log(f"  chord backend {chord_backend} reads one file: no_vocals")
        if any("conf" in c for b in bars for c in b["chord_changes"]):
            chord_src["chord_confidence"] = 1  # bars[i].chord_changes[j].conf (0..1, no conf = certain) and alt
    timings["A3_chords"] = time.time() - t0
    return {"bars": bars, "ts": ts, "tempo": tempo, "beat_backend": beat_backend, "chord_backend": chord_backend,
            "chord_src": chord_src, "timings": timings}


def _harmony_child(*a):
    """harmony_stage in the second process: its log lines are collected and returned with the result (a
    spawned process on Windows does not inherit the parent's stdout pipe), printed by the parent."""
    import warnings as _w

    _w.filterwarnings("ignore")
    lines = []
    res = harmony_stage(*a, log=lines.append)
    res["log"] = lines
    return res


class _Done:
    def __init__(self, value):
        self.value = value

    def result(self):
        return self.value


class _Harmony:
    """A2 + A3 running in a spawned process; result() waits, prints its log, falls back to running here."""

    def __init__(self, a):
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor

        self.a = a
        self.pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
        self.fut = self.pool.submit(_harmony_child, *a)

    def result(self):
        from concurrent.futures.process import BrokenProcessPool

        t0 = time.time()
        try:
            res = self.fut.result()
        except BrokenProcessPool as e:
            log(f"  second process failed ({e}); beats and chords run here")
            return harmony_stage(*self.a)
        finally:
            self.pool.shutdown(wait=False, cancel_futures=True)
        waited = time.time() - t0
        for line in res.pop("log"):
            log(line)
        log(f"  beats and chords came from the second process (A4 waited {waited:.0f} s for it)")
        return res


def start_harmony(parallel, *a):
    """A2 + A3 in a second process (parallel) or here, now (--jobs 1)."""
    if parallel:
        try:
            return _Harmony(a)
        except Exception as e:  # noqa: BLE001 - no process pool: run here
            log(f"  no second process ({type(e).__name__}: {e}); beats and chords run here")
    return _Done(harmony_stage(*a))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audio", type=Path, help="mp3 / wav / flac")
    ap.add_argument("lyrics", type=Path, help="lyrics.txt (one line per sung line, [Section] lines allowed)")
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--title", default=None)
    ap.add_argument("--device", default="auto", help="auto | cuda | cpu")
    ap.add_argument("--beat-backend", default="auto", choices=["auto", "madmom", "beat_this", "librosa"])
    ap.add_argument("--chord-backend", default="auto",
                    choices=["auto", "chordino", "madmom", "autochord", "builtin"])
    ap.add_argument("--no-chords", action="store_true", help="skip chord detection (A3)")
    ap.add_argument("--chord-source", default="stems", choices=["mix", "stems"],
                    help="A3 input: stems = htdemucs_6s guitar+piano+other (chord tones) and bass (bass "
                         "note), builtin backend only; without usable 6s stems (--strum-analysis off, no "
                         "guitar) it falls back to mix = htdemucs no_vocals (the only source before)")
    ap.add_argument("--chord-complexity", default="simple", choices=["simple", "full"],
                    help="builtin backend: simple = a readable lead sheet (fewer chord changes, 7th / slash / "
                         "sus only with clear evidence, chords of the local key and of the song preferred); "
                         "full = every chord the recogniser hears (the output before this option)")
    ap.add_argument("--lang", default="auto",
                    help="lyrics language: auto (from the lyrics' characters) or a code of karastrum/languages.py "
                         "(zh en ja ko es fr de it pt nl ru pl ...); languages without a permissively licensed "
                         "alignment model are refused")
    ap.add_argument("--asr-model", default="large-v3", help="Whisper model for rough positioning")
    ap.add_argument("--second-asr", choices=["auto", "off"], default="auto",
                    help="auto: also transcribe Chinese vocals with Qwen3-ASR when its models are downloaded "
                         "(tools/fetch_models.py --qwen) and the GPU has >= 7.5 GB, and arrange the lyrics with "
                         "the transcript they explain best (karastrum/qwen_asr_backend.py)")
    ap.add_argument("--no-asr", action="store_true", help="skip ASR; pure global forced alignment (no arrangement)")
    ap.add_argument("--arrange", default="auto", choices=["auto", "on", "off"],
                    help="order the lyric lines as sung (ASR: the text order where the recording agrees, repeats "
                         "as sung, lines never sung dropped) and drop title / credits / translations before "
                         "aligning; auto = on; off = align the text exactly as given")
    ap.add_argument("--asr-prompt", action="store_true", help="give Whisper the lyrics as initial prompt")
    ap.add_argument("--min-confidence", type=float, default=0.25,
                    help="0..1 rank-based line confidence; lines below are interpolated + flagged")
    ap.add_argument("--demucs-model", default="htdemucs")
    ap.add_argument("--shifts", type=int, default=1, help="demucs test-time shifts (quality vs time)")
    ap.add_argument("--strum", default=DEFAULT_STRUM)
    ap.add_argument("--strum-analysis", default="off", choices=["on", "off"],
                    help="A5: detect strums on the htdemucs_6s guitar stem, and read the chords from its stems "
                         "(slower; off, the default: no strum fields in the timeline, chords from no_vocals)")
    ap.add_argument("--capo", type=int, default=0)
    ap.add_argument("--force", action="store_true", help="ignore caches")
    ap.add_argument("--jobs", default="auto", choices=["auto", "1"],
                    help="auto = beats and chords (A2, A3) in a second process while the lyrics (A4) are aligned; "
                         "1 = one after the other in this process")
    ap.add_argument("--offline", default="auto", choices=["auto", "on", "off"],
                    help="Hugging Face offline mode (load cached models without asking the Hub): auto = when every "
                         "model this run needs is downloaded; on = always; off = never")
    args = ap.parse_args(argv)

    from karastrum.audio import load_audio, pick_device
    from karastrum.chordutil import estimate_key, respell
    from karastrum.export import compute_sections, write_ass, write_lrc, write_mst, write_timeline

    audio = args.audio.resolve()
    out_dir = (args.out_dir or audio.parent).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = audio.stem
    work = out_dir / f"{stem}_work"
    work.mkdir(exist_ok=True)
    device = pick_device(args.device)
    title = args.title or stem
    lyrics_text = args.lyrics.read_text(encoding="utf-8-sig")
    timings = {}
    # refuse a language that cannot be aligned now, not after minutes of separation
    from karastrum import languages
    from karastrum.align import detect_language, parse_lyrics as _parse
    from karastrum.lyrics_prep import clean_lyrics, needs_arrangement

    # lyrics.txt next to a <stem>.lyrics.raw.txt is an arrangement this program wrote from that text (the server
    # deletes the .raw.txt when the user sends other lyrics, so it was not edited since): the original is
    # arranged again, so an arrangement of an older version (or of a poorer transcript) is replaced
    raw_path = args.lyrics.with_name(args.lyrics.stem + ".raw" + args.lyrics.suffix)
    arrange_source = None
    if args.arrange != "off" and raw_path.exists() and not needs_arrangement(lyrics_text, title):
        arrange_source = raw_path.read_text(encoding="utf-8-sig")
    # auto (= on): every text is arranged - the text order is the free path of the arrangement, so lyrics written
    # out in sung order stay as they are where the recording agrees; repeats it sings more or less often, lines
    # it never sings and title / credit lines are what changes. off: aligned exactly as given.
    arrange = args.arrange != "off"
    if arrange and args.no_asr:
        log("  --no-asr: the lyrics are aligned as given (arranging them needs the ASR)")
        arrange = False
    if arrange:
        lang, _ = clean_lyrics(lyrics_text, args.lang, title)  # the language of the lyric lines, not of the credits
    else:
        lang = args.lang if args.lang != "auto" else detect_language(_parse(lyrics_text))
    try:
        languages.align_model(lang)
    except ValueError as e:
        if _parse(lyrics_text):
            print(f"error: {e}", file=sys.stderr, flush=True)
            return 2
    log(f"KaraStrum {__version__} | device={device} | {audio.name}")
    # before anything imports huggingface_hub (A1 demucs): the models this run loads, for this language
    from karastrum.setup_api import hub_offline

    hub_offline(args.offline, log, asr=None if args.no_asr else args.asr_model,
                lang=lang if languages.valid(lang) else None, strum=args.strum_analysis == "on",
                demucs=args.demucs_model, beats=args.beat_backend in ("auto", "beat_this"))

    y, sr = load_audio(audio, sr=None, mono=True)
    duration = round(len(y) / sr, 3)
    del y

    # ---------------- A1 separation
    t0 = time.time()
    log("[A1] vocal separation (demucs)")
    from karastrum.separate import separate

    if args.force:
        for p in ("vocals.wav", "no_vocals.wav"):
            (work / p).unlink(missing_ok=True)
    vocals, rest = separate(audio, work, device=device, model_name=args.demucs_model,
                            shifts=args.shifts, force=args.force, log=log)
    timings["A1_separation"] = time.time() - t0

    # ---------------- A2 beats / bars + A3 chords: a second process, in parallel with A4
    # The htdemucs_6s stems A3 may read are separated here, before: the GPU-heavy separations never overlap
    # Whisper / wav2vec2 (A4); the second process needs only beat_this (small) and the CPU.
    stems, why = None, None
    t_stems = time.time()
    if not args.no_chords and args.chord_source == "stems":
        stems, why = chord_stems(audio, work, device, args)
    t_stems = time.time() - t_stems  # the htdemucs_6s separation counts as A3 (as before)
    parallel = args.jobs != "1"
    log("[A2] beats & downbeats" + (", chords in a second process (parallel to the lyrics)" if parallel else ""))
    harmony = start_harmony(parallel, audio, work, rest, duration, device, args, stems, why)

    # ---------------- A4 lyrics arrangement + alignment
    t0 = time.time()
    log("[A4] lyrics " + ("arrangement + forced alignment" if arrange else "forced alignment"))
    from karastrum.align import align_lyrics, parse_lyrics

    windows = anchors = None
    if arrange:
        lyrics_text, windows, anchors = arrange_lyrics_file(args.lyrics, arrange_source or lyrics_text, vocals, work,
                                                            lang, device, args, title)
    lines = parse_lyrics(lyrics_text)
    akey = hashlib.sha1((lyrics_text + f"|{args.lang}|{args.no_asr}|{args.asr_prompt}|{json.dumps(windows)}|"
                         f"{args.asr_model}|{args.min_confidence}|{json.dumps(anchors)}|"
                         f"{_code('align')}").encode()).hexdigest()
    ac = None if args.force else _cache(work / "align.json", [vocals, args.lyrics], key=akey)
    if ac:
        log("  [cache] align.json")
        lyrics, lang = ac["lyrics"], ac["lang"]
    else:
        lyrics, lang = align_lyrics(lines, vocals, duration, lang=lang if arrange or windows else args.lang, device=device,
                                    asr_model=args.asr_model, use_asr=not args.no_asr,
                                    asr_prompt=args.asr_prompt, min_conf=args.min_confidence,
                                    work_dir=work, windows=windows, anchors=anchors, log=log)
        _save(work / "align.json", {"lyrics": lyrics, "lang": lang}, key=akey)
    timings["A4_alignment"] = time.time() - t0

    # ---------------- collect A2 + A3
    h = harmony.result()
    bars, ts, tempo = h["bars"], h["ts"], h["tempo"]
    beat_backend, chord_backend, chord_src = h["beat_backend"], h["chord_backend"], h["chord_src"]
    timings.update(h["timings"])
    timings["A3_chords"] = timings.get("A3_chords", 0.0) + t_stems

    # ---------------- key + spelling
    weighted = []
    for b in bars:
        ch = b["chord_changes"]
        for i, c in enumerate(ch):
            a = b["beats"][min(c["at_beat"], len(b["beats"]) - 1)]
            e = b["beats"][ch[i + 1]["at_beat"]] if i + 1 < len(ch) else b["end"]
            weighted.append((c["chord"], e - a))
    key = estimate_key(weighted) if not args.no_chords else ""
    if key:
        for b in bars:
            for c in b["chord_changes"]:
                c["chord"] = respell(c["chord"], key)
                if "alt" in c:
                    c["alt"] = respell(c["alt"], key)
            b["chord"] = b["chord_changes"][0]["chord"]
    log(f"  key: {key or '-'}")
    sections = compute_sections(lyrics, bars, duration)

    # ---------------- A5 strum analysis
    strum = None
    if args.strum_analysis == "on":
        t0 = time.time()
        log("[A5] strum analysis (htdemucs_6s guitar stem)")
        strum = strum_analysis(audio, work, device, args, bars, ts, sections)
        timings["A5_strum"] = time.time() - t0

    tl = {
        "version": 1,
        "title": title,
        "duration": duration,
        "time_signature": ts,
        "tempo": round(float(tempo), 1),
        "key": key,
        "capo": args.capo,
        "strum": args.strum,
        "language": lang,
        "analysis": {"beat_backend": beat_backend, "chord_backend": chord_backend, **chord_src,
                     "device": device, "generator": f"KaraStrum {__version__}",
                     "seconds": {k: round(v, 1) for k, v in timings.items()}},
        "sections": sections,
        "bars": bars,
        "lyrics": lyrics,
    }
    if strum is not None:
        attach_strum(tl, *strum)
    base = str(out_dir / stem)
    write_timeline(Path(base + ".timeline.json"), tl)
    write_lrc(Path(base + ".lrc"), tl)
    write_ass(Path(base + ".ass"), tl)
    write_mst(Path(base + ".mst"), tl)
    n_unc = sum(1 for l in lyrics if l.get("uncertain"))
    log(f"done: {base}.timeline.json / .lrc / .ass / .mst  "
        f"({len(lyrics)} lines, {n_unc} uncertain)")
    log("timings: " + ", ".join(f"{k}={v:.1f}s" for k, v in timings.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
