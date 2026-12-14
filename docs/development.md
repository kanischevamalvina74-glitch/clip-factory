# Разработка

Как запустить программу из исходников — в [README](../README.md#для-разработчиков). Здесь — проверки
перед коммитом, покрытие тестами и прочее для разработчика.

## Проверки перед коммитом (pre-commit)

В корне лежит `.pre-commit-config.yaml`: перед каждым коммитом запускаются те же проверки, что в
[CI](../.github/workflows/ci.yml), только для изменённых файлов.

```bash
pip install pre-commit
pre-commit install              # один раз в клоне: ставит хук в .git/hooks
pre-commit run --all-files      # проверить весь репозиторий вручную
```

Что проверяется:

| Хук | Что делает |
|---|---|
| `end-of-file-fixer`, `trailing-whitespace`, `mixed-line-ending` | перевод строки в конце файла, без пробелов в конце строк, только LF (исправляют сами) |
| `check-yaml`, `check-toml`, `check-merge-conflict` | файлы разбираются, нет забытых меток конфликта |
| `check-added-large-files` | новый файл не больше 1 МБ (модели и видео в репозиторий не кладём) |
| `ruff-check` | Ruff по `core/clipfactory` и `core/tests`, правила из `core/pyproject.toml` |
| `mypy-core` | mypy ядра с настройками `[tool.mypy]` из `core/pyproject.toml` |
| `tsc-app`, `eslint-app` | `npm run typecheck` и `npm run lint` в `app/` |

mypy, tsc и ESLint берутся из вашего окружения, поэтому перед коммитом:

- активируйте venv ядра, в котором стоит `core/requirements-lint.txt` (там mypy и всё, что он импортирует);
- в `app/` выполните `npm ci`.

Хуки только проверяют и не переформатируют код. `ruff format` в проекте не используется: код ему не
соответствует, и массовое переформатирование не делаем. Чужой код (`core/clipfactory/third_party/`) и
шрифты хуки пропускают.

Пропустить проверки в исключительном случае: `git commit --no-verify` (CI всё равно их запустит).

## Настройки редактора

`.editorconfig` в корне описывает текущий стиль: UTF-8, LF, перевод строки в конце файла; отступ 2 пробела
(TypeScript, JS, JSON, YAML, CSS, HTML), 4 пробела — Python (строка до 120 символов, как в Ruff), Rust и TOML.
VS Code понимает его с расширением EditorConfig, JetBrains — сразу.

## Покрытие тестами

Настройки — в `core/.coveragerc` (считается пакет `clipfactory` без `third_party/` и тестов). `pytest-cov`
входит в `core/requirements-dev.txt`.

```bash
cd core
python -m pytest -q --cov --cov-report=term       # итог по модулям в терминале
python -m pytest -q --cov --cov-report=html       # подробный отчёт в core/htmlcov/index.html
```

На Python 3.12+ покрытие считается через `sys.monitoring` (`core = sysmon`) и почти не замедляет тяжёлые тесты
рендера; на 3.11 работает обычный трассировщик, тогда тесты рендера идут в несколько раз дольше.

В CI покрытие печатается в журнале задачи «Ядро (pytest)», а на Ubuntu ещё и таблицей в сводке запуска
(Summary). Внешние сервисы покрытия (Codecov и т. п.) не подключены.

**Текущее покрытие: 90,9 %** строк (17 049 строк, из них не покрыто 1 556) — 12.12.2026, Linux,
Python 3.12, SQLite: 533 теста прошли, 5 пропущены. Меньше всего покрыты `live/lipsync.py` (26 %, MuseTalk
без видеокарты не запускается), `library_api.py` (67 %), `live/local_sd.py` (74 %), `keystore.py` (76 %).

## Список маршрутов API

```bash
cd core && python scripts/api_routes.py
```

Печатает все маршруты ядра таблицей Markdown — чтобы сверить с [api.md](api.md) после добавления нового.
