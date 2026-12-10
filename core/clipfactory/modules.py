"""Дополнительные модули: тяжёлые библиотеки, которых нет в установщике.

Установщик Windows включает только лёгкое ядро (FastAPI, Pillow, Piper, ffmpeg).
PyTorch (Silero, «Мой голос») весит около гигабайта, поэтому ставится
отдельно в папку модулей (NumPy, OpenCV и silero-stress уже есть в установщике):

    <папка данных>/modules/python

Эта папка добавляется в sys.path при старте ядра, так что пакеты, поставленные
туда через ``pip install --target``, видны и собранному exe, и запуску из исходников.

Другие части программы подключают свои модули через :func:`register_module`:

    from .modules import ModuleSpec, register_module
    register_module(ModuleSpec(id="silero", name="Silero TTS", imports=["torch"], ...))

API: ``GET /api/modules`` — список модулей и что из них отсутствует,
``GET /api/modules/{id}`` — один модуль, ``POST /api/modules/{id}/install`` — поставить из
приложения, ``GET /api/modules/install`` — ход установки, ``POST /api/modules/install/cancel``.

Установка из приложения запускает pip того же Python, что у ядра (3.12): в собранном exe
своего pip нет, поэтому ищется установленный Python нужной версии (``py -3.12``, ``python``).
Если его нет, экран «Модули» показывает команду и шаги, как раньше.

Занятые файлы в Windows. Если ядро уже импортировало пакет из папки модулей (например, CPU-версию
PyTorch для Silero), Windows держит его DLL открытыми, и pip не может их заменить
(``PermissionError: [WinError 5]``). Тогда установка идёт в соседнюю папку

    <папка данных>/modules/python.pending

а при следующем запуске ядра :func:`ensure_on_path` — до того, как кто-то импортирует torch, —
переносит её содержимое в ``modules/python`` (см. :func:`apply_pending`).
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

from fastapi import APIRouter, HTTPException

log = logging.getLogger("clipfactory.modules")


@dataclass
class ModuleSpec:
    id: str
    name: str
    purpose: str                      # для чего нужен, по-русски
    imports: list[str]                # import-имена, которые должны находиться
    pip: list[str] = field(default_factory=list)       # пакеты для pip install
    pip_extra_args: list[str] = field(default_factory=list)  # например --index-url
    size_hint: str = ""               # примерный размер на диске
    used_by: list[str] = field(default_factory=list)   # какие функции без него не работают
    docs_url: str = ""
    check: Optional[Callable[[], bool]] = None  # своя проверка вместо imports
    # несколько команд pip подряд: [(пакеты, доп. аргументы), ...]; если задано — вместо pip/pip_extra_args
    pip_steps: list[tuple[list[str], list[str]]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)      # честные пояснения для экрана «Модули»
    # Модули не на pip (например, Node-пакеты «Моушн»): свои команды установки вместо pip.
    # commands(папка данных) -> [argv, ...]; requires() -> причина, почему поставить кнопкой нельзя, или None;
    # manual_steps — шаги для ручной установки; after_install(папка данных) — после успешных команд.
    commands: Optional[Callable[[Path], list[list[str]]]] = None
    requires: Optional[Callable[[], Optional[str]]] = None
    manual_steps: list[str] = field(default_factory=list)
    after_install: Optional[Callable[[Path], None]] = None


_REGISTRY: dict[str, ModuleSpec] = {}
_LOCK = threading.Lock()


def register_module(spec: ModuleSpec) -> None:
    """Регистрирует (или заменяет) дополнительный модуль."""
    with _LOCK:
        _REGISTRY[spec.id] = spec


def registered() -> list[ModuleSpec]:
    with _LOCK:
        return list(_REGISTRY.values())


def modules_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "modules" / "python"


def pending_dir(data_dir: Path) -> Path:
    """Скачанные, но ещё не перенесённые модули: переносятся при следующем запуске ядра."""
    return Path(data_dir) / "modules" / "python.pending"


def _trash_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "modules" / "python.old"


# Одна версия PyTorch на всю программу: CPU-модуль и «Живые сцены» (CUDA 12.4) ставят одну и ту же,
# иначе в папке модулей встречаются файлы одной версии и метаданные другой (см. heal_dist_info).
# 2.6.0 — последняя сборка под CUDA 12.4 (GTX 16xx); Silero и «Мой голос» с ней работают.
TORCH_VERSION = "2.6.0"

# Признак того, что установка в pending прошла до конца; внутри — id модулей.
PENDING_MARK = ".cf-complete"
# Общие папки pip --target (скрипты, данные): их содержимое сливается, а не заменяется целиком.
_SHARED_DIRS = {"bin", "scripts", "share", "include"}

RESTART_MESSAGE = "Модуль скачан. Перезапустите Clip Factory, чтобы закончить установку."
LOCKED_HINT = ("Windows не дал заменить файлы модуля: их держит запущенная Clip Factory. "
               "Закройте программу и запустите установку снова — или перезапустите Clip Factory, "
               "и установка закончится при запуске.")


def pending_modules(data_dir: Path) -> list[str]:
    """id модулей, которые скачаны полностью и ждут перезапуска. [] — ничего не ждёт."""
    mark = pending_dir(data_dir) / PENDING_MARK
    try:
        data = json.loads(mark.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    mods = data.get("modules") if isinstance(data, dict) else None
    return [str(m) for m in mods] if isinstance(mods, list) else []


def _write_pending_mark(data_dir: Path, module_id: str) -> None:
    mods = pending_modules(data_dir)
    if module_id not in mods:
        mods.append(module_id)
    (pending_dir(data_dir) / PENDING_MARK).write_text(json.dumps({"modules": mods}, ensure_ascii=False),
                                                      encoding="utf-8")


def _dist_key(entry: str) -> Optional[str]:
    """Нормализованное имя дистрибутива для «torch-2.6.0+cu124.dist-info» → «torch»; иначе None."""
    for suf in (".dist-info", ".egg-info"):
        if entry.lower().endswith(suf):
            base = entry[: -len(suf)]
            name = base.split("-", 1)[0]
            return re.sub(r"[-_.]+", "_", name).lower()
    return None


def _rm(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def _restore_trash(live: Path, trash: Path) -> None:
    """Возвращает из корзины то, чего нет в modules/python (прерванный перенос), остальное удаляет.

    Запись, которую не удалось вернуть, остаётся в корзине до следующего запуска — не удаляется.
    """
    if not trash.exists():
        return
    for batch in sorted(trash.iterdir()):
        if not batch.is_dir():
            batch.unlink(missing_ok=True)
            continue
        for item in list(batch.iterdir()):
            dest = live / item.name
            key = _dist_key(item.name)
            # dist-info старой версии не нужен, если уже стоит другая версия того же дистрибутива
            replaced = dest.exists() or dest.is_symlink() or bool(
                key and any(_dist_key(x.name) == key for x in live.iterdir()))
            try:
                if replaced:
                    _rm(item)
                else:
                    os.replace(item, dest)
                    log.warning("Модули: вернул %s из корзины (прошлый перенос прервался)", item.name)
            except OSError as e:
                # старые DLL могут быть ещё заняты — удалим в следующий раз
                log.warning("Модули: %s в корзине: %s", item.name, e)
        try:
            batch.rmdir()
        except OSError:
            pass
    try:
        trash.rmdir()
    except OSError:
        pass


def _merge_shared(src: Path, dest: Path) -> None:
    """Сливает папку (bin, share…): файлы заменяются по одному, папки — рекурсивно."""
    dest.mkdir(parents=True, exist_ok=True)
    for item in list(src.iterdir()):
        target = dest / item.name
        if item.is_dir() and not item.is_symlink():
            _merge_shared(item, target)
            try:
                item.rmdir()
            except OSError:
                pass
        else:
            os.replace(item, target)


def apply_pending(data_dir: Path) -> dict:
    """Переносит modules/python.pending в modules/python. Вызывать до импорта модулей оттуда.

    Для каждой верхней записи в pending: старая запись с тем же именем (и *.dist-info того же
    дистрибутива) сначала переносится в корзину modules/python.old, потом новая — на её место; если
    второй шаг не удался, старая возвращается. Сбои пишутся в журнал, перенос остальных продолжается,
    pending с невынесенными записями остаётся до следующего запуска. Ни одна запись не пропадает
    из обеих папок сразу: корзина разбирается в начале следующего запуска.
    Возвращает {"moved": [...], "failed": [...], "dropped": bool}.
    """
    live, pend, trash = modules_dir(data_dir), pending_dir(data_dir), _trash_dir(data_dir)
    out: dict = {"moved": [], "failed": [], "dropped": False}
    try:
        live.mkdir(parents=True, exist_ok=True)
        _restore_trash(live, trash)  # остатки прошлого прерванного переноса
    except OSError as e:
        log.warning("Модули: не удалось разобрать корзину %s: %s", trash, e)
    if not pend.exists():
        return out
    if not (pend / PENDING_MARK).exists():
        # установка в pending не дошла до конца (ошибка, отмена, выключение) — не переносим половину
        log.warning("Модули: %s без отметки о завершении — удаляю незаконченную установку", pend)
        shutil.rmtree(pend, ignore_errors=True)
        out["dropped"] = True
        return out
    batch = trash / time.strftime("%Y%m%d-%H%M%S")
    entries = sorted(x for x in pend.iterdir() if not x.name.startswith(".cf-"))
    # сначала пакеты, потом dist-info: если перенос оборвётся, метаданные не опередят код
    entries.sort(key=lambda x: _dist_key(x.name) is not None)
    for item in entries:
        name = item.name
        try:
            if name.lower() in _SHARED_DIRS and item.is_dir():
                _merge_shared(item, live / name)
                shutil.rmtree(item, ignore_errors=True)
                out["moved"].append(name)
                continue
            old = [live / name] if (live / name).exists() or (live / name).is_symlink() else []
            key = _dist_key(name)
            if key:
                old += [x for x in live.iterdir() if x.name != name and _dist_key(x.name) == key]
            moved_old: list[Path] = []
            try:
                if old:
                    batch.mkdir(parents=True, exist_ok=True)
                for o in old:
                    os.replace(o, batch / o.name)
                    moved_old.append(o)
                os.replace(item, live / name)
            except OSError:
                for o in moved_old:  # вернуть старое на место: лучше старая версия, чем никакой
                    try:
                        if not o.exists():
                            os.replace(batch / o.name, o)
                    except OSError as e2:
                        log.error("Модули: не удалось вернуть %s: %s", o.name, e2)
                raise
            out["moved"].append(name)
        except OSError as e:
            log.warning("Модули: не удалось перенести %s: %s — попробую при следующем запуске", name, e)
            out["failed"].append(name)
    if out["failed"]:
        log.warning("Модули: перенесено %d, осталось в %s: %s", len(out["moved"]), pend, ", ".join(out["failed"]))
    else:
        shutil.rmtree(pend, ignore_errors=True)
        if out["moved"]:
            log.info("Модули: закончена установка после перезапуска (%d записей)", len(out["moved"]))
    try:
        _restore_trash(live, trash)  # старые версии удаляются, а то, что не вернулось на место, — возвращается
    except OSError as e:
        log.warning("Модули: не удалось разобрать корзину %s: %s", trash, e)
    return out


# ---------- лишние метаданные (*.dist-info) ----------
# pip install --target --upgrade заменяет папки пакетов, но *.dist-info старой версии с другим именем
# («torch-2.10.0+cpu.dist-info» рядом с новым «torch-2.6.0+cu124.dist-info») оставляет. Тогда
# importlib.metadata видит обе версии и берёт первую по алфавиту: transformers решает, что torch ≥ 2.9,
# и падает на «cannot import name 'AuxRequest'». Поэтому после каждой установки и при запуске ядра
# для каждого дистрибутива остаётся одна запись метаданных — та, что совпадает с файлами пакета.

_VERSION_RE = re.compile(r"""^__version__\s*(?::\s*str\s*)?=\s*['"]([^'"]+)['"]""", re.M)


def _read_head(path: Path, limit: int = 65536) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def _dist_version(d: Path) -> Optional[str]:
    """Версия из METADATA (PKG-INFO у egg-info), иначе из имени папки «torch-2.6.0+cu124.dist-info»."""
    meta = d / ("PKG-INFO" if d.name.lower().endswith(".egg-info") else "METADATA")
    for line in _read_head(meta).splitlines():
        if line.lower().startswith("version:"):
            return line.split(":", 1)[1].strip() or None
        if not line.strip():
            break  # заголовки кончились
    base = d.name.rsplit(".", 1)[0]
    parts = base.split("-")
    return parts[1] if len(parts) > 1 else None


def _code_version(root: Path, key: str, dists: list[Path]) -> Optional[str]:
    """__version__ из файлов самого пакета (torch/version.py, transformers/__init__.py…). None — не нашлась."""
    names = [key]
    for d in dists:
        for line in _read_head(d / "top_level.txt").splitlines():
            n = line.strip().replace("/", ".").split(".", 1)[0]
            if n and n not in names:
                names.append(n)
    for n in names:
        for f in (root / n / "version.py", root / n / "_version.py", root / n / "__init__.py"):
            m = _VERSION_RE.search(_read_head(f))
            if m:
                return m.group(1).strip()
    return None


def _dist_groups(root: Path) -> dict[str, list[Path]]:
    groups: dict[str, list[Path]] = {}
    try:
        items = list(root.iterdir())
    except OSError:
        return groups
    for x in items:
        key = _dist_key(x.name)
        if key and x.is_dir():
            groups.setdefault(key, []).append(x)
    return groups


def _stat_key(p: Path) -> tuple:
    try:
        st = p.stat()
        return (st.st_mtime_ns, st.st_ino)
    except OSError:
        return ()


def dist_snapshot(root: Path) -> dict[str, tuple]:
    """Записи *.dist-info / *.egg-info в папке и их «отпечаток» (время изменения, inode) — до установки."""
    return {d.name: _stat_key(d) for ds in _dist_groups(root).values() for d in ds}


def stale_dist_info(root: Path, fresh: Optional[set[str]] = None) -> list[Path]:
    """Лишние записи метаданных: у дистрибутива их несколько — остаётся одна.

    Какая остаётся: (1) та, чья версия совпадает с __version__ в файлах пакета (для torch — torch/version.py);
    (2) иначе — записанная этой установкой (fresh: имена новых или переписанных записей);
    (3) иначе — самая новая по времени изменения.
    """
    out: list[Path] = []
    for key, ds in sorted(_dist_groups(root).items()):
        if len(ds) < 2:
            continue
        keep: list[Path] = []
        code = _code_version(root, key, ds)
        if code:
            low = code.lower()
            keep = [d for d in ds if (_dist_version(d) or "").lower() == low]
            if not keep:  # 2.6.0+cu124 в файлах и 2.6.0 в метаданных — сравниваем без локальной метки
                pub = low.split("+", 1)[0]
                keep = [d for d in ds if (_dist_version(d) or "").lower().split("+", 1)[0] == pub]
        if not keep and fresh:
            keep = [d for d in ds if d.name in fresh]
        newest = max(keep or ds, key=lambda d: (_stat_key(d)[:1] or (0,), d.name))
        out += [d for d in ds if d != newest]
    return out


def prune_dist_info(root: Path, trash: Optional[Path] = None, fresh: Optional[set[str]] = None) -> list[str]:
    """Убирает лишние *.dist-info из папки root. trash — корзина (для живой папки modules/python):
    записи переносятся туда и сразу удаляются, а если не удалились — разберутся при следующем запуске.
    Без trash (python.pending) — удаляются сразу. Возвращает имена убранных записей."""
    stale = stale_dist_info(root, fresh)
    if not stale:
        return []
    removed: list[str] = []
    batch = trash / (time.strftime("%Y%m%d-%H%M%S") + "-meta") if trash is not None else None
    for d in stale:
        try:
            if batch is not None:
                batch.mkdir(parents=True, exist_ok=True)
                os.replace(d, batch / d.name)
            else:
                _rm(d)
            removed.append(d.name)
        except OSError as e:
            log.warning("Модули: не удалось убрать лишние метаданные %s: %s", d.name, e)
    if batch is not None:
        shutil.rmtree(batch, ignore_errors=True)
        try:
            batch.parent.rmdir()  # пустая корзина не нужна
        except OSError:
            pass
    if removed:
        log.warning("Модули: убраны устаревшие метаданные пакетов в %s: %s", root, ", ".join(removed))
    return removed


def heal_dist_info(data_dir: Path) -> list[str]:
    """При запуске ядра: в modules/python у каждого дистрибутива одна запись *.dist-info (см. выше)."""
    live = modules_dir(data_dir)
    if not live.is_dir():
        return []
    return prune_dist_info(live, _trash_dir(data_dir))


def ensure_on_path(data_dir: Path, apply_pending_install: bool = True) -> Path:
    """Создаёт папку модулей и добавляет её в sys.path (в конец: встроенные пакеты важнее).

    Перед этим заканчивает установку, скачанную в modules/python.pending (см. :func:`apply_pending`).
    Отдельные воркеры рендера передают apply_pending_install=False: переносит только основное ядро.
    """
    d = modules_dir(data_dir)
    if apply_pending_install:
        try:
            apply_pending(data_dir)
        except Exception as e:  # noqa: BLE001 — старт ядра важнее, перенос повторится в следующий раз
            log.error("Модули: перенос отложенной установки не удался: %s", e)
        try:
            heal_dist_info(data_dir)  # до импорта torch: transformers читает версию torch из метаданных
        except Exception as e:  # noqa: BLE001 — старт ядра важнее
            log.error("Модули: не удалось проверить метаданные пакетов: %s", e)
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        return d
    s = str(d)
    if s not in sys.path:
        sys.path.append(s)
        importlib.invalidate_caches()
    return d


def _installed(spec: ModuleSpec) -> tuple[bool, list[str]]:
    if spec.check is not None:
        try:
            ok = bool(spec.check())
        except Exception:  # noqa: BLE001
            ok = False
        return ok, [] if ok else list(spec.imports)
    missing = []
    for name in spec.imports:
        try:
            found = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            missing.append(name)
    return not missing, missing


def _py_tag() -> str:
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def _pip_steps(spec: ModuleSpec) -> list[tuple[list[str], list[str]]]:
    return spec.pip_steps or [(spec.pip, spec.pip_extra_args)]


# ---------- поиск Python для установки ----------

Runner = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]


def _no_window() -> dict:
    if sys.platform.startswith("win"):
        return {"creationflags": 0x0800_0000}  # CREATE_NO_WINDOW: без мигающей консоли
    return {}


def _run(argv: Sequence[str]) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(list(argv), capture_output=True, text=True, timeout=20, **_no_window())


def python_candidates() -> list[list[str]]:
    tag = _py_tag()
    out: list[list[str]] = []
    if not getattr(sys, "frozen", False):
        out.append([sys.executable])          # запуск из исходников: тот же интерпретатор
    if sys.platform.startswith("win"):
        out.append(["py", f"-{tag}"])         # Python Launcher с python.org
        out += [["python"], [f"python{tag}"], ["python3"]]
    else:
        # Linux/macOS: «python» часто нет или это другая версия; python3.12 точнее всего.
        out += [[f"python{tag}"], ["python3"], ["python"]]
    return out


def find_python(runner: Runner = _run, candidates: Optional[list[list[str]]] = None) -> Optional[list[str]]:
    """Python той же версии, что у ядра, и с pip. None — не найден."""
    want = _py_tag()
    for cand in candidates if candidates is not None else python_candidates():
        try:
            r = runner([*cand, "-c", "import sys, pip; print('%d.%d' % sys.version_info[:2])"])
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and r.stdout.strip() == want:
            return cand
    return None


class PythonFinder:
    """Кэш поиска: подпроцессы не запускаются на каждый GET /api/modules."""

    def __init__(self, find: Callable[[], Optional[list[str]]] = find_python):
        self._find = find
        self._lock = threading.Lock()
        self._done = False
        self._value: Optional[list[str]] = None

    def get(self, refresh: bool = False) -> Optional[list[str]]:
        with self._lock:
            if refresh or not self._done:
                self._value, self._done = self._find(), True
            return self._value


def _custom_instructions(spec: ModuleSpec, data_dir: Path) -> dict:
    assert spec.commands is not None
    cmds = [" ".join(f'"{a}"' if (" " in a or not a) else a for a in argv) for argv in spec.commands(data_dir)]
    why = _requires(spec)
    steps = list(spec.manual_steps) or ["Выполните команды ниже по очереди и обновите экран «Модули»."]
    if why:
        steps = [why, *steps]
    return {"command": "\n".join(cmds), "commands": cmds, "steps": steps, "target_dir": str(Path(data_dir) / "modules"),
            "python_version": _py_tag(), "auto_install": why is None, "blocked": why}


def _requires(spec: ModuleSpec) -> Optional[str]:
    if spec.requires is None:
        return None
    try:
        return spec.requires()
    except Exception as e:  # noqa: BLE001 — проверка не должна ронять список модулей
        return str(e) or type(e).__name__


def install_instructions(spec: ModuleSpec, data_dir: Path, auto: bool = False) -> dict:
    if spec.commands is not None:
        return _custom_instructions(spec, data_dir)
    target = modules_dir(data_dir)
    frozen = bool(getattr(sys, "frozen", False))
    steps_pip = _pip_steps(spec)

    def one(pkgs_l: list[str], extra_l: list[str], win: bool) -> str:
        extra = (" " + " ".join(extra_l)) if extra_l else ""
        if linux:
            # sh: < и > — перенаправление, пробелы в пути — всё в одинарных кавычках по правилам shlex
            pkgs = " ".join(shlex.quote(x) for x in pkgs_l)
            return f"python{_py_tag()} -m pip install --target {shlex.quote(str(target))} {pkgs}{extra}"
        # спецификаторы версий в кавычках: в cmd.exe символы < и > — перенаправление
        pkgs = " ".join(f'"{x}"' if any(c in x for c in "<>=!") else x for x in pkgs_l)
        if win:
            return f'py -{_py_tag()} -m pip install --target "{target}" {pkgs}{extra}'
        return f"{Path(sys.executable).name} -m pip install {pkgs}{extra}"

    win = frozen and sys.platform.startswith("win")
    # Собранное ядро на Linux (AppImage/.deb): своего pip нет, как и на Windows — ставим в папку модулей.
    linux = frozen and sys.platform.startswith("linux")
    # По одной команде на строку: « && » не работает в Windows PowerShell 5.1, а строки подряд
    # выполняются по очереди и в «Командной строке», и в PowerShell (можно вставить все сразу).
    commands = [one(p, e, win) for p, e in steps_pip]
    many = len(commands) > 1
    if win:
        steps = [
            f"Установите Python {_py_tag()} с python.org (галочка «Add python.exe to PATH»).",
            ("Откройте «Командную строку» или PowerShell и выполните команды ниже по очереди — каждая на своей "
             "строке (можно вставить все строки сразу — они выполнятся одна за другой)."
             if many else "Откройте «Командную строку» или PowerShell и выполните команду ниже."),
            "Перезапустите Clip Factory — модуль появится сам.",
        ]
    elif linux:
        tag = _py_tag()
        steps = [
            f"Нужен Python {tag} с pip. Ubuntu 24.04: sudo apt install python3-pip (python3 там уже {tag}); "
            f"Ubuntu 22.04: sudo add-apt-repository ppa:deadsnakes/ppa && sudo apt install python{tag} "
            f"python{tag}-venv, затем python{tag} -m ensurepip --user. Проверка: python{tag} -m pip --version.",
            ("Откройте терминал и выполните команды ниже по очереди (можно вставить все строки сразу)."
             if many else "Откройте терминал и выполните команду ниже."),
            "Перезапустите Clip Factory — модуль появится сам.",
        ]
    else:
        steps = [("Выполните команды по очереди (каждая на своей строке) в окружении, где запускается ядро, "
                  "и перезапустите ядро." if many else
                  "Выполните команду в окружении, где запускается ядро, и перезапустите ядро.")]
    return {"command": "\n".join(commands), "commands": commands, "steps": steps, "target_dir": str(target),
            "python_version": _py_tag(), "auto_install": auto}


def module_status(spec: ModuleSpec, data_dir: Path, auto: bool = False,
                  pending: Optional[list[str]] = None) -> dict:
    ok, missing = _installed(spec)
    pend = pending_modules(data_dir) if pending is None else pending
    out = {
        "id": spec.id, "name": spec.name, "purpose": spec.purpose, "installed": ok,
        "missing": missing, "size_hint": spec.size_hint, "used_by": spec.used_by,
        "docs_url": spec.docs_url, "notes": spec.notes,
        "pending_restart": spec.id in pend,  # скачан в python.pending, закончится при перезапуске
    }
    if not ok:
        out["install"] = install_instructions(spec, data_dir, auto)
    return out


def status_all(data_dir: Path, auto: bool = False) -> dict:
    pend = pending_modules(data_dir)
    mods = [module_status(s, data_dir, auto, pend) for s in registered()]
    return {
        "modules_dir": str(modules_dir(data_dir)),
        "frozen": bool(getattr(sys, "frozen", False)),
        "python_version": _py_tag(),
        "modules": mods,
        "missing": [m["id"] for m in mods if not m["installed"]],
        "pending_restart": pend,
    }


# ---------- установка из приложения ----------

# Пакеты, которые приходят вместе с torch и тоже держат DLL/pyd
_TORCH_FRIENDS = ["torch", "torchgen", "functorch", "torchvision", "torchaudio", "nvidia", "triton"]


def _pkg_import_name(req: str) -> str:
    """«torch==2.6.0» → «torch», «safetensors>=0.4» → «safetensors», «Pillow» → «pillow»."""
    name = re.split(r"[<>=!~;\[ @]", req.strip(), maxsplit=1)[0]
    return re.sub(r"[-.]+", "_", name).lower()


def replaced_names(spec: ModuleSpec) -> list[str]:
    """Верхние import-имена, которые установка модуля может заменить в папке модулей."""
    names: list[str] = []
    for n in list(spec.imports) + [_pkg_import_name(p) for pkgs, _ in _pip_steps(spec) for p in pkgs]:
        top = n.split(".", 1)[0]
        if top and top not in names:
            names.append(top)
    if "torch" in names:
        names += [x for x in _TORCH_FRIENDS if x not in names]
    return names


def _loaded_from(folder: Path) -> list[str]:
    """Верхние имена модулей этого процесса, загруженных из папки folder."""
    try:
        root = os.path.normcase(str(folder.resolve()))
    except OSError:
        return []
    out: set[str] = set()
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        try:
            path = os.path.normcase(os.path.abspath(f))
        except (TypeError, ValueError):
            continue
        if path.startswith(root + os.sep):
            out.add(name.split(".", 1)[0])
    return sorted(out)


def needs_staging(spec: ModuleSpec, data_dir: Path) -> bool:
    """Ставить ли во временную папку python.pending вместо modules/python.

    Да, если пакет, который заменит установка, уже есть в папке модулей и импортирован этим процессом
    (в Windows его DLL заняты), а в Windows — и если из папки модулей вообще что-то загружено.
    Ещё да — если другой скачанный модуль уже ждёт перезапуска.
    """
    if pending_modules(data_dir):
        return True  # уже ждёт перезапуска другой модуль: ставим туда же, чтобы перенос не затёр новое старым
    live = modules_dir(data_dir)
    if not live.is_dir():
        return False
    if any(n in sys.modules and (live / n).exists() for n in replaced_names(spec)):
        return True
    return sys.platform.startswith("win") and bool(_loaded_from(live))


def _target_of(cmd: Sequence[str]) -> Optional[Path]:
    """Папка из «pip install --target <папка>»; None — у команды её нет (npm и т. п.)."""
    args = list(cmd)
    if "--target" in args:
        i = args.index("--target")
        if i + 1 < len(args):
            return Path(args[i + 1])
    return None


def _locked_error(lines: list[str]) -> bool:
    """pip не смог заменить занятый файл (Windows)."""
    pat = ("permissionerror", "winerror 5", "winerror 32", "отказано в доступе", "access is denied",
           "being used by another process", "занят другим процессом")
    return any(p in x.lower() for x in lines for p in pat)


class Installer:
    """Одна установка за раз: pip install --target <папка модулей> по шагам модуля.

    Если файлы в папке модулей заняты ядром (см. :func:`needs_staging`) или pip упёрся в занятый файл,
    установка идёт в python.pending и заканчивается при перезапуске (статус «restart»).
    """

    def __init__(self, data_dir: Path, finder: PythonFinder,
                 popen: Callable[..., subprocess.Popen] = subprocess.Popen):
        self.data_dir = Path(data_dir)
        self.finder = finder
        self._popen = popen
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._cancel = False
        self._log: deque[str] = deque(maxlen=40)
        self._state: dict = {"status": "idle", "module": None, "step": 0, "steps": 0,
                             "message": "", "error": None, "needs_restart": False, "staged": False}

    def state(self) -> dict:
        with self._lock:
            return {**self._state, "log": list(self._log)}

    def _set(self, **kw) -> None:
        with self._lock:
            self._state.update(kw)

    def commands(self, spec: ModuleSpec, python: Optional[list[str]], staged: bool = False) -> list[list[str]]:
        """staged=True — в python.pending: живую папку модулей pip не трогает. --upgrade и там нужен:
        шаги одного модуля (и ранее скачанные модули) ставятся в pending поверх друг друга.
        Модули со своими командами (Node: npm) ставятся всегда сразу, без pending."""
        if spec.commands is not None:
            return spec.commands(self.data_dir)
        assert python is not None
        target = str(pending_dir(self.data_dir) if staged else modules_dir(self.data_dir))
        cmds = []
        for pkgs, extra in _pip_steps(spec):
            cmd = [*python, "-m", "pip", "install", "--target", target, "--upgrade",
                   "--disable-pip-version-check", "--no-input", "--progress-bar", "off", *pkgs, *extra]
            cmds.append(cmd)
        return cmds

    def start(self, spec: ModuleSpec, wait: bool = False) -> dict:
        python: Optional[list[str]] = None
        if spec.commands is not None:
            why = _requires(spec)
            if why:
                raise RuntimeError(why)
        else:
            python = self.finder.get(refresh=True)
        if spec.commands is None and not python:
            raise RuntimeError(f"Не найден Python {_py_tag()} с pip: установите его с python.org "
                               "(галочка «Add python.exe to PATH») или поставьте модуль командой вручную")
        with self._lock:
            if self._state["status"] == "running":
                raise RuntimeError("Уже идёт установка другого модуля")
            staged = spec.commands is None and needs_staging(spec, self.data_dir)
            cmds = self.commands(spec, python, staged)
            self._cancel = False
            self._log.clear()
            self._state = {"status": "running", "module": spec.id, "step": 0, "steps": len(cmds),
                           "message": "Запускаю npm…" if spec.commands is not None else "Запускаю pip…",
                           "error": None, "needs_restart": False, "staged": staged}
        t = threading.Thread(target=self._run, args=(spec, python, staged), daemon=True)
        t.start()
        if wait:
            t.join()
        return self.state()

    @staticmethod
    def _phase(line: str) -> Optional[str]:
        low = line.strip().lower()
        if low.startswith(("collecting ", "downloading ")):
            return "Скачиваю: " + line.strip().split(" ", 1)[1][:80]
        if low.startswith("installing collected packages"):
            return "Устанавливаю пакеты…"
        if low.startswith("successfully installed"):
            return "Готово"
        if low.startswith(("added ", "changed ", "up to date")):  # npm
            return "Пакеты Node установлены"
        if "chrome" in low and ("download" in low or "found" in low or "ready" in low):
            return line.strip()[:100]
        return None

    def _prepare_pending(self) -> None:
        """Папка python.pending для новой установки. Незаконченная прошлая (без отметки) удаляется,
        законченная (ждёт перезапуска) остаётся: новый модуль ставится поверх неё."""
        pend = pending_dir(self.data_dir)
        if pend.exists() and not (pend / PENDING_MARK).exists():
            shutil.rmtree(pend, ignore_errors=True)
        pend.mkdir(parents=True, exist_ok=True)

    def _pip(self, cmds: list[list[str]], fail: str = "pip завершился с ошибкой") -> Optional[str]:
        """Выполняет команды по очереди. None — успех, "cancel" — отменено, иначе текст ошибки."""
        for i, cmd in enumerate(cmds, 1):
            self._set(step=i)
            target = _target_of(cmd)
            before = dist_snapshot(target) if target is not None else {}
            proc = self._popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               encoding="utf-8", errors="replace", **_no_window())
            with self._lock:
                self._proc = proc
            for line in proc.stdout or []:
                line = line.rstrip()
                if not line:
                    continue
                with self._lock:
                    self._log.append(line)
                msg = self._phase(line)
                if msg:
                    self._set(message=msg)
            code = proc.wait()
            with self._lock:
                self._proc = None
            if self._cancel:
                return "cancel"
            if code != 0:
                log_lines = self.state()["log"]
                if _locked_error(log_lines):
                    return "locked"
                tail = [x for x in log_lines if "error" in x.lower()][-3:]
                return fail + (": " + " ".join(tail) if tail else "")
            if target is not None:
                self._prune(target, before)
        return None

    def _prune(self, target: Path, before: dict[str, tuple]) -> None:
        """После шага pip --target: убрать метаданные прежних версий, которые pip оставил рядом с новыми."""
        try:
            fresh = {n for n, st in dist_snapshot(target).items() if before.get(n) != st}
            live = target == modules_dir(self.data_dir)
            removed = prune_dist_info(target, _trash_dir(self.data_dir) if live else None, fresh)
        except Exception as e:  # noqa: BLE001 — уборка не должна ломать установку; доделает запуск ядра
            log.warning("Модули: не удалось убрать лишние метаданные в %s: %s", target, e)
            return
        if removed:
            with self._lock:
                self._log.append("Убраны метаданные прежних версий: " + ", ".join(removed))

    def _run(self, spec: ModuleSpec, python: Optional[list[str]], staged: bool) -> None:
        try:
            Path(modules_dir(self.data_dir)).mkdir(parents=True, exist_ok=True)
            node = spec.commands is not None
            if staged:
                self._prepare_pending()
            err = self._pip(self.commands(spec, python, staged),
                            fail="Команда установки завершилась с ошибкой" if node else "pip завершился с ошибкой")
            if err == "locked" and not staged and not node:
                # pip упёрся в занятый файл в живой папке: скачиваем заново в python.pending,
                # перенос — при перезапуске (файлы уже в кэше pip, второй раз быстро)
                log.warning("Модули: файлы %s заняты — ставлю в %s", spec.id, pending_dir(self.data_dir))
                staged = True
                self._set(staged=True, message="Файлы заняты — скачиваю в отдельную папку…")
                self._prepare_pending()
                err = self._pip(self.commands(spec, python, staged=True))
            if err == "cancel":
                self._set(status="cancelled", message="Установка отменена")
                return
            if err == "locked":
                self._set(status="error", error=LOCKED_HINT)
                return
            if err:
                self._set(status="error", error=err)
                return
            if spec.after_install is not None:
                spec.after_install(self.data_dir)
            if staged:
                _write_pending_mark(self.data_dir, spec.id)
                self._set(status="restart", message=RESTART_MESSAGE, needs_restart=True)
                return
            importlib.invalidate_caches()
            ok, _ = _installed(spec)
            if spec.commands is not None:  # Node-модули запускаются отдельным процессом — перезапуск не нужен
                if ok:
                    self._set(status="done", message="Модуль установлен", needs_restart=False)
                else:
                    self._set(status="error", error="Команды прошли, но модуль не найден: " +
                              "; ".join(self.state()["log"][-2:])[:300])
                return
            # модуль с DLL (PyTorch) надёжнее подхватывается после перезапуска ядра
            self._set(status="done", message="Модуль установлен", needs_restart=not ok or "torch" in spec.imports)
        except Exception as e:  # noqa: BLE001 — причину показываем пользователю
            msg = str(e) or type(e).__name__
            if isinstance(e, PermissionError) or _locked_error([msg]):
                msg = LOCKED_HINT
            self._set(status="error", error=msg)
        finally:
            with self._lock:
                self._proc = None

    def cancel(self) -> dict:
        with self._lock:
            self._cancel = True
            proc = self._proc
        if proc is not None:
            try:
                proc.kill()
            except OSError:
                pass
        return self.state()


def make_router(data_dir: Path, installer: Optional[Installer] = None) -> APIRouter:
    router = APIRouter()
    inst = installer or Installer(data_dir, PythonFinder())

    def auto() -> bool:
        return inst.finder.get() is not None

    def must(mid: str) -> ModuleSpec:
        with _LOCK:
            spec = _REGISTRY.get(mid)
        if not spec:
            raise HTTPException(404, "Неизвестный модуль")
        return spec

    @router.get("/api/modules")
    def list_modules(refresh: bool = False):
        importlib.invalidate_caches()
        if refresh:
            inst.finder.get(refresh=True)
        return {**status_all(data_dir, auto()), "install": inst.state()}

    # объявлено до /api/modules/{mid}, иначе «install» примется за id модуля
    @router.get("/api/modules/install")
    def install_state():
        return inst.state()

    @router.post("/api/modules/install/cancel")
    def install_cancel():
        return inst.cancel()

    @router.get("/api/modules/{mid}")
    def get_module(mid: str):
        spec = must(mid)
        importlib.invalidate_caches()
        return module_status(spec, data_dir, auto())

    @router.post("/api/modules/{mid}/install")
    def install(mid: str):
        spec = must(mid)
        try:
            return inst.start(spec)
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from None

    return router


# ---------- встроенные описания ----------
# Ветки, которые добавляют функции, могут заменить запись своим register_module с тем же id.
register_module(ModuleSpec(
    id="torch",
    name="PyTorch (CPU)",
    purpose="Нейросетевые голоса Silero (с ударениями silero-stress) и «Мой голос» (перенос тембра OpenVoice)",
    imports=["torch"],
    # версия закреплена та же, что у «Живых сцен» (TORCH_VERSION): без неё pip ставил последнюю CPU-сборку
    # (2.9+), и после «Живых сцен» метаданные двух версий torch путали transformers
    pip=[f"torch=={TORCH_VERSION}"],
    pip_extra_args=["--index-url", "https://download.pytorch.org/whl/cpu"],
    size_hint="≈1 ГБ",
    used_by=["Голоса Silero", "Мой голос"],
    docs_url="https://pytorch.org/get-started/locally/",
))
