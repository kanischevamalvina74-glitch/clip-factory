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
