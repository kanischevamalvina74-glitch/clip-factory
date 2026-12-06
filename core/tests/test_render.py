import json
import subprocess

from PIL import Image
import io

from clipfactory.config import BrandSettings
from clipfactory.render import ffmpeg_exe, preview_png, render_video
from clipfactory.script import Script


def probe(path):
    """Читает параметры видео через ffmpeg -i (ffprobe может отсутствовать)."""
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True)
    return r.stderr.decode("utf-8", "replace")


def test_render_two_scene_mp4(tmp_path, good_script):
    script = Script.model_validate(good_script)
    seen = []
    out = render_video(script, BrandSettings(), tmp_path / "out.mp4", progress=seen.append)
    assert out.is_file() and out.stat().st_size > 10_000
    info = probe(out)
    assert "h264" in info
    assert "1080x1920" in info
    assert "30 fps" in info
    assert "Duration: 00:00:04" in info
    assert seen and seen[-1] == 1.0


def test_render_with_music(tmp_path, good_script):
    music = tmp_path / "m.wav"
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    str(music)], check=True)
    script = Script.model_validate(good_script)
    out = render_video(script, BrandSettings(), tmp_path / "m.mp4", music=music, scale=0.25)
    info = probe(out)
    assert "Audio: aac" in info


def test_preview_png_all_templates():
    for tpl, extra in [("title", {}), ("bullets", {"items": ["а", "б"]}), ("bar_chart", {"items": ["x: 1"]}),
                       ("quote", {"subtext": "Автор"}), ("cta", {}), ("icon_text", {"icon": "star"})]:
        sc = Script.model_validate({"title": "t", "scenes": [{"template": tpl, "text": "Привет, мир", **extra}]})
        png = preview_png(sc.scenes[0], BrandSettings(), scale=0.25)
        im = Image.open(io.BytesIO(png))
        assert im.size == (270, 480)


def test_piper_python_module_fallback(monkeypatch, tmp_path):
    from clipfactory import tts as tts_mod
    model = tmp_path / "v.onnx"
    model.write_bytes(b"x")
    monkeypatch.setattr(tts_mod.shutil, "which", lambda *_: None)
    monkeypatch.setattr(tts_mod.PiperTTS, "_module", staticmethod(lambda: True))
    engine = tts_mod.PiperTTS("нет-такого-piper", str(model))
    assert engine.available()
    assert engine._cmd()[1:] == ["-m", "piper"]


# ---------- параллельный рендер кадров ----------
def _frames_md5(path):
    import hashlib
    r = subprocess.run([ffmpeg_exe(), "-loglevel", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return hashlib.md5(r.stdout).hexdigest()


def test_parallel_render_matches_serial(tmp_path, monkeypatch, good_script):
    """Кадры из пула потоков уходят в ffmpeg в том же порядке и те же самые, что и в одном потоке."""
    script = Script.model_validate(good_script)
    hashes = {}
    for n in ("1", "3"):
        monkeypatch.setenv("CLIPFACTORY_RENDER_THREADS", n)
        out = render_video(script, BrandSettings(), tmp_path / f"t{n}.mp4", scale=0.25)
        hashes[n] = _frames_md5(out)
    assert hashes["1"] == hashes["3"]


def test_render_threads_env(monkeypatch):
    from clipfactory.render import render_threads
    monkeypatch.setenv("CLIPFACTORY_RENDER_THREADS", "1")
    assert render_threads() == 1
    monkeypatch.setenv("CLIPFACTORY_RENDER_THREADS", "0")
    assert render_threads() == 1
    monkeypatch.setenv("CLIPFACTORY_RENDER_THREADS", "мусор")
    assert 1 <= render_threads() <= 8
    monkeypatch.delenv("CLIPFACTORY_RENDER_THREADS")
    assert 1 <= render_threads() <= 8


def test_parallel_render_cancel_stops_ffmpeg(tmp_path, monkeypatch, good_script):
    """Отмена из колбэка прогресса прерывает рендер в потоках, а не ждёт конца ролика."""
    import pytest

    class Stop(Exception):
        pass

    def cb(p):
        if p > 0.1:
            raise Stop()

    monkeypatch.setenv("CLIPFACTORY_RENDER_THREADS", "3")
    script = Script.model_validate(good_script)
    with pytest.raises(Stop):
        render_video(script, BrandSettings(), tmp_path / "c.mp4", scale=0.25, progress=cb)


def test_composite_layer_same_as_full_composite():
    from PIL import ImageDraw
    from clipfactory.render import composite_layer
    base = Image.new("RGBA", (200, 300), (10, 20, 30, 255))
    layer = Image.new("RGBA", (200, 300), (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse((40, 60, 120, 200), fill=(250, 100, 0, 140))
    a, b = base.copy(), base.copy()
    a.alpha_composite(layer)
    composite_layer(b, layer)
    assert a.tobytes() == b.tobytes()
    empty = base.copy()
    composite_layer(empty, Image.new("RGBA", (200, 300), (0, 0, 0, 0)))
    assert empty.tobytes() == base.tobytes()


# ---------- кэш устоявшихся слоёв ----------
def test_template_layer_cache_is_pixel_exact(monkeypatch):
    """Кэш слоя шаблона даёт те же кадры, что и рисование каждого кадра заново."""
    import hashlib
    from clipfactory import render
    from clipfactory.render import Ctx, render_frame
    from clipfactory.script import Scene
    scenes = [Scene.model_validate({"template": tp, "animation": an, "text": "Пять причин учить Python",
                                    "items": ["Быстро: 3", "Работа: 5.5", "ИИ: 7"], "subtext": "Автор",
                                    "duration_s": 3})
              for tp in ("title", "bullets", "bar_chart", "quote", "cta", "icon_text")
              for an in ("auto", "pop", "typewriter")]

    def run():
        ctx = Ctx(brand=BrandSettings(), scale=0.25, w=270, h=480)
        h = hashlib.md5()
        for i, s in enumerate(scenes):
            for k in range(0, 90, 2):
                h.update(render_frame(ctx, s, k / 30, 3, i * 3 + k / 30, len(scenes) * 3, i).tobytes())
        return h.hexdigest()

    cached = run()
    monkeypatch.setattr(render, "settle_time", lambda s: None)
    assert run() == cached


def test_settle_time_skips_endless_animations():
    from clipfactory.render import settle_time
    from clipfactory.script import Scene
    assert settle_time(Scene.model_validate({"template": "cta", "text": "x"})) is None
    assert settle_time(Scene.model_validate({"template": "icon_text", "text": "x"})) is None
    assert settle_time(Scene.model_validate({"template": "title", "text": "x"})) > 0


# ---------- видеокодек ----------
def test_pick_encoder_env_forces_cpu(monkeypatch):
    from clipfactory.render import SOFTWARE_ENCODER, pick_encoder
    monkeypatch.setenv("CLIPFACTORY_ENCODER", "libx264")
    assert pick_encoder() == SOFTWARE_ENCODER


def test_detect_encoder_falls_back_when_probe_fails(monkeypatch):
    from clipfactory import render

    class R:
        returncode = 0
        stdout = b" V....D h264_nvenc   NVIDIA NVENC\n V....D libx264  x264\n"

    monkeypatch.setattr(render.subprocess, "run", lambda *a, **k: R())
    monkeypatch.setattr(render, "_probe_encoder", lambda exe, enc: False)
    render._detect_encoder.cache_clear()
    try:
        assert render._detect_encoder("ffmpeg", "auto") == render.SOFTWARE_ENCODER
        monkeypatch.setattr(render, "_probe_encoder", lambda exe, enc: enc[0] == "h264_nvenc")
        render._detect_encoder.cache_clear()
        assert render._detect_encoder("ffmpeg", "auto")[0] == "h264_nvenc"
    finally:
        render._detect_encoder.cache_clear()


def test_broken_hw_encoder_falls_back_to_libx264(tmp_path, monkeypatch, good_script):
    """Если аппаратный кодек падает посреди рендера, ролик пересобирается на libx264."""
    from clipfactory import render
    bogus = ("h264_no_such_encoder", (), "yuv420p")
    monkeypatch.setattr(render, "pick_encoder", lambda: bogus)
    monkeypatch.setattr(render, "_broken_encoders", set())
    script = Script.model_validate(good_script)
    out = render_video(script, BrandSettings(), tmp_path / "hw.mp4", scale=0.25)
    assert out.is_file() and "h264" in probe(out)
    assert "h264_no_such_encoder" in render._broken_encoders


def test_cancel_is_not_retried_on_cpu(tmp_path, monkeypatch, good_script):
    import pytest
    from clipfactory import render
    from clipfactory.live.vram import Cancelled
    monkeypatch.setattr(render, "pick_encoder", lambda: ("h264_nvenc", (), "yuv420p"))
    calls = []

    def fake_encode(*a, **k):
        calls.append(k.get("encoder"))
        raise Cancelled()

    monkeypatch.setattr(render, "_encode", fake_encode)
    with pytest.raises(Cancelled):
        render_video(Script.model_validate(good_script), BrandSettings(), tmp_path / "x.mp4", scale=0.25)
    assert len(calls) == 1
