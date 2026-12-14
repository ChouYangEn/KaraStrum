#!/usr/bin/env python
"""Download the analysis models ahead of time, resumably, into the caches the libraries read.

    python tools/fetch_models.py [--asr auto|medium|large-v3] [--english] [--strum] [--qwen] [--only ID ...]
                                 [--list] [--check] [--machine]

Without arguments: the models one analysis needs (Whisper for rough positions, the Chinese
alignment model, htdemucs, beat_this); --english adds the English alignment model, --strum the
6-source Demucs htdemucs_6s that only the strum analysis uses (analyze.py --strum-analysis on: the
home page's 刷法 switch). Without it, the first analysis with the switch on downloads htdemucs_6s
itself (demucs fetches it from Hugging Face into the same cache), so the installer's first-run
setup leaves it out unless its checkbox is ticked.
The voice activity detector comes with faster-whisper (an ONNX file inside the package), so no
torch hub download is needed. Already complete models are skipped, so re-running after a network
failure continues where it stopped (Hugging Face: *.incomplete blobs; others: *.part files + Range).
Other lyrics languages (karastrum/languages.py) download their alignment model on first use.

Where the files go - the same places the libraries look, so nothing has to be configured:
    Hugging Face models  HF_HUB_CACHE, else HF_HOME/hub, else ~/.cache/huggingface/hub
    torch hub files      TORCH_HOME/hub, else ~/.cache/torch/hub
Demucs falls back to Meta's server when Hugging Face fails; that copy lands in the torch hub cache
(checkpoints/<sig>-<hash>.th, "meta_file") and counts as downloaded too (present()).
The installed version points HF_HOME / TORCH_HOME at %LOCALAPPDATA%\\KaraStrum\\models
(karastrum/setup_api.py), so uninstalling removes them.

Only pytorch_model.bin (+ the small json files) of the Chinese alignment model is fetched: the
model.safetensors copy in its PR branch is never used (see karastrum/align.py).
needed() / missing() tell which models one analysis (or tools/prepare_lyrics.py) loads and which of them are
not in the cache: with none missing, analyze.py --offline auto runs huggingface_hub in offline mode
(karastrum/setup_api.py hub_offline), so an offline PC loads them at once instead of retrying the Hub.
--machine prints "@total N", "@model ID", "@progress DONE TOTAL", "@done ID", "@error ID MSG"
lines for karastrum/setup_api.py. The registry (MODELS) is also read by setup_api.py; keep the
module importable with the standard library only (huggingface_hub / torch are imported lazily).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UA = "KaraStrum-fetch-models/1"

# size = bytes on disk when complete (the progress bar's total); sha256 = expected file hash
# (LFS object id for Hugging Face files). Licenses are shown on about.html.
MODELS: list[dict] = [
    {"id": "whisper-medium", "label": "語音辨識 Whisper medium", "group": "asr", "asr": "medium",
     "kind": "hf", "repo": "Systran/faster-whisper-medium", "license": "MIT",
     "files": {"config.json": None, "model.bin": "9b45e1009dcc4ab601eff815b61d80e60ce3fd8c74c1a14f4a282258286b51ae",
               "tokenizer.json": None, "vocabulary.txt": None},
     "size": 1530571735},
    {"id": "whisper-large-v3", "label": "語音辨識 Whisper large-v3", "group": "asr", "asr": "large-v3",
     "kind": "hf", "repo": "Systran/faster-whisper-large-v3", "license": "MIT",
     "files": {"config.json": None, "model.bin": "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1",
               "preprocessor_config.json": None, "tokenizer.json": None, "vocabulary.json": None},
     "size": 3090835702},
    {"id": "align-zh", "label": "中文歌詞對齊 wav2vec2", "group": "core",
     "kind": "hf", "repo": "jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn", "license": "Apache-2.0",
     "files": {"config.json": None, "preprocessor_config.json": None, "special_tokens_map.json": None,
               "vocab.json": None,
               "pytorch_model.bin": "de031fd4b29e0c0667e5346450fadfe1326c89936b888b59c4ede608db763ee4"},
     "size": 1276342318},
    {"id": "htdemucs", "label": "人聲分離 Demucs htdemucs", "group": "core",
     "kind": "hf", "repo": "adefossez/HTDemucs", "license": "MIT",
     "files": {"htdemucs.yaml": None,
               "955717e8.safetensors": "d9fa14133cfcc034a6758923bb3a8ca9f8dfd0b582134643bbf83f72c17576dd"},
     "meta_file": "955717e8-8726e21a.th", "size": 84025461},
    # optional (group "strum"): only analyze.py --strum-analysis on loads it, and downloads it on first use
    {"id": "htdemucs_6s", "label": "吉他分軌 Demucs htdemucs_6s（刷法分析）", "group": "strum",
     "kind": "hf", "repo": "adefossez/HTDemucs-6s", "license": "MIT",
     "files": {"htdemucs_6s.yaml": None,
               "5c90dfd2.safetensors": "d2a1745f0744721f6b8ca5bf469b67c651ea5ed1b52998cab033b2158609d411"},
     "meta_file": "5c90dfd2-34c22ccb.th", "size": 54885765},
    {"id": "beat_this", "label": "節拍偵測 beat_this", "group": "core", "kind": "url", "license": "MIT",
     "url": "https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/final0.ckpt",
     "file": "beat_this-final0.ckpt",
     "sha256": "8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331", "size": 81058141,
     "note": "JKU 伺服器較慢，可能要幾分鐘"},
    # optional (group "qwen"): the second transcript of Chinese lyrics (karastrum/qwen_asr_backend.py); used only
    # when both are in the cache and the GPU has >= 7.5 GB - the analysis never downloads them itself
    {"id": "qwen3-asr", "label": "歌聲辨識 Qwen3-ASR-1.7B（中文歌詞第二份逐字稿，8 GB 顯示卡）", "group": "qwen",
     "kind": "hf", "repo": "Qwen/Qwen3-ASR-1.7B", "license": "Apache-2.0",
     "files": {"chat_template.json": None, "config.json": None, "generation_config.json": None, "merges.txt": None,
               "model-00001-of-00002.safetensors": "a4cd1f1a04d90b757dc7f7dd26254e69a013b19e80efe590a83c6a3bde8608d6",
               "model-00002-of-00002.safetensors": "6e0b9d9e09e2e0238e7ef3cc8a484ab387e91b90f1900bedf88bc92d7929ccfc",
               "model.safetensors.index.json": None, "preprocessor_config.json": None, "tokenizer_config.json": None,
               "vocab.json": None},
     "size": 4703055333},
    {"id": "qwen3-aligner", "label": "Qwen3-ForcedAligner-0.6B（Qwen3-ASR 的逐字時間）", "group": "qwen",
     "kind": "hf", "repo": "Qwen/Qwen3-ForcedAligner-0.6B", "license": "Apache-2.0",
     "files": {"chat_template.json": None, "config.json": None, "generation_config.json": None, "merges.txt": None,
               "model.safetensors": "47831d0e82f96b20e9034dba01a075ee06436654719f6a68289e49f1b65ce0e7",
               "preprocessor_config.json": None, "tokenizer_config.json": None, "vocab.json": None},
     "size": 1840013484},
    {"id": "align-en", "label": "英文歌詞對齊 wav2vec2（英文歌才需要）", "group": "english", "kind": "url",
     "license": "MIT",
     "url": "https://download.pytorch.org/torchaudio/models/wav2vec2_fairseq_base_ls960_asr_ls960.pth",
     "file": "wav2vec2_fairseq_base_ls960_asr_ls960.pth",
     "sha256": "488fd4f16de84438ffc945334278c1b9fb9b7159a806c1080b16111a958c945d", "size": 377664473},
]
BY_ID = {m["id"]: m for m in MODELS}
ASR_MODELS = ("medium", "large-v3")


# ------------------------------------------------------------------ cache locations

def hf_cache() -> Path:
    v = os.environ.get("HF_HUB_CACHE")
    if v:
        return Path(v).expanduser()
    home = os.environ.get("HF_HOME") or os.path.join(os.environ.get("XDG_CACHE_HOME") or "~/.cache", "huggingface")
    return Path(home).expanduser() / "hub"


def torch_hub() -> Path:
    home = os.environ.get("TORCH_HOME") or os.path.join(os.environ.get("XDG_CACHE_HOME") or "~/.cache", "torch")
    return Path(home).expanduser() / "hub"


def hf_repo_dir(repo: str) -> Path:
    return hf_cache() / ("models--" + repo.replace("/", "--"))


def model_dir(m: dict) -> Path:
    """The folder whose size tells how far the download got."""
    if m["kind"] == "hf":
        return hf_repo_dir(m["repo"])
    return torch_hub() / "checkpoints"


def _hf_snapshot(m: dict) -> Path | None:
    try:
        commit = (hf_repo_dir(m["repo"]) / "refs" / "main").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return hf_repo_dir(m["repo"]) / "snapshots" / commit if commit else None


def present(m: dict) -> bool:
    """True when every file of the model is in the cache (what the library would load offline).
    Demucs ("meta_file"): demucs 4.1 loads a model from Hugging Face (HF cache: <name>.yaml +
    <sig>.safetensors) and, when that fails, from Meta's server through torch.hub (TORCH_HOME/hub/
    checkpoints/<sig>-<hash>.th, demucs/remote/files.txt); either copy loads offline."""
    if m["kind"] == "hf":
        snap = _hf_snapshot(m)
        if (snap and all(_nonempty(snap / f) for f in m["files"])
                and (not m.get("weights") or any(_nonempty(snap / f) for f in m["weights"]))):
            return True
        return bool(m.get("meta_file")) and _nonempty(torch_hub() / "checkpoints" / m["meta_file"])
    if m["kind"] == "url":
        return _nonempty(torch_hub() / "checkpoints" / m["file"])
    return False  # "unknown": a model this registry does not describe (needed())


def _nonempty(p: Path) -> bool:
    try:
        return p.stat().st_size > 0
    except OSError:
        return False


def _dir_bytes(p: Path) -> int:
    total = 0
    try:
        for root, _dirs, files in os.walk(p):
            for f in files:
                try:
                    total += os.stat(os.path.join(root, f)).st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def done_bytes(m: dict) -> int:
    """Bytes of this model already on disk (complete or partial), at most its size."""
    if present(m):
        return m["size"]
    if m["kind"] == "url":
        base = torch_hub() / "checkpoints" / m["file"]
        part = base.with_name(base.name + ".part")
        return min(m["size"], max(_size(base), _size(part)))
    return min(m["size"], _dir_bytes(hf_repo_dir(m["repo"]) / "blobs"))


def _size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


# groups of MODELS: "core" + the chosen "asr" = what every analysis needs; "english", "strum" and "qwen" are
# optional
def select(asr: str, english: bool = False, only=None, strum: bool = False, qwen: bool = False) -> list[dict]:
    """The models one analysis needs with this Whisper size (+ English alignment, + htdemucs_6s for the
    strum analysis, + Qwen3-ASR and its aligner for the second transcript of Chinese lyrics)."""
    if only:
        return [BY_ID[i] for i in only]
    out = [m for m in MODELS if m["group"] == "core" or (m["group"] == "asr" and m["asr"] == asr)]
    if english:
        out += [m for m in MODELS if m["group"] == "english"]
    if strum:
        out += [m for m in MODELS if m["group"] == "strum"]
    if qwen:
        out += [m for m in MODELS if m["group"] == "qwen"]
    return out


# ------------------------------------------------------------------ what one run loads (offline mode)

def align_entry(lang: str) -> dict | None:
    """The alignment model of a lyrics language (karastrum/languages.py) as a MODELS entry: the registry's
    align-zh / align-en, else the language's Hugging Face repo as transformers caches it on first use (config,
    feature extractor, vocabulary and either weight file: "weights"). None for a language that is not aligned."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from karastrum import languages

    if not languages.valid(lang):
        return None
    repo = languages.align_model(lang)
    if repo is None:  # WhisperX's default (English: torchaudio's wav2vec2 in the torch hub cache)
        return BY_ID["align-en"] if lang == "en" else {"id": f"align-{lang}", "kind": "unknown"}
    for m in MODELS:
        if m.get("repo") == repo:
            return m
    return {"id": f"align-{lang}", "kind": "hf", "repo": repo,
            "files": {"config.json": None, "preprocessor_config.json": None, "vocab.json": None},
            "weights": ("pytorch_model.bin", "model.safetensors")}


def needed(asr: str | None, lang: str | None = None, strum: bool = False, demucs: str = "htdemucs",
           beats: bool = True) -> list[dict]:
    """The models one run loads: demucs `demucs` (A1 vocals), beat_this (A2, beats=True), Whisper `asr` (None =
    no ASR), the alignment model of `lang` (None = no alignment, e.g. tools/prepare_lyrics.py), htdemucs_6s
    (strum = the strum analysis, whose stems A3 reads too). A name this registry does not know (another demucs
    or Whisper model) is {"kind": "unknown"}, never present()."""
    def by_id(i):
        return BY_ID.get(i) or {"id": i, "kind": "unknown"}

    out = [by_id(demucs)]
    if beats:
        out.append(BY_ID["beat_this"])
    if asr:
        out.append(by_id(f"whisper-{asr}"))
    if lang:
        a = align_entry(lang)
        if a:
            out.append(a)
    if strum:
        out.append(BY_ID["htdemucs_6s"])
    return out


def missing(models: list[dict]) -> list[str]:
    """Ids of the models not in the cache (empty: the run can load everything offline)."""
    return [m["id"] for m in models if not present(m)]


def default_asr() -> str:
    """settings.json (installed version, written by setup.html), else analyze.py's default."""
    try:
        sys.path.insert(0, str(ROOT))
        from karastrum import paths

        if paths.is_installed():
            v = paths.load_settings().get("asr_model")
            if v in ASR_MODELS:
                return v
    except Exception:  # noqa: BLE001 - only a default
        pass
    return "large-v3"


# ------------------------------------------------------------------ downloads

class Fetcher:
    def __init__(self, machine: bool = False, retries: int = 8):
        self.machine = machine
        self.retries = retries
        self._out = threading.Lock()

    def say(self, line: str):
        with self._out:
            print(line, flush=True)

    def tag(self, line: str):
        if self.machine:
            self.say("@" + line)

    def log(self, line: str):
        self.say(line)

    # ---- one model
    def fetch(self, m: dict):
        if m["kind"] == "hf":
            self._hf(m)
        else:
            self._url(m)

    def _retry(self, what: str, fn):
        for attempt in range(1, self.retries + 1):
            try:
                return fn()
            except KeyboardInterrupt:
                raise
            except Exception as e:  # noqa: BLE001 - network errors of every library
                if isinstance(e, IntegrityError) or attempt == self.retries or not _network_error(e):
                    raise
                wait = min(60, 5 * attempt)
                self.log(f"  {what}: {type(e).__name__}: {str(e)[:160]} - {wait} 秒後重試（第 {attempt} 次）")
                time.sleep(wait)
        return None

    def _hf(self, m: dict):
        try:
            from huggingface_hub import hf_hub_download
        except ImportError:
            raise SystemExit("需要 huggingface_hub（請先安裝分析元件）") from None
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
        os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "30")
        for name, sha in m["files"].items():
            def one(name=name):
                try:
                    return hf_hub_download(m["repo"], name, revision="main", cache_dir=str(hf_cache()))
                except OSError as e:  # WinError 1314: no symlink privilege - the file is there, link once more
                    if getattr(e, "winerror", None) == 1314:
                        return hf_hub_download(m["repo"], name, revision="main", cache_dir=str(hf_cache()))
                    raise
            path = Path(self._retry(f"{m['repo']}/{name}", one))
            if sha:
                got = sha256_of(path)
                if got != sha:
                    self._drop_hf_file(m, name, path)
                    raise IntegrityError(f"{name} 的 SHA-256 不符（{got[:12]}…），已刪除，請重試")

    def _drop_hf_file(self, m: dict, name: str, path: Path):
        for p in {path, path.resolve()}:
            try:
                p.unlink()
            except OSError:
                pass

    def _url(self, m: dict):
        dest = torch_hub() / "checkpoints" / m["file"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        self._retry(m["file"], lambda: self._download(m["url"], part, m["size"]))
        got = sha256_of(part)
        if got != m["sha256"]:
            part.unlink(missing_ok=True)
            raise IntegrityError(f"{m['file']} 的 SHA-256 不符（{got[:12]}…），已刪除，請重試")
        os.replace(part, dest)

    def _download(self, url: str, part: Path, size: int):
        have = _size(part)
        if size and have == size:
            return
        if size and have > size:
            part.unlink()
            have = 0
        req = urllib.request.Request(url, headers={"User-Agent": UA, **({"Range": f"bytes={have}-"} if have else {})})
        try:
            r = urllib.request.urlopen(req, timeout=60)
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:  # nothing left to fetch (or a stale part file: start over)
                if size and have != size:
                    part.unlink()
                    raise ConnectionError("續傳位置不正確，重新下載") from None
                return
            raise
        with r:
            mode = "ab" if have and r.status == 206 else "wb"  # server ignored Range: start over
            with open(part, mode) as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
        if size and _size(part) != size:
            raise ConnectionError(f"下載不完整（{_size(part)}/{size} bytes）")

    # ---- many models, with a progress line every second
    def run(self, models: list[dict]) -> int:
        todo = [m for m in models if not present(m)]
        for m in models:
            if m not in todo:
                self.log(f"已下載：{m['label']}")
                self.tag(f"skip {m['id']}")
        total = sum(m["size"] for m in todo)
        self.tag(f"total {total}")
        if not todo:
            self.log("所有模型都已下載")
            return 0
        stop = threading.Event()

        def ticker():
            last = None
            while not stop.wait(1.0):
                done = sum(done_bytes(m) for m in todo)
                if done != last:
                    self.tag(f"progress {done} {total}")
                    last = done

        t = threading.Thread(target=ticker, daemon=True)
        t.start()
        failed = []
        try:
            for m in todo:
                self.log(f"下載：{m['label']}（約 {m['size'] / 2**20:,.0f} MB）" + (f"；{m['note']}" if m.get("note") else ""))
                self.tag(f"model {m['id']}")
                try:
                    self.fetch(m)
                except SystemExit as e:
                    self.tag(f"error {m['id']} {e}")
                    self.log(f"失敗：{m['label']}：{e}")
                    failed.append(m["id"])
                    break
                except Exception as e:  # noqa: BLE001 - report and go on with the next model
                    msg = f"{type(e).__name__}: {str(e)[:200]}"
                    self.tag(f"error {m['id']} {msg}")
                    self.log(f"失敗：{m['label']}：{msg}")
                    failed.append(m["id"])
                    continue
                self.tag(f"done {m['id']}")
                self.log(f"完成：{m['label']}")
        finally:
            stop.set()
            t.join(2)
            self.tag(f"progress {sum(done_bytes(m) for m in todo)} {total}")
        if failed:
            self.log(f"{len(failed)} 個模型沒有下載完成；再執行一次會從中斷處繼續")
            return 1
        return 0


class IntegrityError(RuntimeError):
    """A downloaded file is not the expected one (never retried silently)."""


def _network_error(e: BaseException) -> bool:
    """Worth retrying: connection / timeout / HTTP errors (requests' and urllib's are OSErrors too);
    not a file that cannot be loaded, a missing package, a bad hash ..."""
    import http.client

    if isinstance(e, (OSError, ConnectionError, TimeoutError, http.client.HTTPException)):
        return True
    return type(e).__module__.split(".")[0] in ("requests", "urllib3", "huggingface_hub", "httpx", "httpcore")


def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--asr", default="auto", choices=("auto",) + ASR_MODELS,
                    help="Whisper size (auto: the installed version's setting, else large-v3 like analyze.py)")
    ap.add_argument("--english", action="store_true", help="also the English alignment model")
    ap.add_argument("--strum", action="store_true",
                    help="also htdemucs_6s (strum analysis; otherwise downloaded on its first use)")
    ap.add_argument("--qwen", action="store_true",
                    help="also Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B (about 6.5 GB): a second transcript of "
                         "Chinese lyrics on a GPU with >= 7.5 GB (karastrum/qwen_asr_backend.py)")
    ap.add_argument("--only", nargs="+", choices=sorted(BY_ID), metavar="ID", help="just these models")
    ap.add_argument("--list", action="store_true", help="list the models and where they go")
    ap.add_argument("--check", action="store_true", help="print which models are present (JSON) and exit")
    ap.add_argument("--machine", action="store_true", help="@-prefixed progress lines (for setup_api.py)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    asr = default_asr() if args.asr == "auto" else args.asr
    models = select(asr, args.english, args.only, strum=args.strum, qwen=args.qwen)
    if args.check:
        print(json.dumps({m["id"]: present(m) for m in MODELS}))
        return 0
    if args.list:
        print(f"Hugging Face: {hf_cache()}\ntorch hub:    {torch_hub()}")
        for m in MODELS:
            mark = "*" if m in models else " "
            print(f" {mark} {m['id']:<17} {m['size'] / 2**20:>7,.0f} MB  {'已下載' if present(m) else '未下載'}  {m['label']}")
        print("(* = selected)")
        return 0
    return Fetcher(machine=args.machine).run(models)


if __name__ == "__main__":
    sys.exit(main())
