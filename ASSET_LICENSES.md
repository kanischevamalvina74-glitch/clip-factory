# Лицензии ассетов, шрифтов и зависимостей (ветка «Студия и персонаж»)

| Что | Где | Лицензия | Источник |
|---|---|---|---|
| Шрифт интерфейса **Inter** (variable, подмножества latin/cyrillic и др.) | npm-пакет `@fontsource-variable/inter` 5.x, файлы `.woff2` встраиваются Vite в `app/dist/assets` | SIL Open Font License 1.1 | https://github.com/rsms/inter, https://fontsource.org/fonts/inter (текст лицензии — `app/node_modules/@fontsource-variable/inter/LICENSE`) |
| Шрифт видео **Montserrat** (без изменений) | `core/clipfactory/fonts/` | SIL OFL 1.1 | `core/clipfactory/fonts/OFL.txt` |
| Графика персонажей: 4 стиля частей (голова, глаза, рот, волосы, тело, одежда, аксессуары), иконки интерфейса | `core/clipfactory/character/parts.py`, `app/src/icons.tsx` | собственная работа проекта, как и весь код (см. `LICENSE`) | нарисовано кодом специально для Clip Factory, сторонние ассеты не использовались |
| Тестовое фото `astronaut.jpg` | `core/tests/data/` | общественное достояние (работа NASA) | см. `core/tests/data/LICENSE.md` |
| Каскады Хаара для поиска лица | внутри пакета `opencv-python-headless` (не копируются в репозиторий) | Intel License Agreement (BSD-подобная), сама OpenCV 4.x — Apache 2.0 | https://github.com/opencv/opencv/tree/4.x/data/haarcascades |
| NumPy | зависимость ядра | BSD-3-Clause | https://numpy.org |

Музыка — см. [MUSIC_LICENSES.md](MUSIC_LICENSES.md). Голоса — см. [VOICE_LICENSES.md](VOICE_LICENSES.md).
