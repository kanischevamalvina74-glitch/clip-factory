"""Порядок импорта не должен ломать регистрацию галереи шаблонов.

Регрессия, которую эти тесты закрывают: `render.py` импортирует `scenes_extra`
в середине себя (после определения вспомогательных функций), а `scenes_extra`
импортирует `render` на верхнем уровне. Пока первым грузился `render`, всё
работало; стоило импортировать `scenes_extra` первым — падало

    ImportError: cannot import name 'EXTRA_ANIM' from partially initialized
    module 'clipfactory.scenes_extra' (most likely due to a circular import)

и галерея из 9 шаблонов не попадала ни в TEMPLATE_DRAW, ни в DEFAULT_ANIM.

Проверять порядок импорта внутри одного интерпретатора бессмысленно: первый
импорт фиксирует состояние в sys.modules. Поэтому каждый сценарий идёт
отдельным процессом с чистыми модулями.
"""
import subprocess
import sys

import pytest

# Шаблоны галереи редактора из scenes_extra.EXTRA_DRAW (порядок не важен).
GALLERY = ("kinetic", "compare", "before_after", "stat", "timeline",
           "quiz", "meme", "fact", "step", "step_map", "card_grid")


def _run(code: str) -> subprocess.CompletedProcess:
    """Выполнить код в свежем интерпретаторе из каталога core.

    cwd не задаём: pytest запускается из core (локально и в CI), поэтому
    '' в sys.path указывает туда, где лежит пакет clipfactory.
    """
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=180,
    )


@pytest.mark.parametrize("first", ["clipfactory.scenes_extra", "clipfactory.scenes_layouts", "clipfactory.render",
                                   "clipfactory.formats"])
def test_gallery_registered_in_any_import_order(first):
    """Кто бы ни импортировался первым, 9 шаблонов галереи и 2 макета (карта шагов, сетка карточек) на месте."""
    code = (
        f"import {first}\n"
        "import clipfactory.render as r\n"
        "from clipfactory import scenes_extra as se\n"
        f"missing = [k for k in {GALLERY!r} "
        "if k not in r.TEMPLATE_DRAW or k not in r.DEFAULT_ANIM]\n"
        "assert not missing, missing\n"
        "print('ok')\n"
    )
    result = _run(code)
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip() == "ok"


def test_direct_scenes_extra_import_works():
    """Ровно тот вызов, который падал: прямой импорт модуля галереи."""
    result = _run("import clipfactory.scenes_extra as se; print(len(se.EXTRA_DRAW))")
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip() == str(len(GALLERY) - 2)  # 9 галереи; карта шагов и сетка — в scenes_layouts


def test_direct_scenes_layouts_import_works():
    """Тот же разрыв цикла для модуля макетов «Карта шагов» и «Сетка карточек»."""
    result = _run("import clipfactory.scenes_layouts as sl; import clipfactory.render as r; "
                  "print(sorted(k for k in sl.LAYOUT_DRAW if k in r.TEMPLATE_DRAW))")
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip() == "['card_grid', 'step_map']"
