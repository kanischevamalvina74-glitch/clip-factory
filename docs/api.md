# HTTP API ядра

Ядро Clip Factory — приложение FastAPI (`core/clipfactory/main.py`, функция `create_app`). Интерфейс,
оболочка Tauri и пульт на Android работают только через этот API.

- Адрес: `http://127.0.0.1:8790`, все маршруты — под `/api/…`. Доступ с телефона (если включён) — тот же API
  на порту `8791` с токеном устройства, см. [android.md](android.md).
- Живая схема со всеми полями и типами — http://127.0.0.1:8790/docs (Swagger) и `/openapi.json` при запущенном ядре.
- Полный список маршрутов из кода: `cd core && python scripts/api_routes.py` (таблица Markdown). Если
  добавили маршрут — допишите его сюда.
- Ответы и ошибки — JSON. Текст ошибки в `detail` на русском и показывается пользователю как есть.
  Частые коды: `404` — нет такого объекта, `409` — объект ещё не готов (например, нет сценария), `413` —
  слишком большой файл, `422` — неверные данные, `502` — не ответила модель или внешний сервис.
- Долгие операции (рендер, скачивание моделей и голосов, установка модулей, генерация персонажа) не держат
  запрос: они ставятся в фон, а их ход читается отдельным `GET`.

Ниже: метод, путь, назначение и главные параметры. `?x` — параметр запроса, «тело» — JSON (поля со `*`
обязательные), «файл» — `multipart/form-data`.

## Доступ

**Настольная версия.** Ядро слушает только `127.0.0.1`, входа нет.

**Веб-версия** (`CLIPFACTORY_AUTH=1`, [accounts.md](accounts.md)). Всё под `/api/`, кроме `/api/health`
и `/api/auth/*`, требует сессию: cookie, которую ставят `login`/`register`, или заголовок
`Authorization: Bearer <токен>`. Без неё — `401 «Войдите в аккаунт»`. Общие настройки сервера меняет только
администратор (`403`). Серии, ролики и очередь у каждого пользователя свои (чужой ролик — `404`);
персонажи, голоса, бренд и музыка пока общие для сервера.

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/auth/me` | Включён ли вход, текущий пользователь, открыта ли регистрация |
| POST | `/api/auth/register` | Регистрация. Тело: `email*`, `password*`, `name`. Возвращает пользователя и токен, ставит cookie |
| POST | `/api/auth/login` | Вход. Тело: `email*`, `password*` |
| POST | `/api/auth/logout` | Выход: закрывает сессию и стирает cookie |

В настольной версии `register` и `login` отвечают `404 «Вход выключен»`.

## Система, настройки, первый запуск

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/health` | Жив ли ядро: версия, провайдер и модель LLM, редакция продукта |
| GET | `/api/settings` | Настройки (ключи API скрыты) |
| PUT | `/api/settings` | Частичное обновление настроек. Тело — фрагмент настроек |
| POST | `/api/settings/test` | Проверить связь с моделью; тело — необязательные несохранённые настройки `llm` |
| GET | `/api/llm/models` | Модели в Ollama. `?base_url` — другой адрес Ollama |
| POST | `/api/llm/pull` | Скачать модель в Ollama (в фоне). Тело: `model` |
| GET | `/api/llm/pull` | Ход скачивания модели |
| GET | `/api/setup/status` | Состояние мастера первого запуска: модель, голос, Ollama. `?check_llm` — проверить и модель |
| POST | `/api/setup/done` | Отметить мастер пройденным |
| POST | `/api/brand/logo` | Загрузить логотип бренда (файл) |
| DELETE | `/api/brand/logo` | Удалить логотип |

## Серии

| Метод | Путь | Что делает |
|---|---|---|
| POST | `/api/series` | Новая серия роликов по теме. Тело: `theme*`, `count`, `length_s`, `voice`, `character`, `auto_render`, `template_id`. Сценарии пишутся в фоне |
| GET | `/api/series` | Список серий |
| GET | `/api/series/{sid}` | Серия с её роликами |
| DELETE | `/api/series/{sid}` | Удалить серию вместе с роликами |
| POST | `/api/series/{sid}/render` | Пакетный рендер всех роликов со сценарием. `?only_missing` — только ещё не отрендеренные |
| POST | `/api/series/{sid}/translate` | Копия серии на другом языке. Тело: `lang*`, `voice`. Перевод идёт в фоне |
| GET | `/api/series/{sid}/export` | Что войдёт в архив: готовые ролики и те, что ещё нужно отрендерить |
| GET | `/api/series/{sid}/export.zip` | Архив серии: MP4, обложки и файл описаний |

## Ролики (проекты)

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/projects` | Список роликов |
| POST | `/api/projects` | Новый ролик. Тело: `title`, `theme`, `length_s`, `script` (готовый сценарий — тогда модель не вызывается) |
| GET | `/api/projects/{pid}` | Ролик: сценарий, состояние, настройки звука и персонажа |
| PUT | `/api/projects/{pid}` | Изменить ролик. Тело: `title`, `script`, `audio`, `character`, `live` |
| DELETE | `/api/projects/{pid}` | Удалить ролик и его файлы |
| POST | `/api/projects/{pid}/regenerate` | Написать сценарий заново. Тело: `hint` — пожелание к модели |
| POST | `/api/projects/{pid}/chat` | Правка сценария репликой в чате. Тело: `message*` |
| GET | `/api/projects/{pid}/scenes/{idx}/preview.png` | Кадр сцены. `?t` — момент внутри сцены, `?scale` |
| POST | `/api/projects/{pid}/translate` | Перевести ролик. Тело: `lang*`, `voice` |
| GET | `/api/translate/langs` | Языки перевода и голоса для них |

### Хук первых 3 секунд

| Метод | Путь | Что делает |
|---|---|---|
| POST | `/api/hook/check` | Проверить ещё не сохранённый текст по правилам. Тело: `text*`, `voiceover`, `lang` |
| GET | `/api/projects/{pid}/hook` | Оценка хука ролика и советы |
| POST | `/api/projects/{pid}/hook/suggest` | Варианты хука от модели |
| POST | `/api/projects/{pid}/hook` | Поставить хук в первую сцену. Тело: `text*`, `voiceover`, `lang` |

### Звук ролика

| Метод | Путь | Что делает |
|---|---|---|
| POST | `/api/projects/{pid}/music` | Своя музыка ролика (файл) |
| DELETE | `/api/projects/{pid}/music` | Убрать свою музыку |
| GET | `/api/projects/{pid}/recordings` | Записи своего голоса по сценам |
| POST | `/api/projects/{pid}/recordings/{key}` | Загрузить запись для сцены (файл) |
| GET | `/api/projects/{pid}/recordings/{key}.wav` | Прослушать запись |
| DELETE | `/api/projects/{pid}/recordings/{key}` | Удалить запись |

## Рендер и очередь

| Метод | Путь | Что делает |
|---|---|---|
| POST | `/api/projects/{pid}/render` | Поставить рендер в очередь. `?kind=full` (по умолчанию) или `preview` — быстрый предпросмотр. Без сценария — `409` |
| GET | `/api/projects/{pid}/video` | Готовый MP4 (`?kind=preview` — предпросмотр). Если ролик в S3 — `307` на временную ссылку |
| GET | `/api/jobs` | Очередь задач рендера |
| POST | `/api/jobs/{jid}/cancel` | Отменить задачу |
| GET | `/api/workers` | Воркеры рендера за сутки: живые ли, потоки, текущая задача, длина очереди ([workers.md](workers.md)) |

## Монтаж (редактор)

`core/clipfactory/editor_api.py`.

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/editor/meta` | Справочник редактора: форматы, роли сцен, действия ИИ-режиссёра, стикеры, шаблоны монтажа, площадки |
| GET | `/api/edit-templates/{tid}/preview.png` | Миниатюра шаблона монтажа. `?scale` |
| GET | `/api/projects/{pid}/edit` | Настройки монтажа ролика: формат, стиль субтитров, стикеры, слова и др. |
| PUT | `/api/projects/{pid}/edit` | Частичное изменение настроек монтажа |
| GET | `/api/projects/{pid}/timeline` | Таймлайн: длительности сцен, отрезки голоса, музыка |
| GET | `/api/projects/{pid}/frame.png` | Кадр ролика в момент `?t` (с), `?scale` |
| GET | `/api/projects/{pid}/safe` | Что в ролике попадает под интерфейс выбранной площадки (TikTok, Reels, Shorts) |
| POST | `/api/projects/{pid}/director` | ИИ-режиссёр: действие над сценарием. Тело: `action*`, `extra` |
| POST | `/api/projects/{pid}/template/{tid}` | Применить шаблон ролика. `?rewrite=true` — ещё и переписать текст под шаблон моделью |
| PUT | `/api/projects/{pid}/words` | Сохранить точное время слов субтитров. Тело: `words*` |
| DELETE | `/api/projects/{pid}/words` | Сбросить время слов к расчётному |
| POST | `/api/projects/{pid}/stickers/auto` | Расставить стикеры автоматически |
| GET | `/api/projects/{pid}/beats` | Сетка бита музыки для синхронизации. `?unit=half|beat|bar` |
| GET | `/api/projects/{pid}/cover.jpg` | Обложка ролика. `?scale`, `?download` |
| GET | `/api/projects/{pid}/export` | Название, описание и строки об авторстве музыки для публикации |

### Видеовставки (B-roll) и музыка из сети

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/broll/status` | Заданы ли ключи Pexels и Pixabay |
| PUT | `/api/broll/keys` | Сохранить ключи стоков |
| GET | `/api/broll/search` | Поиск видео. `?q`, `?provider`, `?page` |
| GET | `/api/broll/thumb` | Миниатюра найденного видео через ядро. `?url` |
| POST | `/api/projects/{pid}/broll` | Поставить вставку фоном сцены. Тело: `scene*`, `item*` |
| DELETE | `/api/projects/{pid}/broll/{scene}` | Убрать вставку со сцены |
| POST | `/api/projects/{pid}/broll/auto` | Подобрать вставки по тексту сцен. Тело: `provider`, `scenes`, `overwrite` |
| GET | `/api/music/web/search` | Поиск музыки со свободной лицензией. `?q`, `?source`, `?page` |
| POST | `/api/projects/{pid}/music/web` | Взять найденный трек в ролик (с лицензией и автором) |

## Шаблоны и раскадровка

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/templates` | Все макеты сцен: базовые (их выбирает ИИ) и макеты шаблонов роликов |
| GET | `/api/templates/{tid}/preview.png` | Миниатюра макета сцены. `?scale` |
| POST | `/api/projects/{pid}/card-image` | Картинка для карточки «Сетки карточек» (файл PNG/JPG/WEBP). Ответ: `path` для `cards[i].image` |
| POST | `/api/storyboard/parse` | Разобрать раскадровку из текста или таблицы. Тело: `text*`, `llm`, `voice_speed` |
| POST | `/api/storyboard/check` | Проверить раскадровку: тайминги, длина текста. Тело: `storyboard*`, `voice_speed` |
| POST | `/api/storyboard/create` | Ролик по раскадровке. Тело: `storyboard*`, `character_id`, `voice`, `live`, `engine`, `skill_id`, `render` |
| GET | `/api/skills` | «Скилы» — рецепты роликов для модели (встроенные и свои) |
| POST | `/api/skills` | Новый скил. Тело: `name*`, `beats*`, `description`, `goal`, `tone`, … |
| PUT | `/api/skills/{sid}` | Изменить свой скил |
| DELETE | `/api/skills/{sid}` | Удалить свой скил |
| POST | `/api/skills/{sid}/duplicate` | Копия скила (в том числе встроенного) |
| POST | `/api/skills/from-storyboard` | Скил из готовой раскадровки. Тело: `storyboard*`, `name`, `description` |
| POST | `/api/skills/{sid}/generate` | Раскадровка по скилу и теме. Тело: `topic*`, `character`, `length_s`, `voice_speed` |

Подробнее — [storyboard.md](storyboard.md).

## Голоса и музыка

`core/clipfactory/library_api.py`.

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/voices` | Голоса Piper и Silero: установлен ли, язык, лицензия |
| POST | `/api/voices/{vid}/download` | Скачать голос (в фоне) |
| DELETE | `/api/voices/{vid}` | Удалить голос |
| GET | `/api/voices/{vid}/preview.wav` | Пример звучания. `?speed` |
| GET | `/api/myvoice` | «Мой голос»: модель, профили, настройки |
| PUT | `/api/myvoice/settings` | Настройки «Моего голоса» |
| POST | `/api/myvoice/model/download` | Скачать модель клонирования голоса |
| DELETE | `/api/myvoice/model` | Удалить модель |
| POST | `/api/myvoice/profiles` | Новый профиль по записи (файл). Поля формы: `name`, `consent` — согласие владельца голоса обязательно |
| DELETE | `/api/myvoice/profiles/{prof}` | Удалить профиль |
| GET | `/api/myvoice/profiles/{prof}/sample.wav` | Исходная запись профиля |
| GET | `/api/myvoice/profiles/{prof}/preview.wav` | Пример речи этим голосом. `?voice`, `?speed` |
| GET | `/api/music` | Библиотека музыки (CC0) |
| POST | `/api/music/{tid}/download` | Скачать трек |
| DELETE | `/api/music/{tid}` | Удалить трек |
| GET | `/api/music/{tid}/preview` | Прослушать трек |

Подробнее — [voices.md](voices.md).

## Персонажи

`core/clipfactory/main.py` и `core/clipfactory/character/api.py`.

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/characters` | Список персонажей |
| POST | `/api/characters` | Сохранить нового персонажа. Тело — персонаж |
| GET | `/api/characters/{cid}` | Персонаж |
| PUT | `/api/characters/{cid}` | Изменить персонажа |
| DELETE | `/api/characters/{cid}` | Удалить персонажа |
| GET | `/api/character/catalog` | Каталог частей (первая версия редактора) |
| POST | `/api/character/svg` | SVG персонажа в позе (первая версия). Тело: `character*`, `pose` |
| POST | `/api/character/from-photo` | Персонаж по фото: черты лица разбираются локально, фото не сохраняется. Файл, `?style`, `?name` |
| GET | `/api/character/v2` | Каталог редактора: типы, виды, части, стили, эмоции |
| POST | `/api/character/random` | Случайный персонаж. Тело: `kind`, `species`, `style`, `seed`, `name`, `keep` |
| POST | `/api/character/default` | Персонаж по умолчанию для типа и вида. `?kind`, `?species`, `?style` |
| POST | `/api/character/presets` | Миниатюры вариантов одной части. Тело: `character*`, `part*`, `size` |
| GET | `/api/character/species-thumb/{species}` | Миниатюра вида. `?style` |
| POST | `/api/character/view` | SVG в позе и эмоции без сохранения. Тело: `character*`, `pose`, `emotion` |
| POST | `/api/character/reference.png` | PNG-референс несохранённого персонажа (для «Живых сцен») |
| GET | `/api/characters/{cid}/reference.png` | PNG-референс сохранённого персонажа. `?height` |
| GET | `/api/character/gen/options` | Генерация нейросетью: стили, движки, доступность |
| POST | `/api/characters/{cid}/generate` | Запустить генерацию картинок персонажа «Из фото» или «По описанию» (форма: `description`, `style`, `mode`, `count`, `photo`, …) |
| GET | `/api/character/gen/jobs/{jid}` | Ход генерации |
| POST | `/api/character/gen/jobs/{jid}/cancel` | Отменить генерацию |
| GET | `/api/characters/{cid}/portraits` | Сгенерированные варианты |
| GET | `/api/characters/{cid}/portraits/{vid}.png` | Картинка варианта |
| PUT | `/api/characters/{cid}/portrait` | Выбрать «портрет» — референс для кадров. Тело: `variant_id` |
| DELETE | `/api/characters/{cid}/portraits/{vid}` | Удалить вариант |

Подробнее — [character.md](character.md), [character-gen.md](character-gen.md).

## Модули и «Моушн»

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/modules` | Дополнительные модули (PyTorch, «Живые сцены», Whisper, …): установлен ли, размер. `?refresh` |
| GET | `/api/modules/{mid}` | Один модуль |
| POST | `/api/modules/{mid}/install` | Установить модуль (в фоне, через pip) |
| GET | `/api/modules/install` | Ход текущей установки |
| POST | `/api/modules/install/cancel` | Отменить установку |
| GET | `/api/asr` | Состояние «Whisper на компьютере» для точного времени слов |
| GET | `/api/motion` | «Моушн»: движок (HyperFrames / Remotion), Node.js и браузер, причина недоступности. `?refresh` |
| GET | `/api/motion/templates` | Шаблоны моушн-слоя: титры, хук, CTA, переходы |
| POST | `/api/motion/test` | Тестовый рендер моушн-слоя |
| GET | `/api/motion/test` | Ход тестового рендера |
| GET | `/api/motion/test/video` | Результат тестового рендера |
| GET | `/api/motion/presets` | Сторонние наборы приёмов моушн-дизайна (remotion-dev/skills, delphi-ai/animate-skill) и предупреждение: лицензии у них нет |
| POST | `/api/motion/presets/{sid}` | Скачать набор в папку данных для личного использования. Тело: `consent` — без согласия `400` |
| DELETE | `/api/motion/presets/{sid}` | Удалить набор |

## «Живые сцены» и облако

`core/clipfactory/live/api.py`.

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/gpu` | Видеокарта и видеопамять. `?refresh` |
| GET | `/api/live/status` | «Живые сцены»: что доступно, профиль видеокарты, модели и ход скачивания, движки, условия облака |
| POST | `/api/live/models/{pid}/download` | Скачать модель (с докачкой) |
| POST | `/api/live/models/{pid}/cancel` | Остановить скачивание |
| DELETE | `/api/live/models/{pid}` | Удалить модель |
| GET | `/api/cloud` | Облачные сервисы: заданы ли ключи (сами ключи не возвращаются) |
| PUT | `/api/cloud/keys` | Сохранить ключи облака (NVIDIA, Groq) — в зашифрованное хранилище |
| GET | `/api/cloud/groq/models` | Модели Groq |
| GET | `/api/cloud/nvidia/models` | Модели NVIDIA |
| POST | `/api/cloud/nvidia/check` | Проверить ключ NVIDIA |

## Доступ с телефона

`core/clipfactory/remote.py`, подробнее — [android.md](android.md). Настройки меняются только с самого
компьютера и только из окна Clip Factory (`403` иначе).

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/remote` | Включён ли доступ, адрес и порт, сопряжённые телефоны |
| PUT | `/api/remote` | Включить или выключить, адрес и порт. Тело: `enabled`, `bind`, `port` |
| POST | `/api/remote/pairing` | Показать одноразовый код сопряжения (и QR) |
| DELETE | `/api/remote/pairing` | Отменить код |
| DELETE | `/api/remote/devices/{device_id}` | Отключить телефон (его токен сразу перестаёт работать) |
| POST | `/api/remote/pair` | Телефон: сопряжение по коду, в ответ — токен устройства. Тело: `code*`, `name` |
| GET | `/api/remote/me` | Телефон: проверка связи и данные для Wake-on-LAN |
| DELETE | `/api/remote/me` | Телефон: отключить себя |
| GET | `/api/remote/download/{pid}` | Телефон: готовый ролик файлом (с поддержкой Range). `?kind` |
