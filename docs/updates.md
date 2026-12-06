# Автообновление (Windows)

Приложение проверяет обновления через `tauri-plugin-updater`: при открытии настроек и по кнопке
«Проверить обновления». Новая версия скачивается, подпись проверяется, ядро останавливается, и
установщик NSIS ставит её в тихом режиме (`passive`) поверх старой. Папка данных (проекты, голоса,
модули) не трогается.

Без ключа подписи всё собирается и работает как раньше, а в настройках написано «обновления в этой
сборке не настроены».

## Один раз: настроить ключи

1. Создать пару ключей (на своём компьютере, приватный ключ никому не отдавать):
   ```bash
   cd desktop && npx tauri signer generate -w ~/.tauri/clipfactory.key
   ```
2. В репозитории GitHub → Settings → Secrets and variables → Actions:
   - **Secrets**: `TAURI_SIGNING_PRIVATE_KEY` — содержимое файла `clipfactory.key`;
     `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` — пароль, если задавали.
   - **Variables**: `CLIPFACTORY_UPDATER_PUBKEY` — содержимое `clipfactory.key.pub`.
3. Откуда приложение берёт `latest.json`. По умолчанию это последний релиз этого репозитория:
   `https://github.com/kanischevamalvina74-glitch/clip-factory/releases/latest/download/latest.json`.
   **Пока репозиторий приватный, эта ссылка без входа в GitHub не открывается**, и обновления не
   найдутся. Варианты:
   - сделать репозиторий (или только релизы в отдельном публичном репозитории) публичным;
   - выложить `latest.json` и установщик на свой сервер и задать адрес в переменной
     `CLIPFACTORY_UPDATE_URL`.

Потеряли приватный ключ — уже установленные копии не смогут обновиться автоматически, только
переустановкой. Храните ключ в менеджере паролей.

## Каждый релиз

1. Поднять версию в `desktop/src-tauri/tauri.conf.json` и `desktop/src-tauri/Cargo.toml` (одинаково).
2. Поставить тег и отправить его:
   ```bash
   git tag v0.2.0 && git push origin v0.2.0
   ```
3. Workflow «Windows installer» проверит, что тег совпадает с версией, соберёт и подпишет установщик
   и создаст релиз с файлами `ClipFactory_0.2.0_x64-setup.exe`, `.sig` и `latest.json`
   (`packaging/make_latest_json.py`).
