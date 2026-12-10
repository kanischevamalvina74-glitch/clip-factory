"""latest.json для tauri-plugin-updater из собранного установщика (NSIS) или AppImage.

Запуск (в CI после `tauri build` с ключом подписи):
    python packaging/make_latest_json.py <папка bundle> <тег> <owner/repo> <выходная папка> [заметки]
        [--platform windows-x86_64|linux-x86_64] [--merge <старый latest.json>]

--platform (по умолчанию windows-x86_64): какой файл искать —
    windows-x86_64: bundle/nsis/*-setup.exe и .sig;
    linux-x86_64:   bundle/appimage/*.AppImage и .sig (сам себя обновляет только AppImage, .deb — через apt).
--merge: latest.json, уже лежащий в релизе (его собрала сборка другой платформы). Если версия
    та же, записи других платформ сохраняются, и в релизе остаётся один общий latest.json.

Кладёт в выходную папку файл с именем без пробелов (GitHub заменяет пробелы в именах
ассетов, ссылка бы сломалась), его подпись .sig и latest.json.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

# платформа updater -> (шаблон файла в папке bundle, имя ассета в релизе)
PLATFORMS: dict[str, tuple[str, str]] = {
    "windows-x86_64": ("*-setup.exe", "ClipFactory_{version}_x64-setup.exe"),
    "linux-x86_64": ("*.AppImage", "ClipFactory_{version}_amd64.AppImage"),
}


def build(bundle_dir: Path, tag: str, repo: str, out: Path, notes: str = "",
          platform: str = "windows-x86_64", merge: Path | None = None) -> dict:
    if platform not in PLATFORMS:
        raise SystemExit(f"неизвестная платформа {platform}; есть: {', '.join(PLATFORMS)}")
    pattern, asset = PLATFORMS[platform]
    version = tag.removeprefix("v")
    found = sorted(p for p in bundle_dir.glob(pattern) if version in p.name)
    if len(found) != 1:
        raise SystemExit(f"ожидался один файл {pattern} версии {version} в {bundle_dir}, "
                         f"найдено: {[p.name for p in found]}")
    src = found[0]
    sig = src.with_name(src.name + ".sig")
    if not sig.is_file():
        raise SystemExit(f"нет подписи {sig.name}: сборка шла без TAURI_SIGNING_PRIVATE_KEY?")
    out.mkdir(parents=True, exist_ok=True)
    name = asset.format(version=version)
    shutil.copyfile(src, out / name)
    shutil.copyfile(sig, out / (name + ".sig"))
    platforms: dict[str, dict] = {}
    if merge is not None and merge.is_file():
        old = json.loads(merge.read_text(encoding="utf-8"))
        if old.get("version") == version:
            platforms.update(old.get("platforms") or {})
            notes = notes or old.get("notes") or ""
        else:
            print(f"merge: в {merge} версия {old.get('version')}, а не {version} — старые записи не беру",
                  file=sys.stderr)
    platforms[platform] = {
        "signature": sig.read_text(encoding="utf-8").strip(),
        "url": f"https://github.com/{repo}/releases/download/{tag}/{name}",
    }
    data = {
        "version": version,
        "notes": notes,
        "pub_date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": dict(sorted(platforms.items())),
    }
    (out / "latest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def main(argv: list[str]) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bundle_dir", type=Path)
    ap.add_argument("tag")
    ap.add_argument("repo")
    ap.add_argument("out", type=Path)
    ap.add_argument("notes", nargs="?", default="")
    ap.add_argument("--platform", default="windows-x86_64", choices=sorted(PLATFORMS))
    ap.add_argument("--merge", type=Path, default=None)
    a = ap.parse_args(argv)
    data = build(a.bundle_dir, a.tag, a.repo, a.out, a.notes, a.platform, a.merge)
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
