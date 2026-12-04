"""Проверка собранных программ: ядро, Piper и ffmpeg — так, как их запускает оболочка.

    python packaging/smoke_test.py [КОРЕНЬ]

КОРЕНЬ — папка с core/, piper/, bin/ (по умолчанию build/desktop; после установки —
папка установки). Скрипт:
  1) запускает clipfactory-core --selftest;
  2) поднимает ядро с временной папкой данных, ждёт /api/health и /api/modules;
  3) скачивает голос Ирины через API ядра и озвучивает фразу встроенным piper;
  4) рендерит короткий ролик с голосом (ffmpeg + libx264) и проверяет MP4.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
BASE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "desktop"
EXE = ".exe" if sys.platform == "win32" else ""
PORT = int(os.environ.get("CF_SMOKE_PORT", "8791"))
URL = f"http://127.0.0.1:{PORT}"
VOICE = "ru_RU-irina-medium"
# Без системного прокси: запросы идут только на 127.0.0.1.
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def req(method: str, path: str, body: dict | None = None, timeout: float = 30):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(URL + path, data=data, method=method,
                               headers={"Content-Type": "application/json"} if data else {})
    with LOCAL.open(r, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def wait(pred, timeout: float, what: str, step: float = 1.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            v = pred()
            if v:
                return v
        except Exception:  # noqa: BLE001
            pass
        time.sleep(step)
    raise SystemExit(f"Не дождались: {what} ({timeout:.0f} с)")


def main() -> None:
    core = BASE / "core" / f"clipfactory-core{EXE}"
    piper = BASE / "piper" / f"piper{EXE}"
    ffmpeg_dir = BASE / "bin"
    for p in (core, piper):
        if not p.is_file():
            raise SystemExit(f"Нет файла {p}")
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(ffmpeg_dir), str(piper.parent), env.get("PATH", "")])
    env["PYTHONIOENCODING"] = "utf-8"

    print("== selftest")
    subprocess.run([str(core), "--selftest"], env=env, check=True)
    ff = shutil.which("ffmpeg", path=env["PATH"])
    print("ffmpeg:", ff)
    if sys.platform == "win32" and not (ff and Path(ff).parent == ffmpeg_dir):
        raise SystemExit("ffmpeg.exe из bin/ не найден первым в PATH")

    data = Path(tempfile.mkdtemp(prefix="cf-smoke-"))
    env["CLIPFACTORY_DATA"] = str(data)
    env["CLIPFACTORY_PORT"] = str(PORT)
    log = open(data / "core.log", "wb")
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW, как в оболочке
    proc = subprocess.Popen([str(core)], env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
    try:
        t0 = time.time()
        h = wait(lambda: req("GET", "/api/health", timeout=3), 120, "ответ /api/health")
        print(f"== health за {time.time() - t0:.1f} с:", h["version"])
        mods = req("GET", "/api/modules")
        print("== модули:", [(m["id"], m["installed"]) for m in mods["modules"]], "frozen:", mods["frozen"])
        assert mods["frozen"] is True, "ядро должно быть собранным exe"
        assert "torch" in {m["id"] for m in mods["modules"]}
        assert "live" in {m["id"] for m in mods["modules"]}, "модуль «Живые сцены» должен быть в списке"
        live = req("GET", "/api/live/status")
        print("== живые сцены:", live["profile"], live["gpu"] or "без NVIDIA", "deps:", live["deps"])
        assert live["deps"] is False, "PyTorch/diffusers не должны входить в установщик"
        cloud = req("GET", "/api/cloud")
        print("== ключи облака хранятся в:", cloud["storage"])

        print("== персонаж по фото (OpenCV)")
        photo = (ROOT / "core" / "tests" / "data" / "astronaut.jpg").read_bytes()
        boundary = "cfsmoke"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.jpg\"\r\n"
                "Content-Type: image/jpeg\r\n\r\n").encode() + photo + f"\r\n--{boundary}--\r\n".encode()
        r = urllib.request.Request(URL + "/api/character/from-photo", data=body, method="POST",
                                   headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with LOCAL.open(r, timeout=120) as resp:
            ch = json.loads(resp.read().decode("utf-8"))
        print("персонаж:", sorted(ch)[:8])

        print("== голос", VOICE)
        req("POST", f"/api/voices/{VOICE}/download")
        wait(lambda: next(v for v in req("GET", "/api/voices")["catalog"] if v["id"] == VOICE)["installed"],
             600, "скачивание голоса", step=2)
        info = req("GET", "/api/voices")
        piper_eng = next(e for e in info["engines"] if e["id"] == "piper")
        print("piper найден ядром:", piper_eng["binary_found"])
        assert piper_eng["binary_found"], "ядро не видит piper"
        with LOCAL.open(f"{URL}/api/voices/{VOICE}/preview.wav?speed=1.00", timeout=180) as r:
            wav = r.read()
        print(f"превью голоса: {len(wav)} байт")
        assert wav[:4] == b"RIFF" and len(wav) > 20000, "piper не озвучил фразу"

        print("== рендер ролика с голосом")
        script = {"title": "Проверка установщика", "scenes": [
            {"template": "title", "duration_s": 2, "text": "Проверка установщика", "subtext": "Clip Factory"},
            {"template": "bar_chart", "duration_s": 2, "text": "Голос и видео", "items": ["Piper: 1", "ffmpeg: 1"]},
        ]}
        p = req("POST", "/api/projects", {"script": script})
        req("PUT", f"/api/projects/{p['id']}", {"audio": {"voice_id": VOICE}})
        req("POST", f"/api/projects/{p['id']}/render")

        def done():
            st = req("GET", f"/api/projects/{p['id']}")
            if st.get("status") == "error":
                raise SystemExit(f"Ошибка рендера: {st.get('error')}")
            return st if st.get("status") == "done" else None

        wait(done, 600, "рендер", step=2)
        with LOCAL.open(f"{URL}/api/projects/{p['id']}/video", timeout=60) as r:
            mp4 = r.read()
        print(f"MP4: {len(mp4)} байт")
        assert len(mp4) > 20000 and b"ftyp" in mp4[:64], "ролик не получился"
        print("== ОК")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        if proc.returncode not in (0, None) and os.environ.get("CI"):
            print("--- core.log (хвост) ---")
            print((data / "core.log").read_text("utf-8", "replace")[-4000:])


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        # Покажем журнал ядра при любой ошибке
        for d in Path(tempfile.gettempdir()).glob("cf-smoke-*"):
            lg = d / "core.log"
            if lg.exists():
                print(f"--- {lg} ---")
                print(lg.read_text("utf-8", "replace")[-6000:])
        raise
