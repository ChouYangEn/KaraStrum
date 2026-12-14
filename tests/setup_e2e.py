"""End-to-end test of the installed version's setup / about pages (setup.html, about.html) and APIs.

    python tests/setup_e2e.py [--port 8796] [--keep]             own throw-away "installed" copy
    python tests/setup_e2e.py --url http://127.0.0.1:PORT [--song SLUG]   pages of a running KaraStrum
                                                                (packaging/smoke_test.ps1 uses this)

Default mode copies the program (server.py, pages, karastrum/, tools/) into a temp folder whose
name has Chinese characters and spaces, adds a packaging/ folder like the installer's but with a
tiny local wheel instead of PyPI (requirements-base.txt: --no-index --find-links + a hash), and
starts server.py from there with KARASTRUM_MODE=installed, KARASTRUM_LOCAL / KARASTRUM_DATA in the
temp folder and KARASTRUM_CONTROL_TOKEN set. Nothing is downloaded; the real %LOCALAPPDATA% and
Documents are never touched. Checks:
  - API: status / estimate / plan validation (400), cu126 refused without an NVIDIA card, same-origin
    rules (403), POST /api/quit token (403 / 200 + the server exits), static whitelist, CSP hashes
  - the optional htdemucs_6s (strum analysis): not needed for models_ok, downloaded only with "strum"
  - setup.html (headless Chrome): hardware, CPU-only choice with KARASTRUM_FAKE_GPU=none, the NVIDIA
    choice with a fake GPU, live estimate, the 吉他刷法分析模型 checkbox (off by default), the "base" install job end to end (venv creation + pip
    with --require-hashes from the local wheel + the self-check), progress, per-step results + log,
    state afterwards; 重新檢查 with a failing item: the job fails, the item and its reason are listed,
    "ready" is false. The staged copy's tools/selfcheck.py is a stand-in (the dummy env has no
    yt-dlp / PyTorch): the real one runs in packaging/smoke_test.ps1 and tests/packaging_test.py.
  - a PC without the Microsoft Visual C++ runtime (KARASTRUM_FAKE_VCRT=missing): the setup page links Microsoft's
    installer and an analysis install stops at once, before downloading anything
  - about.html: version, license text, models, packages, notices (404 message in a dev copy)
  - index.html: 設定 link, the "components missing" banner in installed mode
  - update check (no network: KARASTRUM_UPDATE_CHECK=0 and a seeded update.json): the home page banner with the
    release / installer links, dismissing it sticks; setup.html's 程式更新 section (karastrum/update.py)
  - 390 px / 1280 px without horizontal overflow, no severe console errors (CSP)
--url mode only browses: index / setup / about (+ player with --song) on the running server.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=0, help="default: a free port")
ap.add_argument("--url")
ap.add_argument("--song")
ap.add_argument("--keep", action="store_true", help="keep the temp folder")
args = ap.parse_args()
fails: list[str] = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)
    if not cond:
        fails.append(name)


def free_port() -> int:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def request(port, method, path, body=None, headers=None, raw=None, timeout=30):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    h = dict(headers or {})
    data = raw
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        h.setdefault("Content-Type", "application/json")
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    b = r.read()
    try:
        j = json.loads(b.decode("utf-8"))
    except ValueError:
        j = None
    return r.status, j, b, dict(r.getheaders())


def make_driver():
    from selenium import webdriver

    opt = webdriver.ChromeOptions()
    opt.add_argument("--headless=new")
    opt.add_argument("--window-size=1280,1000")
    opt.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    return webdriver.Chrome(options=opt)


def severe(drv) -> list[str]:
    try:
        return [e["message"] for e in drv.get_log("browser") if e["level"] == "SEVERE"
                and "favicon" not in e["message"]]
    except Exception:  # noqa: BLE001
        return []


def wait(drv, code, timeout=20.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            v = drv.execute_script(code)
            if v:
                return v
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.2)
    return None


def no_overflow(drv, width) -> bool:
    drv.set_window_size(width, 900)
    time.sleep(0.4)
    return drv.execute_script("return document.documentElement.scrollWidth <= window.innerWidth + 1")


# ------------------------------------------------------------------ --url: browse a running server

def browse(base: str, song: str | None):
    drv = make_driver()
    try:
        drv.get(base + "/index.html")
        check("index: 設定 link", wait(drv, "return !!document.querySelector('header nav a[href=\"setup.html\"]')"))
        check("index: library loaded", wait(drv, "return document.querySelectorAll('#lib .card').length > 0 || "
                                                 "!!document.querySelector('#lib .empty, #lib .addCard')"))
        st = wait(drv, "return fetch('/api/setup/status').then(r => r.json())")
        if st:
            time.sleep(0.5)
            shown = drv.execute_script("return !document.querySelector('#setupBanner').hidden")
            check("index: setup banner matches readiness", shown == (st["installed"] and not st["ready"]),
                  f"ready={st['ready']} shown={shown}")
        drv.get(base + "/setup.html")
        check("setup: hardware shown", wait(drv, "return document.querySelector('#hw dt') && "
                                                 "document.querySelector('#hw').textContent.includes('顯示卡')"))
        check("setup: chips", wait(drv, "return document.querySelectorAll('#chips .chip').length === 4"))
        check("setup: estimate", wait(drv, "return document.querySelector('#est').textContent.length > 3"))
        drv.get(base + "/about.html")
        check("about: version", wait(drv, "return /\\d+\\.\\d+/.test(document.querySelector('#ver').textContent)"))
        check("about: packages listed", wait(drv, "return document.querySelectorAll('#pkgs tr').length > 1"))
        check("about: models listed", wait(drv, "return document.querySelectorAll('#models tr').length >= 7"))
        if song:
            q = f"?audio=/library/{song}/{song}.mp3&timeline=/library/{song}/{song}.timeline.json"
            drv.get(base + "/player.html" + q)
            check("player: timeline loaded from the library", wait(drv, "return typeof TL !== 'undefined' && !!TL && "
                                                                       "document.querySelectorAll('.bar').length > 0", 30))
            drv.get(base + "/show.html" + q)
            check("show: page loads", wait(drv, "return document.readyState === 'complete'"))
        errs = severe(drv)
        check("no severe console errors", not errs, "; ".join(errs)[:300])
    finally:
        drv.quit()


# ------------------------------------------------------------------ default: own installed copy

def dummy_wheel(dest: Path) -> tuple[Path, str]:
    """A minimal pure-Python wheel (karastrum-dummy 0.1) and its sha256."""
    name, ver = "karastrum_dummy", "0.1"
    files = {f"{name}/__init__.py": b"VALUE = 42\n",
             f"{name}-{ver}.dist-info/METADATA": b"Metadata-Version: 2.1\nName: karastrum-dummy\nVersion: 0.1\n"
                                                b"License: MIT\n",
             f"{name}-{ver}.dist-info/WHEEL": b"Wheel-Version: 1.0\nGenerator: setup_e2e\nRoot-Is-Purelib: true\n"
                                             b"Tag: py3-none-any\n"}
    record = []
    for k, v in files.items():
        dig = base64.urlsafe_b64encode(hashlib.sha256(v).digest()).rstrip(b"=").decode()
        record.append(f"{k},sha256={dig},{len(v)}")
    record.append(f"{name}-{ver}.dist-info/RECORD,,")
    files[f"{name}-{ver}.dist-info/RECORD"] = ("\n".join(record) + "\n").encode()
    p = dest / f"{name}-{ver}-py3-none-any.whl"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    p.write_bytes(buf.getvalue())
    return p, hashlib.sha256(p.read_bytes()).hexdigest()


FAKE_SELFCHECK = r'''"""Stand-in for tools/selfcheck.py (tests/setup_e2e.py): selfcheck_mode.txt next to it says pass / fail."""
import json, sys
from pathlib import Path
mode = (Path(__file__).with_name("selfcheck_mode.txt").read_text() if Path(__file__).with_name("selfcheck_mode.txt").exists()
        else "pass").strip()
items = [("import:yt_dlp", "import", "import yt_dlp", True), ("native:ffmpeg", "native", "ffmpeg 執行檔可以執行", True),
         ("import:torch", "import", "import torch（PyTorch）", mode != "fail")]
for cid, group, label, ok in items:
    print("@check " + json.dumps({"id": cid, "group": group, "label": label, "ok": ok, "detail": "" if not ok else "1.0",
                                  "error": "" if ok else "ImportError: DLL load failed while importing _C (fake)",
                                  "trace": "" if ok else "Traceback (fake)", "seconds": 0.1}, ensure_ascii=False), flush=True)
print("@summary " + json.dumps({"ok": mode != "fail", "python": sys.version.split()[0]}), flush=True)
sys.exit(0 if mode != "fail" else 1)
'''


def stage(tmp: Path) -> Path:
    app = tmp / "KaraStrum 程式" / "app"
    app.mkdir(parents=True)
    for f in ["server.py", "analyze.py", "LICENSE.md", "launcher.pyw"] + [p.name for p in ROOT.glob("*.html")]:
        shutil.copy2(ROOT / f, app / f)
    for d in ("karastrum", "tools"):
        shutil.copytree(ROOT / d, app / d, ignore=shutil.ignore_patterns("__pycache__"))
    (app / "tools" / "selfcheck.py").write_text(FAKE_SELFCHECK, encoding="utf-8")
    pk = app / "packaging"
    wheels = tmp / "wheels 輪子"
    pk.mkdir()
    wheels.mkdir()
    whl, sha = dummy_wheel(wheels)
    (pk / "requirements-base.txt").write_text(
        f'--no-index\n--find-links "{wheels.as_posix()}"\nkarastrum-dummy==0.1 --hash=sha256:{sha}\n', encoding="utf-8")
    (pk / "requirements-analysis.txt").write_text("whisperx==3.8.6 --hash=sha256:" + "0" * 64 + "\n", encoding="utf-8")
    for v in ("cpu", "cu126"):
        (pk / f"requirements-torch-{v}.txt").write_text(f"torch==2.8.0+{v} --hash=sha256:" + "0" * 64 + "\n",
                                                        encoding="utf-8")
    comp = {"lock": "test", "base": {"packages": 1, "download": whl.stat().st_size},
            "analysis": {"packages": 1, "download": 260 << 20},
            "torch": {"cpu": {"index": "https://download.pytorch.org/whl/cpu", "download": 600 << 20},
                      "cu126": {"index": "https://download.pytorch.org/whl/cu126", "download": 2800 << 20}}}
    (pk / "components.json").write_text(json.dumps(comp), encoding="utf-8")
    return app


def start_server(app: Path, tmp: Path, port: int, gpu: str, token: str, **extra):
    env = dict(os.environ, KARASTRUM_MODE="installed", KARASTRUM_LOCAL=str(tmp / "本機 資料" / "KaraStrum"),
               KARASTRUM_DATA=str(tmp / "文件 資料夾" / "KaraStrum"), KARASTRUM_FAKE_GPU=gpu,
               KARASTRUM_CONTROL_TOKEN=token, PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               KARASTRUM_UPDATE_CHECK="0", **extra)  # never ask GitHub from a test
    for k in ("KARASTRUM_LIBRARY", "AUTOSTRUM_LIBRARY", "AUTOSTRUM_DATA", "AUTOSTRUM_LOCAL", "AUTOSTRUM_MODE", "HF_HOME", "TORCH_HOME", "HF_HUB_CACHE"):
        env.pop(k, None)
    log = open(tmp / f"server-{port}.log", "w", encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-u", str(app / "server.py"), "--port", str(port), "--quiet"],
                         cwd=str(app), env=env, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            if request(port, "GET", "/api/library", timeout=2)[0] == 200:
                return p
        except OSError:
            pass
        time.sleep(0.2)
    raise SystemExit(f"server did not start (see {tmp / f'server-{port}.log'})")


def stop(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()


def own(port: int):
    tmp = Path(tempfile.mkdtemp(prefix="karastrum setup 測試 "))
    app = stage(tmp)
    token = "t0k3n-" + os.urandom(6).hex()
    local = tmp / "本機 資料" / "KaraStrum"
    srv = start_server(app, tmp, port, "none", token)
    base = f"http://127.0.0.1:{port}"
    try:
        # ---- API
        st, j, _, h = request(port, "GET", "/api/setup/status")
        check("status 200, installed, can_install", st == 200 and j["installed"] and j["can_install"])
        check("no NVIDIA -> CPU + Whisper medium recommended",
              j["hardware"]["gpu"] is None and j["hardware"]["recommend"] == {"variant": "cpu", "asr": "medium"})
        check("base component missing", j["components"]["base"]["state"] == "missing")
        check("models listed with sizes", len(j["models"]) >= 7 and all(m["size"] > 0 for m in j["models"]))
        check("models go to KARASTRUM_LOCAL (nothing there yet)", not any(m["present"] for m in j["models"]))
        st, j, _, _ = request(port, "POST", "/api/setup/estimate", {"components": ["base", "analysis", "models"]})
        ids = [s["id"] for s in (j or {}).get("steps", [])]
        check("estimate: env, base, torch, analysis, models (the self-check downloads nothing)",
              ids == ["env", "base", "torch", "analysis", "models"], str(ids))
        check("status: no self-check yet, not ready", j is not None and request(port, "GET", "/api/setup/status")[1]["check"]
              is None)
        st, _, _, _ = request(port, "POST", "/api/setup/check", {"x": 1})
        check("check with a body -> 400", st == 400)
        st, _, _, _ = request(port, "POST", "/api/setup/check", {}, headers={"Origin": "http://evil.example"})
        check("check from another origin -> 403", st == 403)
        check("estimate: CPU packages + models < 4.5 GB", j and j["download"] < 4.5 * 2**30, str(j and j["download"]))
        m6 = next((m for m in request(port, "GET", "/api/setup/status")[1]["models"] if m["id"] == "htdemucs_6s"), None)
        e0 = request(port, "POST", "/api/setup/estimate", {"components": ["models"]})[1]
        e1 = request(port, "POST", "/api/setup/estimate", {"components": ["models"], "strum": True})[1]
        check("htdemucs_6s optional: not needed, downloaded only with strum (its size more)",
              m6 and not m6["needed"] and m6["group"] == "strum" and e1["download"] - e0["download"] == m6["size"],
              f"{m6} {e0 and e0['download']} {e1 and e1['download']}")
        for body, name in [({"components": ["x"]}, "unknown component"), ({"components": []}, "empty"),
                           ({"components": ["base"], "variant": "rocm"}, "unknown variant"),
                           ({"components": ["base"], "asr": "tiny"}, "unknown asr"),
                           ({"components": ["base"], "english": "yes"}, "english not bool"),
                           ({"components": ["base"], "strum": 1}, "strum not bool"),
                           ({"components": ["base"], "cmd": "calc"}, "extra field"),
                           ({"components": ["analysis"], "variant": "cu126"}, "cu126 without NVIDIA")]:
            st, j, _, _ = request(port, "POST", "/api/setup/install", body)
            check(f"install rejects {name} (400)", st == 400, f"{st} {j}")
        st, _, _, _ = request(port, "POST", "/api/setup/install", {"components": ["base"]},
                              headers={"Origin": "http://evil.example"})
        check("install from another origin -> 403", st == 403)
        st, _, _, _ = request(port, "POST", "/api/setup/install", raw=b'{"components":["base"]}',
                              headers={"Content-Type": "text/plain"})
        check("install with text/plain -> 415", st == 415)
        st, _, _, _ = request(port, "GET", "/api/setup/status", headers={"Origin": "http://evil.example"})
        check("status from another origin -> 403", st == 403)
        st, _, _, _ = request(port, "GET", "/api/setup/status", headers={"Sec-Fetch-Site": "cross-site"})
        check("status cross-site -> 403", st == 403)
        st, _, _, _ = request(port, "GET", "/api/setup/status?x=1")
        check("status with a query -> 400", st == 400)
        st, j, _, _ = request(port, "POST", "/api/setup/open", {"what": "C:\\Windows"})
        check("open: only fixed folders (400)", st == 400)
        st, _, _, _ = request(port, "POST", "/api/quit", {})
        check("quit without token -> 403", st == 403)
        st, _, _, _ = request(port, "POST", "/api/quit", {}, headers={"X-KaraStrum-Control": token + "x"})
        check("quit with a wrong token -> 403", st == 403)
        st, _, b, h = request(port, "GET", "/api/about/license")
        check("about/license is text", st == 200 and h.get("Content-Type", "").startswith("text/plain")
              and b"PolyForm" in b)
        st, j, _, _ = request(port, "GET", "/api/about/notices")
        check("about/notices 404 in a copy without THIRD-PARTY-NOTICES.txt", st == 404 and "開發版" in j["error"])
        for page in ("/setup.html", "/about.html"):
            st, _, b, h = request(port, "GET", page)
            check(f"{page} served with a hash-only CSP", st == 200 and "'sha256-" in h.get("Content-Security-Policy", "")
                  and "unsafe-inline" not in h["Content-Security-Policy"].split("script-src")[1].split(";")[0])
        for p in ("/launcher.pyw", "/packaging/components.json", "/tools/fetch_models.py", "/karastrum/setup_api.py"):
            check(f"{p} not served", request(port, "GET", p)[0] == 404)

        # ---- update check: a known newer release (seeded; the server never goes online here)
        rel = "https://github.com/ChouYangEn/KaraStrum/releases"
        local.mkdir(parents=True, exist_ok=True)
        (local / "update.json").write_text(json.dumps({"schema": 1, "checked": time.time(), "status": "ok", "error": None, "release": {
            "latest": "9.9.9", "tag": "v9.9.9", "url": rel + "/tag/v9.9.9", "notes_url": rel + "/tag/v9.9.9", "name": "KaraStrum 9.9.9",
            "notes": "<img src=x onerror=alert(1)>", "published": None,
            "installer": {"name": "KaraStrum-Setup-9.9.9.exe", "url": rel + "/download/v9.9.9/KaraStrum-Setup-9.9.9.exe", "size": 1},
            "sha256": {"name": "KaraStrum-Setup-9.9.9.exe.sha256", "url": rel + "/download/v9.9.9/KaraStrum-Setup-9.9.9.exe.sha256", "size": 1}}}),
            encoding="utf-8")
        st, j, _, _ = request(port, "GET", "/api/update")
        check("update: GET /api/update reads the last check (banner, auto off by KARASTRUM_UPDATE_CHECK=0)",
              st == 200 and j["banner"] and j["latest"] == "9.9.9" and j["auto"] is False, str(j)[:200])

        # ---- browser
        drv = make_driver()
        try:
            drv.get(base + "/index.html")
            check("index: setup banner in installed mode", wait(drv, "return !document.querySelector('#setupBanner').hidden"))
            check("index: update banner with the new version", wait(drv, "return !document.querySelector('#updBanner').hidden"
                                                                    " && document.querySelector('#updT').textContent.includes('9.9.9')"))
            links = drv.execute_script("return [...document.querySelectorAll('#updLinks a')].map(a => [a.href, a.target, a.rel])")
            check("index: release page + installer + SHA-256 links, new tab, noopener",
                  [x[0] for x in links] == [rel + "/tag/v9.9.9", rel + "/download/v9.9.9/KaraStrum-Setup-9.9.9.exe",
                                            rel + "/download/v9.9.9/KaraStrum-Setup-9.9.9.exe.sha256"]
                  and all(x[1] == "_blank" and "noopener" in x[2] for x in links), str(links))
            check("index: 390 px no horizontal overflow with the update banner", no_overflow(drv, 390))
            drv.set_window_size(1280, 1000)
            drv.execute_script("document.querySelector('#updX').click()")
            check("index: × hides the banner", wait(drv, "return document.querySelector('#updBanner').hidden"))
            def dismissed_saved(timeout=5.0):  # the × posts /api/update/dismiss: wait for the server to write it
                end = time.time() + timeout
                while time.time() < end:
                    try:
                        if json.loads((local / "update.json").read_text("utf-8")).get("dismissed") == "9.9.9":
                            return True
                    except (OSError, ValueError):
                        pass
                    time.sleep(0.1)
                return False

            check("update: dismissed version kept in update.json", dismissed_saved())
            drv.get(base + "/index.html")
            wait(drv, "return !document.querySelector('#setupBanner').hidden")
            time.sleep(0.5)
            check("index: dismissed banner stays away after a reload", drv.execute_script("return document.querySelector('#updBanner').hidden"))
            drv.get(base + "/setup.html")
            check("setup: 程式更新 shows the version and the new release",
                  wait(drv, "return document.querySelector('#updCur').textContent !== '–' && "
                            "document.querySelector('#updOk').textContent.includes('9.9.9')"))
            check("setup: installer link in 程式更新", drv.execute_script(
                "return [...document.querySelectorAll('#updOk a')].some(a => a.href.endsWith('/KaraStrum-Setup-9.9.9.exe'))"))
            check("setup: auto-check switch usable in the installed version, off (KARASTRUM_UPDATE_CHECK=0)", drv.execute_script(
                "const c = document.querySelector('#updAuto'); return !c.disabled && !c.checked"))
            check("index: 設定 link", bool(drv.execute_script(
                "return document.querySelector('header nav a[href=\"setup.html\"]')")))
            drv.get(base + "/setup.html")
            check("setup: hardware says no NVIDIA", wait(drv, "return document.querySelector('#hw').textContent"
                                                               ".includes('沒有偵測到 NVIDIA')"))
            check("setup: NVIDIA option disabled, CPU chosen", wait(drv, "return document.querySelector("
                  "'input[name=variant][value=cu126]').disabled && document.querySelector("
                  "'input[name=variant][value=cpu]').checked"))
            check("setup: medium chosen", drv.execute_script(
                "return document.querySelector('input[name=asr][value=medium]').checked"))
            check("setup: estimate shown", wait(drv, "return document.querySelector('#est').textContent.includes('預計下載')"))
            check("setup: 吉他刷法分析模型 unchecked by default, htdemucs_6s not in the model list",
                  wait(drv, "return document.querySelector('#modelList li') !== null")
                  and drv.execute_script("return !document.querySelector('#cStrum').checked && "
                                         "![...document.querySelectorAll('#modelList li')].some(l => l.textContent.includes('htdemucs_6s'))"))
            drv.execute_script("const c = document.querySelector('#cStrum'); c.checked = true; c.dispatchEvent(new Event('change'))")
            check("setup: ticking it lists htdemucs_6s", wait(drv, "return [...document.querySelectorAll('#modelList li')]"
                                                                  ".some(l => l.textContent.includes('htdemucs_6s'))"))
            drv.execute_script("const c = document.querySelector('#cStrum'); c.checked = false; c.dispatchEvent(new Event('change'))")
            check("setup: 1280 px no horizontal overflow", no_overflow(drv, 1280))
            check("setup: 390 px no horizontal overflow", no_overflow(drv, 390))
            drv.set_window_size(1280, 1000)
            # only the base component (the local dummy wheel): env creation + pip --require-hashes
            drv.execute_script("document.querySelector('#cAna').checked = false;"
                               "document.querySelector('#cModels').checked = false;"
                               "document.querySelector('#cBase').dispatchEvent(new Event('change'))")
            wait(drv, "return !document.querySelector('#installBtn').disabled")
            drv.execute_script("document.querySelector('#installBtn').click()")
            check("setup: job shown", wait(drv, "return !document.querySelector('#job').hidden"))
            done = wait(drv, "return document.querySelector('#installOk').textContent || "
                             "document.querySelector('#installErr').textContent", 240)
            check("setup: base installed (venv + hashed local wheel)", done and "完成" in done, str(done))
            check("setup: log shows pip", "karastrum-dummy" in drv.execute_script(
                "return document.querySelector('#log').textContent"))
            check("setup: chip says installed", wait(drv, "return [...document.querySelectorAll('#chips .chip.ok')]"
                                                          ".some(c => c.textContent.includes('基本元件'))"))
            check("setup: step results listed (env, base, self-check ok)", wait(drv, "return [...document.querySelectorAll("
                  "'#jobSteps li.ok')].map(l => l.textContent).join('|').includes('自我檢查')"))
            check("setup: self-check passed items listed", wait(drv, "return document.querySelectorAll('#checkPass li.ok').length"
                                                                     " === 3 && !document.querySelector('#checkFail li')"))
            check("setup: self-check chip ok", wait(drv, "return [...document.querySelectorAll('#chips .chip.ok')]"
                                                         ".some(c => c.textContent.includes('自我檢查'))"))
            # a broken environment: 重新檢查 fails the job and names the item + its reason
            (app / "tools" / "selfcheck_mode.txt").write_text("fail", encoding="utf-8")
            drv.execute_script("document.querySelector('#checkBtn').click()")
            err = wait(drv, "return document.querySelector('#installErr').textContent", 120)
            check("setup: failed self-check fails the job (not 完成)", err and "沒有通過" in err and "import torch" in err,
                  str(err))
            check("setup: failed item + reason listed", wait(drv, "return [...document.querySelectorAll('#checkFail li.bad')]"
                  ".some(l => l.textContent.includes('import torch') && l.textContent.includes('DLL load failed'))"))
            check("setup: self-check chip says 未通過", wait(drv, "return [...document.querySelectorAll('#chips .chip.bad')]"
                                                              ".some(c => c.textContent.includes('自我檢查'))"))
            stj = request(port, "GET", "/api/setup/status")[1]
            check("status: check failed, not ready, base still usable", stj["check"]["ok"] is False and not stj["ready"]
                  and stj["base_ready"] and stj["check"]["failed"] == 1)
            check("traceback in setup.log, not in the status", "Traceback (fake)" in (local / "logs" / "setup.log").read_text(
                "utf-8") and "trace" not in json.dumps(stj["check"]))
            drv.get(base + "/index.html")
            check("index: banner still points to 設定 (analysis not installed)", wait(drv, "return !document.querySelector("
                  "'#setupBanner').hidden && document.querySelector('#setupBannerT').textContent.includes('分析元件尚未安裝')"))
            (app / "tools" / "selfcheck_mode.txt").write_text("pass", encoding="utf-8")
            drv.get(base + "/setup.html")
            wait(drv, "return !document.querySelector('#checkBtn').disabled && document.querySelectorAll('#checkFail li').length")
            drv.execute_script("document.querySelector('#checkBtn').click()")
            ok = wait(drv, "return document.querySelector('#installOk').textContent", 120)
            check("setup: 重新檢查 passes again", ok and "自我檢查全部通過" in ok, str(ok))
            check("env created in KARASTRUM_LOCAL", (local / "env" / "pyvenv.cfg").is_file())
            check("settings.json written", json.loads((local / "settings.json").read_text("utf-8"))["asr_model"] == "medium")
            check("settings.json carries its schema version (karastrum/migrate.py)",
                  json.loads((local / "settings.json").read_text("utf-8")).get("schema") == 2)
            check("setup.log written", (local / "logs" / "setup.log").is_file())
            drv.get(base + "/about.html")
            check("about: version", wait(drv, "return /\\d+\\.\\d+/.test(document.querySelector('#ver').textContent)"))
            check("about: installed packages from the env", wait(drv, "return [...document.querySelectorAll('#pkgs td')]"
                                                                      ".some(td => td.textContent === 'karastrum-dummy')"))
            check("about: models", wait(drv, "return document.querySelectorAll('#models tr').length >= 7"))
            drv.execute_script("document.querySelector('#licD').open = true")
            check("about: license text", wait(drv, "return document.querySelector('#licTxt').textContent.includes('PolyForm')"))
            check("about: 390 px no horizontal overflow", no_overflow(drv, 390))
            errs = severe(drv)
            check("no severe console errors (CSP)", not errs, "; ".join(errs)[:300])
        finally:
            drv.quit()
        st, j, _, _ = request(port, "GET", "/api/setup/status")
        check("status: base ok after install", j["components"]["base"]["state"] == "ok")

        # ---- a fake NVIDIA card: the GPU build is offered
        p2 = free_port()
        srv2 = start_server(app, tmp, p2, "NVIDIA GeForce RTX 3060|560.94|12288", token)
        try:
            st, j, _, _ = request(p2, "GET", "/api/setup/status")
            check("fake RTX 3060 -> cu126 + large-v3", j["hardware"]["recommend"] == {"variant": "cu126", "asr": "large-v3"})
            st, j, _, _ = request(p2, "POST", "/api/setup/estimate", {"components": ["analysis"], "variant": "cu126"})
            check("estimate cu126 accepted", st == 200 and any(s["id"] == "torch" for s in j["steps"]))
        finally:
            stop(srv2)
        p3 = free_port()
        srv3 = start_server(app, tmp, p3, "NVIDIA GeForce GTX 1050|472.12|4096", token)
        try:
            st, j, _, _ = request(p3, "GET", "/api/setup/status")
            check("old driver -> CPU", j["hardware"]["gpu"] is None and j["hardware"]["old_driver"])
        finally:
            stop(srv3)
        # ---- a PC without the Microsoft Visual C++ runtime: said up front, the analysis install stops before downloading
        p4 = free_port()
        srv4 = start_server(app, tmp, p4, "none", token, KARASTRUM_FAKE_VCRT="missing")
        try:
            st, j, _, _ = request(p4, "GET", "/api/setup/status")
            check("no VC++ runtime: status says so", j["hardware"]["vcrt"]["ok"] is False
                  and j["hardware"]["vcrt"]["url"].startswith("https://aka.ms/"))
            st, j, _, _ = request(p4, "POST", "/api/setup/install", {"components": ["analysis"], "variant": "cpu"})
            jid = (j or {}).get("job")
            for _ in range(100):
                v = request(p4, "GET", f"/api/jobs/{jid}")[1]
                if v and v["status"] in ("done", "error", "cancelled"):
                    break
                time.sleep(0.2)
            check("no VC++ runtime: analysis install fails at once, naming it", v and v["status"] == "error"
                  and "Visual C++" in (v.get("error") or "") and not (local / "cache" / "pip").exists(), str(v and v.get("error")))
            drv = make_driver()
            try:
                drv.get(f"http://127.0.0.1:{p4}/setup.html")
                check("no VC++ runtime: setup page shows the download link", wait(drv, "const n = document.querySelector("
                      "'#vcNote'); return n && !n.hidden && !!n.querySelector('a[href^=\"https://aka.ms/\"]')"))
            finally:
                drv.quit()
        finally:
            stop(srv4)

        # ---- quit with the launcher's token: the server exits by itself
        st, j, _, _ = request(port, "POST", "/api/quit", {}, headers={"X-KaraStrum-Control": token})
        check("quit with the token -> 200", st == 200)
        try:
            srv.wait(15)
            check("server exited after /api/quit", srv.returncode == 0, str(srv.returncode))
        except subprocess.TimeoutExpired:
            check("server exited after /api/quit", False)
    finally:
        stop(srv)
        if args.keep:
            print("kept:", tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


if args.url:
    browse(args.url.rstrip("/"), args.song)
else:
    own(args.port or free_port())
print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAIL: ' + '; '.join(fails)}")
sys.exit(1 if fails else 0)
