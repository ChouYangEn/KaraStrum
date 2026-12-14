"""The Qwen3-ASR second transcript (karastrum/qwen_asr_backend.py) without its models: when it is used, the
segments it builds from character times, the vendored code (unmodified, importable without nagisa) and the
cache / fallback of lyrics_prep.cached_second_asr. No GPU, no model download, about 5 seconds.

    python tests/qwen_backend_unit.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import karastrum.lyrics_prep as LP  # noqa: E402
from karastrum import qwen_asr_backend as Q  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        fails.append(name)


# ---- when
ok, why = Q.usable("en", "cuda")
check("not used for languages it was not measured on", not ok and "not measured" in why, why)
ok, why = Q.usable("zh", "cpu")
check("not used without a CUDA GPU", not ok and "CUDA" in why, why)

# ---- segments from character times: split at pauses > GAP_S and every SEG_MAX_UNITS units
items = [(c, 1.0 + 0.3 * i, 1.25 + 0.3 * i) for i, c in enumerate("在乾旱無水之地")]
items += [(c, 5.0 + 0.3 * i, 5.25 + 0.3 * i) for i, c in enumerate("我渴慕祢")]
items += [("Amen", 9.0, 9.4)]
segs = Q.to_segments(items)
check("segments split at pauses", [s["text"] for s in segs] == ["在乾旱無水之地", "我渴慕祢", "Amen"],
      repr([s["text"] for s in segs]))
check("segment spans = first start .. last end", segs[0]["start"] == 1.0 and abs(segs[0]["end"] - 3.05) < 1e-9,
      repr(segs[0]))
check("Latin words get a leading space (like Whisper words)", segs[2]["words"][0]["word"] == " Amen")
units, times = LP.asr_unit_stream(segs, "zh")
check("the unit stream reads the segments", len(units) == 12 and times[7] == 5.0, repr((units, times)))
long = Q.to_segments([("主", 0.1 * i, 0.1 * i + 0.05) for i in range(70)])
check("long runs cut every SEG_MAX_UNITS units", [len(s["words"]) for s in long] == [30, 30, 10])

# ---- vendored code: unmodified (VERSION.txt sha256) and importable without nagisa
vd = ROOT / "vendor" / "qwen-asr"
listed = re.findall(r"^([0-9a-f]{64})  (\S+)$", (vd / "VERSION.txt").read_text(encoding="utf-8"), re.M)
bad = [p for h, p in listed if hashlib.sha256((vd / p).read_bytes()).hexdigest() != h]
check("vendor/qwen-asr: every file matches VERSION.txt", listed and not bad, repr(bad))
check("vendor/qwen-asr: LICENSE.txt is Apache-2.0", "Apache License" in (vd / "LICENSE.txt").read_text(encoding="utf-8"))
try:
    Q._import()
    imported = True
except Exception as e:  # noqa: BLE001
    imported = repr(e)
check("vendored qwen_asr imports with the project's packages", imported is True, str(imported))

# ---- lyrics_prep.cached_second_asr: skipped where unusable (None, Whisper alone); a failing run falls back
with tempfile.TemporaryDirectory() as d:
    voc = Path(d) / "vocals.wav"
    voc.write_bytes(b"")
    logs = []
    check("cached_second_asr: None for English, nothing logged", LP.cached_second_asr(voc, d, "en", "cuda", logs.append)
          is None and not logs, repr(logs))
    logs = []
    check("cached_second_asr: None on CPU, reason logged",
          LP.cached_second_asr(voc, d, "zh", "cpu", logs.append) is None and any("CUDA" in m for m in logs), repr(logs))
    orig_usable, orig_run = Q.usable, Q.run_qwen_asr
    try:
        Q.usable = lambda lang, device: (True, "")
        import numpy as np
        import soundfile as sf

        sf.write(voc, np.zeros(16000, np.float32), 16000)

        def boom(*_a, **_k):
            raise RuntimeError("CUDA out of memory")

        Q.run_qwen_asr = boom
        logs = []
        check("cached_second_asr: a failing Qwen run -> None (Whisper alone), logged",
              LP.cached_second_asr(voc, d, "zh", "cuda", logs.append) is None
              and any("out of memory" in m for m in logs), repr(logs))
        Q.run_qwen_asr = lambda *_a, **_k: [{"start": 0.0, "end": 1.0, "text": "主", "words": []}]
        first = LP.cached_second_asr(voc, d, "zh", "cuda", lambda m: None)
        Q.run_qwen_asr = boom
        logs = []
        again = LP.cached_second_asr(voc, d, "zh", "cuda", logs.append)
        check("cached_second_asr: cached in asr_qwen.json and reused", first == again and "[cache] asr_qwen.json" in
              " ".join(logs) and json.loads((Path(d) / "asr_qwen.json").read_text(encoding="utf-8"))["model"]
              == Q.MODEL_NAME, repr(logs))
    finally:
        Q.usable, Q.run_qwen_asr = orig_usable, orig_run

print()
print("ALL PASS" if not fails else f"{len(fails)} FAIL: " + ", ".join(fails))
