"""Встроенные шаблоны «Моушн» (свои, написаны для Clip Factory; не из сторонних наборов).

HyperFrames рисует HTML-композицию: здесь она собирается из плана (plan.py) — каждый элемент
получает data-start/data-duration, а анимации — CSS @keyframes. HyperFrames перематывает
CSS-анимации покадрово от начала элемента, поэтому кадры одинаковы при каждом рендере.
Для Remotion те же шаблоны написаны на React в remotion_project/src/Motion.tsx.
"""
from __future__ import annotations

import html
import json

CATALOG: list[dict] = [
    {"id": "kinetic", "kind": "captions", "name": "Кинетические титры",
     "short": "Слова выскакивают по одному под голос, ключевые — цветом"},
    {"id": "highlight", "kind": "captions", "name": "Титры с плашкой",
     "short": "Фраза целиком, звучащее слово — на цветной плашке"},
    {"id": "hook", "kind": "title", "name": "Заголовок-хук",
     "short": "Крупный заголовок первой сцены: слова въезжают снизу, подчёркивание"},
    {"id": "endcard", "kind": "cta", "name": "Концовка с призывом",
     "short": "Затемнение, пульсирующая кнопка-призыв и строка-дисклеймер"},
    {"id": "swipe", "kind": "transition", "name": "Шторка", "short": "Цветная полоса проходит через склейку"},
    {"id": "flash", "kind": "transition", "name": "Вспышка", "short": "Короткая белая вспышка на склейке"},
]

CSS = r"""
@font-face{font-family:"CF Montserrat";src:url("fonts/Montserrat-Variable.ttf") format("truetype");font-weight:100 900}
html,body{margin:0;padding:0;background:transparent}
#root{position:relative;width:1080px;height:1920px;overflow:hidden;font-family:"CF Montserrat",Montserrat,Arial,sans-serif}
.clip{position:absolute;left:0;top:0;width:1080px;height:1920px;pointer-events:none}
.cap{display:flex;flex-wrap:wrap;justify-content:center;align-content:center;gap:0 26px;box-sizing:border-box;
  padding:0 var(--pad-r) 0 var(--pad-l);height:auto;top:var(--y);transform:translateY(-50%)}
.cap .w{display:inline-block;font-weight:900;font-size:var(--size);white-space:nowrap;line-height:1.12;color:var(--fg);
  -webkit-text-stroke:var(--ol) #000;paint-order:stroke fill;text-shadow:0 8px 18px rgba(0,0,0,.45);
  border-radius:18px;padding:0 10px}
.cap.kinetic .w{opacity:0;animation:cf-pop .32s cubic-bezier(.2,1.5,.35,1) both}
.cap.kinetic .w.key{color:var(--hl);font-size:calc(var(--size)*1.06)}
.cap.highlight{animation:cf-fade .18s ease-out both}
.cap.highlight .w{animation:cf-plate var(--d) linear both}
.cap.highlight .w.key{color:var(--hl)}
@keyframes cf-pop{0%{opacity:0;transform:translateY(34px) scale(.55)}60%{opacity:1}100%{opacity:1;transform:none}}
@keyframes cf-fade{from{opacity:0;transform:translateY(-46%)}to{opacity:1;transform:translateY(-50%)}}
@keyframes cf-plate{0%,100%{background:var(--accent);color:#fff;-webkit-text-stroke:0 #000}}
.hook{display:flex;flex-direction:column;align-items:center;justify-content:center;top:var(--top);height:auto;
  min-height:640px;left:60px;width:960px;
  box-sizing:border-box;padding:44px 0 40px;border-radius:40px;background:var(--plate);
  box-shadow:0 20px 60px rgba(0,0,0,.35);animation:cf-out .28s ease-in both;animation-delay:var(--out)}
.hook .line{display:flex;flex-wrap:wrap;justify-content:center;gap:0 22px;padding:0 50px}
.hook .hw{display:inline-block;font-weight:900;font-size:var(--hs);white-space:nowrap;line-height:1.05;color:#fff;
  -webkit-text-stroke:5px #000;paint-order:stroke fill;text-shadow:0 10px 24px rgba(0,0,0,.5);
  opacity:0;animation:cf-rise .42s cubic-bezier(.16,1.2,.3,1) both}
.hook .bar{height:16px;border-radius:8px;background:var(--accent);margin-top:22px;width:0;
  animation:cf-bar .5s cubic-bezier(.3,.9,.3,1) both;animation-delay:.35s}
@keyframes cf-rise{0%{opacity:0;transform:translateY(80px) rotate(4deg)}100%{opacity:1;transform:none}}
@keyframes cf-bar{from{width:0}to{width:62%}}
@keyframes cf-out{from{opacity:1}to{opacity:0;transform:translateY(-30px)}}
.end .scrim{position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,.6),rgba(0,0,0,.9));
  animation:cf-in .4s ease-out both}
.end .box{position:absolute;left:0;right:0;top:var(--cy);transform:translateY(-50%);display:flex;flex-direction:column;
  align-items:center;gap:34px;padding:0 90px}
.end .cta{font-weight:900;font-size:86px;line-height:1.05;color:#fff;background:var(--accent);border-radius:999px;
  padding:34px 64px;text-align:center;box-shadow:0 18px 50px rgba(0,0,0,.45);
  animation:cf-pop .5s cubic-bezier(.2,1.5,.35,1) both,cf-pulse 1.2s ease-in-out .6s infinite}
.end .sub{font-weight:700;font-size:50px;color:#fff;text-align:center;opacity:0;animation:cf-in .35s ease-out .35s both}
.end .disc{position:absolute;left:0;right:0;top:var(--dy);text-align:center;font-weight:600;font-size:34px;
  color:rgba(255,255,255,.92);letter-spacing:.5px;opacity:0;animation:cf-in .35s ease-out .5s both}
@keyframes cf-in{from{opacity:0}to{opacity:1}}
@keyframes cf-pulse{0%,100%{transform:scale(1)}50%{transform:scale(1.06)}}
.tr.swipe .band{position:absolute;top:-10%;left:0;width:70%;height:120%;background:var(--accent);
  transform:translateX(-160%) skewX(-14deg);animation:cf-swipe .5s cubic-bezier(.6,0,.4,1) both}
.tr.flash{background:#fff;opacity:0;animation:cf-flash .36s ease-out both}
@keyframes cf-swipe{from{transform:translateX(-160%) skewX(-14deg)}to{transform:translateX(260%) skewX(-14deg)}}
@keyframes cf-flash{0%{opacity:0}35%{opacity:.85}100%{opacity:0}}
"""


def _e(s: str) -> str:
    return html.escape(str(s), quote=True)


def _rgba(hex_color: str, a: float) -> str:
    h = str(hex_color).lstrip("#")
    if len(h) != 6:
        h = "1B1C1E"
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{a})"


def _t(x: float) -> str:
    return f"{max(0.0, float(x)):.3f}"


def _attrs(start: float, end: float) -> str:
    return f'data-start="{_t(start)}" data-duration="{_t(max(0.04, end - start))}"'


def captions_html(plan: dict) -> list[str]:
    caps = plan.get("captions")
    if not caps:
        return []
    safe = plan["safe"]
    style = caps["style"]
    out = []
    for g in caps["groups"]:
        words = []
        for w in g["words"]:
            delay = w["start"] - g["start"]
            cls = "w key" if w.get("key") else "w"
            if style == "kinetic":
                st = f"animation-delay:{_t(delay)}s"
            else:  # плашка — только пока звучит слово
                st = f"animation-delay:{_t(delay)}s;--d:{_t(max(0.05, w['end'] - w['start']))}s"
            words.append(f'<span class="{cls}" style="{st}">{_e(w["text"])}</span>')
        var = (f"--y:{caps['y']}px;--size:{g.get('size', caps['size'])}px;--fg:{_e(caps['color'])};--hl:{_e(caps['highlight'])};"
               f"--ol:{int(caps['outline'])}px;--pad-l:{safe['left'] + 30}px;--pad-r:{safe['right'] + 30}px")
        out.append(f'<div class="clip cap {style}" {_attrs(g["start"], g["end"])} style="{var}">{"".join(words)}</div>')
    return out


def hook_html(plan: dict) -> list[str]:
    hk = plan.get("hook")
    if not hk:
        return []
    dur = hk["end"] - hk["start"]
    words = [w for w in str(hk["text"]).split() if w][:12]
    spans = "".join(f'<span class="hw" style="animation-delay:{_t(0.06 * i)}s">{_e(w)}</span>'
                    for i, w in enumerate(words))
    top = max(120, plan["safe"]["top"] - 20)  # плашка закрывает заголовок сцены под ней
    plate = _e(_rgba(plan["brand"]["background"], 0.94))
    style = f"--top:{top}px;--out:{_t(dur - 0.28)}s;--hs:{int(hk.get('size', 104))}px;--plate:{plate}"
    return [f'<div class="clip hook" {_attrs(hk["start"], hk["end"])} style="{style}">'
            f'<div class="line">{spans}</div><div class="bar"></div></div>']


def endcard_html(plan: dict) -> list[str]:
    ec = plan.get("endcard")
    if not ec:
        return []
    h, safe = plan["height"], plan["safe"]
    cy = int((safe["top"] + (h - safe["bottom"])) / 2)
    dy = h - safe["bottom"] - 70
    sub = f'<div class="sub">{_e(ec["sub"])}</div>' if ec.get("sub") else ""
    disc = f'<div class="disc">{_e(ec["disclaimer"])}</div>' if ec.get("disclaimer") else ""
    return [f'<div class="clip end" {_attrs(ec["start"], ec["end"])} style="--cy:{cy}px;--dy:{dy}px">'
            f'<div class="scrim"></div><div class="box"><div class="cta">{_e(ec["cta"])}</div>{sub}</div>{disc}</div>']


def transitions_html(plan: dict) -> list[str]:
    tr = plan.get("transitions")
    if not tr:
        return []
    out = []
    for it in tr["items"]:
        if tr["kind"] == "swipe":
            out.append(f'<div class="clip tr swipe" {_attrs(it["at"] - 0.25, it["at"] + 0.25)}><div class="band"></div></div>')
        else:
            out.append(f'<div class="clip tr flash" {_attrs(it["at"] - 0.12, it["at"] + 0.24)}></div>')
    return out


def composition_html(plan: dict) -> str:
    """Готовая HTML-композиция HyperFrames: прозрачный фон, 1080×1920, элементы по времени."""
    w, h, total = plan["width"], plan["height"], plan["duration"]
    accent = _e(plan["brand"]["accent"])
    body = [*captions_html(plan), *hook_html(plan), *transitions_html(plan), *endcard_html(plan)]
    meta = _e(json.dumps({"version": plan.get("version"), "generator": "clip-factory"}))
    return (
        "<!doctype html>\n<html lang=\"ru\"><head><meta charset=\"utf-8\">"
        f"<meta name=\"clip-factory-plan\" content=\"{meta}\">"
        f"<style>{CSS}#root{{--accent:{accent}}}</style></head><body>\n"
        f'<div id="root" data-composition-id="root" data-width="{w}" data-height="{h}" '
        f'data-fps="{int(plan.get("fps", 30))}" data-start="0" data-duration="{_t(total)}">\n'
        + "\n".join(body) + "\n</div>\n</body></html>\n"
    )
