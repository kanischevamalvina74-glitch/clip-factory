"""latest.json для tauri-plugin-updater из собранного установщика NSIS.

Запуск (в CI после `tauri build` с ключом подписи):
    python packaging/make_latest_json.py <папка bundle/nsis> <тег> <owner/repo> <выходная папка>

Кладёт в выходную папку установщик с именем без пробелов (GitHub заменяет пробелы
в именах ассетов, ссылка бы сломалась), его подпись .sig и latest.json.
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


def build(nsis_dir: Path, tag: str, repo: str, out: Path, notes: str = "") -> dict:
    version = tag.removeprefix("v")
    exes = sorted(p for p in nsis_dir.glob("*-setup.exe") if version in p.name)
    if len(exes) != 1:
        raise SystemExit(f"ожидался один установщик версии {version} в {nsis_dir}, найдено: {[p.name for p in exes]}")
    exe = exes[0]
    sig = exe.with_name(exe.name + ".sig")
    if not sig.is_file():
        raise SystemExit(f"нет подписи {sig.name}: сборка шла без TAURI_SIGNING_PRIVATE_KEY?")
    out.mkdir(parents=True, exist_ok=True)
    name = f"ClipFactory_{version}_x64-setup.exe"
    shutil.copyfile(exe, out / name)
    shutil.copyfile(sig, out / (name + ".sig"))
    data = {
        "version": version,
        "notes": notes,
        "pub_date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": {
            "windows-x86_64": {
                "signature": sig.read_text(encoding="utf-8").strip(),
                "url": f"https://github.com/{repo}/releases/download/{tag}/{name}",
            }
        },
    }
    (out / "latest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


if __name__ == "__main__":
    if len(sys.argv) < 5:
        raise SystemExit(__doc__)
    nsis, tag, repo, out = sys.argv[1:5]
    notes = sys.argv[5] if len(sys.argv) > 5 else ""
    print(json.dumps(build(Path(nsis), tag, repo, Path(out), notes), ensure_ascii=False, indent=2))
