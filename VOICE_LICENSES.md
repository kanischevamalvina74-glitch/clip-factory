# Лицензии голосов

Файлы голосов **не лежат в репозитории** — приложение скачивает их по требованию в папку данных
(`voices/` для Piper, `voices/silero/` для Silero). Проверено 2026-12-04.

## Источники

| Движок | Модель | Откуда | Лицензия | Можно в платной веб-версии? |
|---|---|---|---|---|
| Piper | 4 голоса `ru_RU-*-medium` | https://huggingface.co/rhasspy/piper-voices (MODEL_CARD каждого голоса) | датасеты: CC0 (Денис, Дмитрий), CC BY-NC-SA 4.0 (Руслан), не указана (Ирина) | только Денис и Дмитрий |
| Silero | `v5_6_ru` (147,7 МБ) | https://models.silero.ai/models/tts/ru/v5_6_ru.pt, описание: https://github.com/snakers4/silero-models (README, models.yml) | **CC BY-NC 4.0** (основная лицензия репозитория) | **нет** — только личное некоммерческое использование |
| Silero | `v5_cis_base` (91,7 МБ) | https://models.silero.ai/models/tts/ru/v5_cis_base.pt | **MIT** ([LICENSE_CIS](https://github.com/snakers4/silero-models/blob/master/LICENSE_CIS)) | да (сохранить текст MIT) |
| «Мой голос» | конвертер тембра OpenVoice V2: `converter/config.json` + `converter/checkpoint.pth` (131,3 МБ) | https://huggingface.co/myshell-ai/OpenVoiceV2 (код: https://github.com/myshell-ai/OpenVoice, коммит 74a1d14) | **MIT** (README: «OpenVoice V1 and V2 are MIT Licensed. Free for both commercial and research use»; карточка HF: license mit) | да (сохранить текст MIT) |
| — | расстановка ударений `silero-stress` 1.5 | https://github.com/snakers4/silero-stress, PyPI `silero-stress` | **MIT** | да |

Цитата из README silero-models, раздел Licence: «All of the models are published under the main repo
license (i.e. CC-NC-BY) except for the `base` cis-tts models, which are under MIT.»

Контрольные суммы, полученные при загрузке в песочнице 2026-12-04 (приложение сверяет размер,
а sha256 записывает рядом с файлом при первой загрузке — `*.pt.sha256`):

- `v5_6_ru.pt` — 147 664 410 байт, sha256 `04cc9b1d08ce38bcaa9d02c488d80d3e6806d17f7eaa7c95982f36a3cbf50b2e`
- `v5_cis_base.pt` — 91 680 514 байт, sha256 `ba41b18f6a707ad93605a162998865e7c087153d2e010a26dd02229dab0e672a`

- OpenVoice V2 `checkpoint.pth` — 131 320 490 байт, sha256 `9652c27e92b6b2a91632590ac9962ef7ae2b712e5c5b7f4c34ec55ee2b37ab9e`;
  `config.json` — 838 байт, sha256 `9dfff60350b8c63f2c664efd92a61b2516efb22671466960f0e5dfebd881fa47`
  (для OpenVoice sha256 проверяется при каждой загрузке).

Образец для демонстрации переноса тембра (только в тестах в песочнице, в репозитории его нет):
LibriVox, «Народные русские сказки, выпуск 3», глава 1, чтец Hanna Ponomarenko, общественное
достояние (https://archive.org/details/russianfairytales3_2412_librivox, фрагмент 0:30–0:55).
Чужой голос без разрешения владельца для профиля использовать нельзя — приложение требует подтверждения.

Если Silero обновит файл на сервере, размер не совпадёт и загрузка честно упадёт с ошибкой —
тогда нужно обновить размер в `core/clipfactory/silero.py`.

## Платная веб-версия

В каталоге у каждого голоса есть `license_kind` (`free` / `noncommercial` / `unknown`) и
`personal_only`. Для будущей платной веб-версии показывать только `license_kind == "free"`:
это Денис, Дмитрий и 29 голосов `v5_cis_base`.

## Все голоса

Пол: в карточках Piper и в README Silero пол не указан. Он определён по имени; где имя ничего не
говорит — по средней высоте голоса в тестовом образце (пометка «по высоте голоса»). **Не проверено.**
«Может быть акцент» — диктор `v5_cis_base` записан как носитель другого языка (язык указан по
префиксу диктора в Silero), на слух качество не оценивалось.

| Голос | id | Движок | Пол* | Акцент | Лицензия | Свободная |
|---|---|---|---|---|---|---|
| Ирина | `ru_RU-irina-medium` | Piper | женский | — | датасет RHVoice, лицензия не указана | нет |
| Денис | `ru_RU-denis-medium` | Piper | мужской | — | датасет CC0 | да |
| Дмитрий | `ru_RU-dmitri-medium` | Piper | мужской | — | датасет CC0 | да |
| Руслан | `ru_RU-ruslan-medium` | Piper | мужской | — | датасет CC BY-NC-SA 4.0 (некоммерческое) | нет |
| Айдар | `silero-aidar` (`v5_6_ru`, `aidar`) | Silero | мужской | — | CC BY-NC 4.0 (только личное использование) | нет |
| Бая | `silero-baya` (`v5_6_ru`, `baya`) | Silero | женский | — | CC BY-NC 4.0 (только личное использование) | нет |
| Ксения | `silero-kseniya` (`v5_6_ru`, `kseniya`) | Silero | женский | — | CC BY-NC 4.0 (только личное использование) | нет |
| Ксеня | `silero-xenia` (`v5_6_ru`, `xenia`) | Silero | женский | — | CC BY-NC 4.0 (только личное использование) | нет |
| Евгений | `silero-eugene` (`v5_6_ru`, `eugene`) | Silero | мужской | — | CC BY-NC 4.0 (только личное использование) | нет |
| Айгуль | `silero-ru_aigul` (`v5_cis_base`, `ru_aigul`) | Silero | женский | может быть акцент: башкирский | MIT | да |
| Альбина | `silero-ru_albina` (`v5_cis_base`, `ru_albina`) | Silero | женский | может быть акцент: татарский | MIT | да |
| Александр | `silero-ru_alexandr` (`v5_cis_base`, `ru_alexandr`) | Silero | мужской | может быть акцент: эрзянский | MIT | да |
| Альфия | `silero-ru_alfia` (`v5_cis_base`, `ru_alfia`) | Silero | женский | может быть акцент: башкирский | MIT | да |
| Альфия 2 | `silero-ru_alfia2` (`v5_cis_base`, `ru_alfia2`) | Silero | женский | может быть акцент: башкирский | MIT | да |
| Богдан | `silero-ru_bogdan` (`v5_cis_base`, `ru_bogdan`) | Silero | мужской | может быть акцент: удмуртский | MIT | да |
| Дмитрий | `silero-ru_dmitriy` (`v5_cis_base`, `ru_dmitriy`) | Silero | мужской | может быть акцент: белорусский | MIT | да |
| Екатерина | `silero-ru_ekaterina` (`v5_cis_base`, `ru_ekaterina`) | Silero | женский | может быть акцент: чувашский | MIT | да |
| Вика | `silero-ru_vika` (`v5_cis_base`, `ru_vika`) | Silero | женский | может быть акцент: грузинский | MIT | да |
| Гамат | `silero-ru_gamat` (`v5_cis_base`, `ru_gamat`) | Silero | мужской | может быть акцент: азербайджанский | MIT | да |
| Игорь | `silero-ru_igor` (`v5_cis_base`, `ru_igor`) | Silero | мужской | может быть акцент: украинский | MIT | да |
| Карина | `silero-ru_karina` (`v5_cis_base`, `ru_karina`) | Silero | женский | может быть акцент: хакасский | MIT | да |
| Кеджилган | `silero-ru_kejilgan` (`v5_cis_base`, `ru_kejilgan`) | Silero | мужской (по высоте голоса) | может быть акцент: калмыцкий | MIT | да |
| Кермен | `silero-ru_kermen` (`v5_cis_base`, `ru_kermen`) | Silero | женский | может быть акцент: калмыцкий | MIT | да |
| Марат | `silero-ru_marat` (`v5_cis_base`, `ru_marat`) | Silero | мужской | может быть акцент: татарский | MIT | да |
| Мияу | `silero-ru_miyau` (`v5_cis_base`, `ru_miyau`) | Silero | мужской (по высоте голоса) | может быть акцент: башкирский | MIT | да |
| Нургуль | `silero-ru_nurgul` (`v5_cis_base`, `ru_nurgul`) | Silero | женский | может быть акцент: киргизский | MIT | да |
| Оксана | `silero-ru_oksana` (`v5_cis_base`, `ru_oksana`) | Silero | женский | может быть акцент: мокшанский | MIT | да |
| Онаой | `silero-ru_onaoy` (`v5_cis_base`, `ru_onaoy`) | Silero | женский (по высоте голоса) | может быть акцент: таджикский | MIT | да |
| Рамиля | `silero-ru_ramilia` (`v5_cis_base`, `ru_ramilia`) | Silero | женский | может быть акцент: башкирский | MIT | да |
| Роман | `silero-ru_roman` (`v5_cis_base`, `ru_roman`) | Silero | мужской | может быть акцент: украинский | MIT | да |
| Сафархуджа | `silero-ru_safarhuja` (`v5_cis_base`, `ru_safarhuja`) | Silero | мужской | может быть акцент: таджикский | MIT | да |
| Саида | `silero-ru_saida` (`v5_cis_base`, `ru_saida`) | Silero | женский | может быть акцент: узбекский | MIT | да |
| Сибдай | `silero-ru_sibday` (`v5_cis_base`, `ru_sibday`) | Silero | скорее мужской (по высоте голоса) | может быть акцент: хакасский | MIT | да |
| Зара | `silero-ru_zara` (`v5_cis_base`, `ru_zara`) | Silero | женский | может быть акцент: армянский | MIT | да |
| Жадыра | `silero-ru_zhadyra` (`v5_cis_base`, `ru_zhadyra`) | Silero | женский | может быть акцент: казахский | MIT | да |
| Жазира | `silero-ru_zhazira` (`v5_cis_base`, `ru_zhazira`) | Silero | женский | может быть акцент: казахский | MIT | да |
| Зинаида | `silero-ru_zinaida` (`v5_cis_base`, `ru_zinaida`) | Silero | женский | может быть акцент: якутский | MIT | да |
| Эдуард | `silero-ru_eduard` (`v5_cis_base`, `ru_eduard`) | Silero | мужской | может быть акцент: кабардино-черкесский | MIT | да |
