"""Список маршрутов HTTP API ядра — чтобы сверять docs/api.md с кодом.

Запуск из core/:  python scripts/api_routes.py
Печатает таблицу Markdown: метод, путь, функция и файл. Ядро создаётся во временной папке данных,
ничего не запускает и в сеть не ходит.
"""

from __future__ import annotations

import inspect
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.routing import APIRoute  # noqa: E402

from clipfactory.main import create_app  # noqa: E402


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(data_dir=Path(tmp))
        print("| Метод | Путь | Функция |")
        print("|---|---|---|")
        for route in app.routes:
            if not isinstance(route, APIRoute):
                continue
            src = Path(inspect.getsourcefile(route.endpoint) or "?").as_posix().split("clipfactory/")[-1]
            methods = ", ".join(sorted(route.methods))
            print(f"| {methods} | `{route.path}` | `{route.endpoint.__name__}` ({src}) |")


if __name__ == "__main__":
    main()
