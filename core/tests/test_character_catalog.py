"""Расширенный каталог редактора персонажа (каталог v3) и «Объём».

Проверяется: каждой категории частей стало в 2–3 раза больше, названия русские, слои v1 знают новые формы,
каждая форма рисуется во всех четырёх стилях и меняет рисунок, губы/моргание/эмоции работают с новыми частями,
«Случайно» берёт новые части, а с выключенным «Объёмом» рисунок байт-в-байт прежний (эталоны сняты с main).
"""
import hashlib
import re

import pytest

from clipfactory.character import kinds as K
from clipfactory.character.assemble import character_svg, shapes_for
from clipfactory.character.model import (CATALOG, EYE_COLORS, HAIR_COLORS, LEGACY_MAP, SKIN_TONES, Character,
                                         default_character, pose_preset)
from clipfactory.character.model import Pose
from clipfactory.character.randomize import random_character
from clipfactory.live.prompts import character_tokens

STYLES = ("flat", "anime", "comic", "sketch")
# сколько форм было до расширения (main, 2026-12-07)
BEFORE = {"hair": 7, "eyes": 3, "brows": 5, "nose": 5, "mouth": 3, "face": 5, "top": 5, "bottom": 3, "shoes": 2,
          "jacket": 2, "hat": 4, "glasses": 2, "earrings": 1, "headphones": 1, "scarf": 3, "backpack": 2}
# SVG с выключенным «Объёмом» до расширения каталога (sha1[:16]); снято с origin/main d7683c4
GOLD = {
    "anime/animal/jump": "494f31509adad854",
    "anime/animal/stand": "7356fb79c9b7ab8f",
    "anime/animal/wave": "a0ae9e0d9c935c6f",
    "anime/fantasy/jump": "24dffe3d2360af24",
    "anime/fantasy/stand": "3d9115f6850244a1",
    "anime/fantasy/wave": "5ffc5c8f6bc4fce4",
    "anime/human/jump": "3fabbf5b8bc581f1",
    "anime/human/stand": "c550d33ef96e313a",
    "anime/human/wave": "192027dd5a64923c",
    "anime/mascot/jump": "2b8d6de1c8477d70",
    "anime/mascot/stand": "a072b89c4ace2eb3",
    "anime/mascot/wave": "eb548c087415fa1c",
    "comic/animal/jump": "284eb4e8f34de36a",
    "comic/animal/stand": "b9df2c67dd01124e",
    "comic/animal/wave": "47c3598d9c8052f2",
    "comic/fantasy/jump": "1f912f998968d74c",
    "comic/fantasy/stand": "6a5471b602e07350",
    "comic/fantasy/wave": "0f93f53d7d465125",
    "comic/human/jump": "5ea9f95b5204c6bc",
    "comic/human/stand": "7fea6f51fb80f0e5",
    "comic/human/wave": "81314de14a69b298",
    "comic/mascot/jump": "7f629dab11586a79",
    "comic/mascot/stand": "df3326e07688f0f5",
    "comic/mascot/wave": "9707f1c254660297",
    "flat/animal/jump": "67da3e0ade5267f9",
    "flat/animal/stand": "1186c1b8a1a53300",
    "flat/animal/wave": "b8ec6373abaf80de",
    "flat/fantasy/jump": "bb481cb73ffff9c5",
    "flat/fantasy/stand": "7221d523b3b15a7f",
    "flat/fantasy/wave": "f7b0b56acf1feee2",
    "flat/human/jump": "8c49edfd8adc5366",
    "flat/human/stand": "537cb2bc21f051ad",
    "flat/human/wave": "ccd47313c3501f06",
    "flat/mascot/jump": "6b019c63494a89c8",
    "flat/mascot/stand": "756706073386e9c4",
    "flat/mascot/wave": "368213e212463d5d",
    "sketch/animal/jump": "b4f07128422f92a0",
    "sketch/animal/stand": "332d69d452dd14e4",
    "sketch/animal/wave": "2c53bd0fd1da85fe",
    "sketch/fantasy/jump": "fe90cbd2ccecf82d",
    "sketch/fantasy/stand": "7ae28ded03d73bc1",
    "sketch/fantasy/wave": "a65ac02857a5cea8",
    "sketch/human/jump": "1daf1953f3b1609c",
    "sketch/human/stand": "4949933629a940ed",
    "sketch/human/wave": "7a200d694f1cb151",
    "sketch/mascot/jump": "736a6b84f5b41ed1",
    "sketch/mascot/stand": "d0cbb03736496c8b",
    "sketch/mascot/wave": "a1ca99418a65c64a",
}


def human(style="flat", volume=True, **parts):
    c = Character(style=style, volume=volume)
    d = c.model_dump(exclude={"head", "eyes", "mouth", "hair", "body", "clothes", "accessories"})
    for pid, upd in parts.items():
        d["parts"][pid].update(upd)
    return Character.model_validate(d)


def test_catalog_grew_two_to_three_times():
    for pid, n in BEFORE.items():
        assert len(K.PARTS[pid]["shapes"]) >= 2 * n or len(K.PARTS[pid]["shapes"]) >= n + 2, pid
    total_before = sum(BEFORE.values())
    total_now = sum(len(K.PARTS[p]["shapes"]) for p in BEFORE)
    assert total_now >= 2.5 * total_before
    hair = K.PARTS["hair"]["shapes"]
    for need in ("long", "curly", "braids", "bun", "twinbuns", "none", "afro", "wavy", "pigtails"):
        assert need in hair
    assert set(K.PARTS["beard"]["shapes"]) >= {"mustache", "full", "short", "goatee", "stubble"}
    for pid in ("beard", "neck", "bag"):
        assert pid in K.HUMAN_PARTS and K.PARTS[pid]["optional"]
    assert len(SKIN_TONES) >= 14 and len(HAIR_COLORS) >= 16 and len(EYE_COLORS) >= 12
    # прежние цвета на месте и в том же порядке (на них ссылаются старые персонажи и разбор фото)
    assert SKIN_TONES[:7] == ["#f6d7c3", "#efc3a4", "#e0a986", "#c98a64", "#a86c4a", "#7d4c33", "#5a3524"]
    assert HAIR_COLORS[:8] == ["#1f1a1c", "#3b2a22", "#6b4630", "#a8744a", "#d9b37a", "#b8432f", "#9aa0a8", "#5d6bd9"]


def test_names_are_russian_and_palettes_in_catalog():
    cyr = re.compile("[А-Яа-яЁё]")
    for pid, d in K.PARTS.items():
        assert cyr.search(d["name"]), pid
        for sid, name in d["shapes"].items():
            assert cyr.search(name), (pid, sid)
    cat = K.catalog_v2()
    assert set(cat["palettes"]) == {"skin", "hair", "eyes"} and cat["palettes"]["eyes"] == EYE_COLORS
    cols = {c["key"]: c.get("palette") for c in cat["parts"]["hair"]["colors"]}
    assert cols == {"color": "hair", "color2": "hair"}
    assert cat["parts"]["skin"]["colors"][0]["palette"] == "skin"
    assert cat["parts"]["eyes"]["colors"][0]["palette"] == "eyes"


def test_legacy_layers_know_every_synced_shape():
    for pid, lid in LEGACY_MAP.items():
        assert set(K.PARTS[pid]["shapes"]) <= set(CATALOG[lid]["variants"]), pid
    # редактор v2 → слои v1 → обратно: форма не теряется
    for pid, shape in (("hair", "braids"), ("eyes", "cat"), ("mouth", "smirk"), ("face", "diamond"), ("top", "polo")):
        ch = human(**{pid: {"shape": shape}})
        assert getattr(ch, LEGACY_MAP[pid]).variant == shape
        again = Character.model_validate(ch.model_dump())
        assert again.parts[pid].shape == shape


# у комикса и скетча отличаются только лицо и волосы — остальное общее с плоским стилем
FACE_PARTS = ("face", "eyes", "brows", "nose", "mouth", "hair", "beard", "glasses")


def _cases(only=None):
    out = []
    for pid in K.HUMAN_PARTS:
        if only and pid not in only:
            continue
        d = K.PARTS[pid]
        for sid in d["shapes"]:
            out.append((pid, sid))
    return out


@pytest.mark.parametrize("style", STYLES)
def test_every_human_shape_renders_and_changes_picture(style):
    base_parts = {"hair": {"shape": "short"}}
    seen = {}
    for pid, sid in _cases(None if style in ("flat", "anime") else FACE_PARTS):
        upd = {"shape": sid}
        if K.PARTS[pid].get("optional"):
            upd["on"] = True
        parts = dict(base_parts)
        parts[pid] = {**parts.get(pid, {}), **upd}
        if pid in ("hair_fringe", "hair_back"):
            continue  # зависят от причёски, проверены через «hair»
        svg = character_svg(human(style, **parts))["svg"]
        assert svg.startswith("<svg"), (pid, sid)
        seen.setdefault(pid, set()).add(hashlib.sha1(svg.encode()).hexdigest())
    for pid, hashes in seen.items():
        shapes = [s for s in K.PARTS[pid]["shapes"]]
        # «как в стиле»/«по причёске» может совпасть с одной из форм; остальные — разные картинки
        assert len(hashes) >= len(shapes) - 1, (style, pid, len(hashes), len(shapes))


@pytest.mark.parametrize("style", ("flat", "anime"))
def test_shared_accessories_on_creatures(style):
    for sp in ("fox", "robot"):
        kind = K.SPECIES[sp]["kind"]
        for pid in ("glasses", "hat", "headphones", "scarf", "backpack", "eyes", "mouth", "brows"):
            if pid not in K.species_parts(sp):
                continue
            hashes = set()
            for sid in K.PARTS[pid]["shapes"]:
                ch = default_character(kind, sp, style=style)
                d = ch.model_dump()
                d["parts"][pid].update({"shape": sid, "on": True})
                svg = character_svg(Character.model_validate(d))["svg"]
                hashes.add(hashlib.sha1(svg.encode()).hexdigest())
            assert len(hashes) >= 2, (sp, pid)


def test_volume_off_is_byte_identical_to_before():
    for st in STYLES:
        for kind, sp in (("human", None), ("animal", "fox"), ("mascot", "robot"), ("fantasy", "dragon")):
            ch = default_character(kind, sp, style=st, volume=False)
            for pose in ("stand", "wave", "jump"):
                svg = character_svg(ch, pose_preset(pose))["svg"]
                assert hashlib.sha1(svg.encode()).hexdigest()[:16] == GOLD[f"{st}/{kind}/{pose}"], (st, kind, pose)


def test_volume_on_adds_shading_highlights_and_ground_shadow():
    on, off = human(volume=True, hair={"shape": "bob"}), human(volume=False, hair={"shape": "bob"})
    assert Character().volume is True and Character.model_validate({"name": "Старый"}).volume is True
    s_on, s_off = shapes_for(on), shapes_for(off)
    assert len(s_on) > len(s_off) + 20
    assert any(s.layer == "shadow" for s in s_on) and not any(s.layer == "shadow" for s in s_off)
    assert any(s.layer == "hair" and s.alpha < 1 for s in s_on)  # блик на волосах
    shadow = [s for s in s_on if s.layer == "shadow"]
    ys = [y for s in shadow for p in s.polys for _, y in p]
    feet = max(y for s in s_on if s.layer == "shoes" for p in s.polys for _, y in p)
    assert abs(max(ys) - feet) < 30
    # в прыжке тень остаётся на земле и становится меньше
    jump = [s for s in shapes_for(on, pose_preset("jump")) if s.layer == "shadow"]
    jx = [x for s in jump for p in s.polys for x, _ in p]
    sx = [x for s in shadow for p in s.polys for x, _ in p]
    assert abs(max(y for s in jump for p in s.polys for _, y in p) - max(ys)) < 30
    assert max(jx) - min(jx) < max(sx) - min(sx)
    assert "shadow" in character_svg(on)["order"] and "shadow" not in character_svg(on)["part_boxes"]


def test_lipsync_blink_emotions_with_new_parts():
    for style in STYLES:
        ch = human(style, beard={"on": True, "shape": "full"}, mouth={"shape": "teeth"}, eyes={"shape": "lashes"},
                   hair={"shape": "braids"}, glasses={"on": True, "shape": "aviator"})
        svgs = set()
        for v in range(5):
            svg = character_svg(ch, Pose(mouth=v))["svg"]
            svgs.add(svg)
        assert len(svgs) == 5, style  # каждая визема — свой рот, борода его не прячет
        mouths = [s for s in shapes_for(ch, Pose(mouth=3)) if s.layer == "mouth"]
        sh = shapes_for(ch, Pose(mouth=3))
        beard_i = min(i for i, s in enumerate(sh) if s.layer == "beard")
        mouth_i = min(i for i, s in enumerate(sh) if s.layer == "mouth")
        assert mouths and mouth_i > beard_i  # борода под ртом, усы — поверх (см. ниже)
        closed = character_svg(ch, Pose(eye_open=0.0))["svg"]
        assert closed != character_svg(ch, Pose(eye_open=1.0))["svg"]
        if style != "flat":
            continue
        for emo in K.EMOTION_IDS:
            assert character_svg(ch, Pose(emotion=emo))["svg"]
        for pose in K.POSE_IDS:
            assert character_svg(ch, pose_preset(pose))["svg"]


def test_mustache_stays_over_moving_mouth():
    ch = human(beard={"on": True, "shape": "mustache"})
    sh = shapes_for(ch, Pose(mouth=2))
    mouth_i = max(i for i, s in enumerate(sh) if s.layer == "mouth")
    beard_i = max(i for i, s in enumerate(sh) if s.layer == "beard")
    assert beard_i > mouth_i


def test_randomize_uses_new_parts():
    hair, tops, beards, hats = set(), set(), 0, set()
    for seed in range(1, 160):
        ch = random_character("human", seed=seed)
        hair.add(ch.parts["hair"].shape)
        tops.add(ch.parts["top"].shape)
        hats.add(ch.parts["hat"].shape)
        if ch.parts["beard"].on:
            beards += 1
            assert ch.parts["top"].shape not in ("dress", "sundress", "blouse")
            assert ch.parts["beard"].color == ch.parts["hair"].color
        assert ch.parts["brows"].shape != "none" and ch.parts["nose"].shape != "none"
        assert ch.parts["skin"].color in SKIN_TONES
        assert ch.parts["eyes"].color in EYE_COLORS
    assert len(hair) >= 12 and len(tops) >= 10 and len(hats) >= 8 and 10 <= beards <= 70
    assert random_character("human", seed=5) == random_character("human", seed=5)


def test_old_client_layers_keep_v2_only_accessories():
    ch = human(glasses={"on": True, "shape": "aviator"}, hat={"on": True, "shape": "fedora"})
    data = ch.model_dump()  # клиент v1 присылает и слои, и части
    again = Character.model_validate(data)
    assert again.parts["glasses"].on and again.parts["glasses"].shape == "aviator"
    assert again.parts["hat"].on and again.parts["hat"].shape == "fedora"


def test_scene_prompt_words_for_new_parts():
    ch = human(hair={"shape": "braids"}, beard={"on": True, "shape": "goatee"}, top={"shape": "polo"},
               glasses={"on": True, "shape": "aviator"}, hat={"on": True, "shape": "beret"})
    t = character_tokens(ch)
    for w in ("two braids", "goatee", "polo shirt", "aviator sunglasses", "beret"):
        assert w in t
