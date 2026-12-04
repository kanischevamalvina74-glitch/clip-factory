# «Живые сцены»: модели, облако и их лицензии

Ничего из этого **не входит в установщик**. PyTorch с CUDA и diffusers ставятся через
«Настройки» → «Модули», веса моделей качаются кнопками там же в папку данных
(`<папка данных>\live\models`), с докачкой и проверкой sha256. Ревизии репозиториев закреплены
в `core/clipfactory/live/catalog.py`. Лицензии сверены с карточками моделей 2026-12-04.
*Это описание, а не юридическая консультация.*

| Набор | Модель | Размер | Лицензия | Личное (настольная программа) | Платная веб-версия |
|---|---|---|---|---|---|
| Кадры сцен | DreamShaper 8 (SD 1.5), fp16, `Lykon/dreamshaper-8` | 2,1 ГБ | CreativeML OpenRAIL-M | да | да, с запретами приложения A (передать в условия сервиса) |
| Кадры сцен | LCM-LoRA SD 1.5, `latent-consistency/lcm-lora-sdv1-5` | 135 МБ | OpenRAIL++-M | да | да, с запретами лицензии |
| Кадры сцен | IP-Adapter Plus SD 1.5, `h94/IP-Adapter` | 98 МБ | Apache-2.0 | да | да |
| Кадры сцен | CLIP ViT-H/14 image encoder, `h94/IP-Adapter` | 2,5 ГБ | Apache-2.0 (веса OpenCLIP — MIT) | да | да |
| Губы под голос | MuseTalk 1.5 UNet, `TMElyralab/MuseTalk` | 3,4 ГБ | MIT (код и веса) | да | **проверить**: веса обучены на HDTF и закрытых данных, авторы просят согласовать коммерцию с владельцами HDTF |
| Губы под голос | SD VAE ft-MSE, `stabilityai/sd-vae-ft-mse` | 335 МБ | MIT | да | да |
| Губы под голос | Whisper tiny, `openai/whisper-tiny` | 151 МБ | Apache-2.0 | да | да |

Итого ≈4,9 ГБ (кадры) + ≈3,9 ГБ (губы). Безопасный фильтр Stable Diffusion не скачивается.
Код MuseTalk не скачивается: в `live/lipsync.py` повторены позиционное кодирование и нарезка
признаков Whisper (MIT, © 2024 Tencent Music Entertainment Group).

## Облачные сервисы (по ключам пользователя)

| Сервис | Для чего | Условия | Платная веб-версия |
|---|---|---|---|
| NVIDIA API Catalog (build.nvidia.com), бесплатный ключ | Кадры сцен (FLUX.1 [schnell], FLUX.2 [klein] 4B, SDXL Turbo — что ответит ключу), LLM для сценариев | [NVIDIA API Trial Terms of Service](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf): только пробное использование, тестирование и оценка, не production; NVIDIA может сохранять запросы | **нет** (нужна подписка NVIDIA AI Enterprise) |
| Groq (GroqCloud), бесплатный уровень | LLM для сценариев, Whisper для времени слов в субтитрах | [Groq Services Agreement](https://console.groq.com/docs/legal) | проверить условия и тариф |

Ключи хранятся только на компьютере пользователя: в «Диспетчере учётных данных» Windows
(keyring), а если он недоступен — в файле, зашифрованном Windows DPAPI. В API и журнал ключи не
попадают; отправляются только своему сервису.
