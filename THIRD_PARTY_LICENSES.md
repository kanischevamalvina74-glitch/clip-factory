# Сторонние компоненты установщика Windows и пакетов Linux

Установщик Clip Factory кладёт рядом с программой несколько сторонних частей. Тексты лицензий
копируются при сборке в папку `licenses\` внутри папки установки.

| Компонент | Где лежит после установки | Лицензия | Источник |
|---|---|---|---|
| **FFmpeg** 8.1 (сборка BtbN, win64, GPL, static) | `bin\ffmpeg.exe` | GNU GPL v3 (сборка включает libx264 и другие GPL-библиотеки) | https://github.com/BtbN/FFmpeg-Builds, исходники: https://ffmpeg.org/download.html |
| **FFmpeg** 8.1 (сборка BtbN, linux64, GPL, static; только в AppImage) | `bin/ffmpeg` | GNU GPL v3 (как и сборка для Windows) | https://github.com/BtbN/FFmpeg-Builds, исходники: https://ffmpeg.org/download.html |
| **Piper** (`piper-tts` 1.9.0) с onnxruntime и espeak-ng | `piper\piper.exe`, `piper\_internal\` | GNU GPL v3 (Piper, espeak-ng); onnxruntime — MIT | https://github.com/OHF-Voice/piper1-gpl, https://pypi.org/project/piper-tts/ |
| Python 3.12 и пакеты ядра (FastAPI, Starlette, Uvicorn, Pydantic, Pillow, httpx) | `core\_internal\` | PSF, MIT, BSD, HPND (Pillow) | https://www.python.org, https://pypi.org |
| OpenCV (`opencv-python-headless`) | `core\_internal\cv2\` | Apache-2.0 (+ лицензии сторонних частей в `cv2\LICENSE-3RD-PARTY.txt`) | https://github.com/opencv/opencv-python |
| NumPy | `core\_internal\numpy\` | BSD-3-Clause | https://numpy.org |
| silero-stress 1.5 (словари ударений; работает только с PyTorch из «Модулей») | `core\_internal\silero_stress\` | MIT | https://pypi.org/project/silero-stress/ |
| Шрифт Montserrat | `core\_internal\clipfactory\fonts\` | SIL OFL 1.1 | https://github.com/JulietaUla/Montserrat |
| Tauri (+ плагины single-instance, updater), WebView2 (загрузчик) | `clipfactory.exe` | MIT / Apache-2.0; WebView2 — лицензия Microsoft | https://tauri.app |
| keyring (хранение ключей Groq/NVIDIA в «Диспетчере учётных данных») | `core\_internal\keyring\` | MIT | https://pypi.org/project/keyring/ |
| psutil («Доступ с телефона»: MAC и широковещательный адрес для Wake-on-LAN) | `core\_internal\psutil\` | BSD-3-Clause | https://github.com/giampaolo/psutil |
| segno (QR-код сопряжения с телефоном) | `core\_internal\segno\` | BSD-3-Clause | https://github.com/heuer/segno |
| ureq (скачивание роликов с ПК в пульте; без TLS) | `clipfactory.exe`, APK пульта | MIT / Apache-2.0 | https://github.com/algesten/ureq |

Модели «Живых сцен» (Stable Diffusion 1.5, IP-Adapter, MuseTalk и др.), PyTorch и diffusers в установщик
не входят — они качаются по требованию; их лицензии — в `LIVE_MODELS_LICENSES.md`.

## Почему ffmpeg и Piper — отдельные программы

FFmpeg-сборка с H.264 (libx264) и Piper распространяются по GPLv3. В Clip Factory они **не
встроены в код ядра**: ядро (`clipfactory-core.exe`) запускает `ffmpeg.exe` и `piper.exe` как
внешние процессы, передавая им данные через стандартный ввод/вывод и файлы. Это важно, потому что
код самого Clip Factory проприетарный (см. `LICENSE`).

При распространении установщика третьим лицам GPLv3 требует дать получателю доступ к исходному коду
этих компонентов (ссылки выше) и текст лицензии (`licenses\FFMPEG-LICENSE-GPLv3.txt`,
`licenses\PIPER-COPYING-GPLv3.txt`). *Это описание, а не юридическая консультация.*

Для будущей платной веб-версии ffmpeg и Piper работают на сервере и пользователю не передаются;
отдельные лицензии голосов (например, CC BY-NC-SA у голоса «Руслан») при этом всё равно действуют.

## Что не входит в установщик

- **Голоса Piper/Silero**, модели OpenVoice и **музыка** — скачиваются в приложении по требованию, лицензии указаны в разделе «Голоса» README и в `MUSIC_LICENSES.md`.
- **PyTorch** и другие тяжёлые модули — ставятся пользователем отдельно («Настройки» → «Модули»).
- **faster-whisper** и CTranslate2 (MIT), модели Whisper от SYSTRAN (MIT) — модуль «Whisper на компьютере», ставится и скачивается по требованию.
- **Ollama** и языковые модели — ставятся отдельно.
- **«Моушн»** (анимированные титры, хук, концовка, переходы) — движки на Node.js ставятся кнопкой в «Модулях»
  командой npm в `<папка данных>\modules\node\<движок>`; их исходники не входят ни в установщик, ни в репозиторий:
  - **HyperFrames** (`hyperframes`, HeyGen) — Apache-2.0, https://github.com/heygen-com/hyperframes. Основной движок.
  - **Remotion** (`remotion`, `@remotion/cli`) — Remotion License: бесплатно для частных лиц и компаний до 3 человек;
    для коммерческого использования большей компанией нужна лицензия компании (https://www.remotion.dev/license).
  - **Remocn** — компоненты для Remotion, MIT (https://github.com/Remocn/remocn); на них действует и лицензия Remotion.
  - **React** — MIT. **Chrome Headless Shell** для рендера скачивают сами движки (лицензии Chromium/Google).
  - Шаблоны «Моушн» (`core/clipfactory/motion/templates.py`, `motion/remotion_project/`) написаны для Clip Factory.
  - «Пресеты моушна» (remotion-dev/skills, delphi-ai/animate-skill) **без лицензии**: в репозиторий не входят;
    программа по явному согласию скачивает их только в папку данных пользователя для личного использования.

## Linux (AppImage и .deb)

Раскладка та же, только без `.exe` и с прямыми слешами: `core/clipfactory-core`, `piper/piper`, `licenses/`.
В **AppImage** лежит статический `bin/ffmpeg` (BtbN linux64, GPLv3, отдельная программа — как на Windows).
В **.deb** своего ffmpeg нет: пакет зависит от системного `ffmpeg` (Depends: ffmpeg), который ставит apt
из репозитория дистрибутива под его лицензией. WebView — системный WebKitGTK 4.1 (LGPL), в пакеты не входит.
Ключи облачных сервисов на Linux хранятся через `keyring` в Secret Service (GNOME Keyring / KWallet).

## Android-«пульт» (APK)

В APK только интерфейс (React) и оболочка Tauri; ядро, ffmpeg, Piper и модели в него не входят.

| Компонент | Лицензия | Источник |
|---|---|---|
| Tauri 2 (Android: wry, tao, tauri-android) | MIT / Apache-2.0 | https://tauri.app |
| tauri-plugin-deep-link (ссылка `clipfactory://pair` из QR) | MIT / Apache-2.0 | https://github.com/tauri-apps/plugins-workspace |
| ureq | MIT / Apache-2.0 | https://github.com/algesten/ureq |
| React, React DOM | MIT | https://react.dev |
| Шрифт Inter (@fontsource-variable/inter) | SIL OFL 1.1 | https://github.com/rsms/inter |
| AndroidX (из шаблона Tauri) | Apache-2.0 | https://developer.android.com/jetpack/androidx |

Плагин Tauri для сканирования QR (`barcode-scanner`) **не используется**: на Android он тянет закрытую
библиотеку Google ML Kit (`play-services-mlkit-barcode-scanning`). QR читает системная камера телефона.

