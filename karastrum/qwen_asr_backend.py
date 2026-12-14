"""Qwen3-ASR (Alibaba Qwen, Apache-2.0, 2026-01) as a second transcript of the separated vocals.

Whisper large-v3 is trained mostly on speech; Qwen3-ASR-1.7B was trained with singing and whole songs with
backing music too. Neither hears every song better, so lyrics_prep.arrange_lyrics() arranges the lyrics with
both transcripts, keeps the arrangement whose transcript the lyrics explain best, and gives the lines both
heard Whisper's times (its word times are closer to the singing than Qwen3-ForcedAligner's; _retime).
15 worship songs with a hand-made sung sequence, whole analyze.py: lines placed right / found 98.5 / 96.1 %
with Whisper alone, 98.9 / 97.8 % with both; no song worse. The forced alignment of the final lyric lines stays
wav2vec2 (Qwen3-ForcedAligner measured on the same songs: no better on sung line starts).

Decoding: the singing clips of the vocal stem (vocal_activity.asr_clips, <= 28 s each), one by one, with
character times from Qwen3-ForcedAligner-0.6B. Whole 3-minute chunks (the package's default) gave the same text
but times seconds off (lines placed right 64 %). The lyrics as context (the model supports it) made it write
lyric lines nobody sang (placed right 67 %), so no context is given.

The inference code is vendor/qwen-asr/qwen_asr (unmodified; its pip package would pull gradio, flask and 36
other packages). Used only where it was measured: Chinese lyrics, a CUDA GPU with >= MIN_VRAM_GB (peak 5.9 GB
for both models), and both models in the Hugging Face cache (tools/fetch_models.py --qwen). Otherwise the
analysis uses Whisper alone, as before. About a minute more per song (first analysis; cached in asr_qwen.json)."""
from __future__ import annotations

import sys
import types
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[1] / "vendor" / "qwen-asr"
ASR_REPO = "Qwen/Qwen3-ASR-1.7B"
ALIGNER_REPO = "Qwen/Qwen3-ForcedAligner-0.6B"
MODEL_NAME = "qwen3-asr-1.7b"  # the transcript cache key
LANGS = {"zh": "Chinese"}      # measured on Mandarin songs only
MIN_VRAM_GB = 7.5
MAX_NEW_TOKENS = 1536
GAP_S = 0.6                    # a new segment after a pause this long (the aligner times every character)
SEG_MAX_UNITS = 30


def _import():
    if str(VENDOR) not in sys.path:
        sys.path.insert(0, str(VENDOR))
    try:
        import nagisa  # noqa: F401  (Japanese word splitting of the aligner; not needed for Chinese)
    except ImportError:
        stub = types.ModuleType("nagisa")

        def _missing(*_a, **_k):
            raise RuntimeError("nagisa is not installed (needed only for Japanese)")

        stub.tagging = stub.wakati = _missing
        sys.modules.setdefault("nagisa", stub)
    from qwen_asr import Qwen3ASRModel

    return Qwen3ASRModel


def models_present() -> bool:
    """Both models complete in the Hugging Face cache (no network)."""
    try:
        from huggingface_hub import try_to_load_from_cache
    except ImportError:
        return False
    import json

    for repo in (ASR_REPO, ALIGNER_REPO):
        idx = try_to_load_from_cache(repo, "model.safetensors.index.json")
        if isinstance(idx, str):
            files = set(json.loads(Path(idx).read_text(encoding="utf-8"))["weight_map"].values())
        else:
            files = {"model.safetensors"}
        for f in files | {"config.json", "preprocessor_config.json", "vocab.json"}:
            p = try_to_load_from_cache(repo, f)
            if not isinstance(p, str) or not Path(p).exists():
                return False
    return True


def usable(lang: str, device: str) -> tuple[bool, str]:
    """(True, "") when this machine and song can use Qwen3-ASR, else (False, the reason for the log)."""
    if lang not in LANGS:
        return False, f"not measured for {lang}"
    if device != "cuda":
        return False, "needs a CUDA GPU"
    try:
        import torch

        gb = torch.cuda.get_device_properties(0).total_memory / 2**30
    except Exception:  # noqa: BLE001
        return False, "needs a CUDA GPU"
    if gb < MIN_VRAM_GB:
        return False, f"needs {MIN_VRAM_GB:g} GB of GPU memory ({gb:.1f} GB here)"
    if not (VENDOR / "qwen_asr").is_dir():
        return False, "vendor/qwen-asr is missing"
    if not models_present():
        return False, "models not downloaded (python tools/fetch_models.py --qwen)"
    return True, ""


def to_segments(items):
    """[(text, start, end)] per character / word -> faster-whisper-style segments, split at pauses."""
    from .align import CJK_RE

    groups, cur = [], []
    for t, a, b in items:
        if cur and (a - cur[-1][2] > GAP_S or len(cur) >= SEG_MAX_UNITS):
            groups.append(cur)
            cur = []
        cur.append((t, float(a), float(b)))
    if cur:
        groups.append(cur)
    out = []
    for g in groups:
        words = [{"word": t if CJK_RE.fullmatch(t) else " " + t, "start": a, "end": max(b, a)} for t, a, b in g]
        out.append({"start": g[0][1], "end": max(g[-1][2], g[-1][1]), "text": "".join(w["word"] for w in words).strip(),
                    "words": words})
    return out


def run_qwen_asr(audio16k, lang, device, log=print):
    """Qwen3-ASR transcript of the vocals -> segments like align.run_asr (without Whisper's scores)."""
    import gc

    import numpy as np
    import torch

    from .vocal_activity import asr_clips, singing_spans

    clips = asr_clips(singing_spans(audio16k))
    if not clips:
        return []
    Qwen3ASRModel = _import()
    from transformers.utils import logging as hf_logging

    log(f"  ASR (second opinion): Qwen3-ASR-1.7B ({device}), {len(clips)} clips of singing, "
        f"{sum(b - a for a, b in clips):.0f} s")
    verbosity = hf_logging.get_verbosity()
    hf_logging.set_verbosity_error()  # no shard progress bars / generation notes in the analysis log
    hf_logging.disable_progress_bar()
    model = None
    try:
        model = Qwen3ASRModel.from_pretrained(ASR_REPO, dtype=torch.bfloat16, max_inference_batch_size=1,
                                              max_new_tokens=MAX_NEW_TOKENS, forced_aligner=ALIGNER_REPO,
                                              forced_aligner_kwargs={"dtype": torch.bfloat16})
        model.model.to(device)
        model.forced_aligner.model.to(device)
        a = np.ascontiguousarray(audio16k, dtype=np.float32)
        with torch.inference_mode():
            res = model.transcribe(audio=[(a[int(c0 * 16000):int(c1 * 16000)], 16000) for c0, c1 in clips],
                                   language=[LANGS[lang]] * len(clips), return_time_stamps=True)
        items = []
        for (c0, _), r in zip(clips, res):
            items += [(it.text, c0 + it.start_time, c0 + it.end_time) for it in (r.time_stamps or [])]
    finally:
        hf_logging.set_verbosity(verbosity)
        hf_logging.enable_progress_bar()
        del model
        gc.collect()
        try:
            torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass
    return to_segments(items)
