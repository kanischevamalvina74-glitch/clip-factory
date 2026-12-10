"""Правки проекта Android после `tauri android init` (папка desktop/src-tauri/gen/android не хранится в git).

1. Разрешает http к ядру на ПК (usesCleartextTraffic=true и в release): ядро в домашней сети и в Tailscale
   отвечает по http. Трафик Tailscale шифрует WireGuard; в обычной Wi-Fi — см. docs/android.md, «Безопасность».
2. Скачивание в общую папку Download/ClipFactory на Android 9–10 (WRITE_EXTERNAL_STORAGE до API 29,
   requestLegacyExternalStorage). На Android 11+ разрешение не нужно.
3. Подпись release-сборки из keystore.properties (если файл есть — его создаёт workflow из секретов).

Запуск: python desktop/scripts/android_patch.py  (идемпотентно: повторный запуск ничего не ломает).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

GEN = Path(__file__).resolve().parents[1] / "src-tauri" / "gen" / "android"


def patch_manifest(p: Path) -> None:
    s = p.read_text("utf-8")
    s = s.replace('android:usesCleartextTraffic="${usesCleartextTraffic}"', 'android:usesCleartextTraffic="true"')
    if "usesCleartextTraffic" not in s:
        s = s.replace("<application", '<application\n        android:usesCleartextTraffic="true"', 1)
    if "requestLegacyExternalStorage" not in s:
        s = s.replace("<application", '<application\n        android:requestLegacyExternalStorage="true"', 1)
    if "WRITE_EXTERNAL_STORAGE" not in s:
        s = s.replace(
            "<application",
            '<uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE" android:maxSdkVersion="29" />\n    <application',
            1,
        )
    p.write_text(s, "utf-8")


SIGNING = '''
    signingConfigs {
        create("release") {
            val keystorePropertiesFile = rootProject.file("keystore.properties")
            if (keystorePropertiesFile.exists()) {
                val keystoreProperties = java.util.Properties()
                keystoreProperties.load(java.io.FileInputStream(keystorePropertiesFile))
                keyAlias = keystoreProperties["keyAlias"] as String
                keyPassword = keystoreProperties["password"] as String
                storeFile = file(keystoreProperties["storeFile"] as String)
                storePassword = keystoreProperties["password"] as String
            }
        }
    }
'''


def patch_gradle(p: Path) -> None:
    s = p.read_text("utf-8")
    # http и в release (шаблон Tauri разрешает его только в debug)
    s = re.sub(r'manifestPlaceholders\["usesCleartextTraffic"\]\s*=\s*"false"',
               'manifestPlaceholders["usesCleartextTraffic"] = "true"', s)
    if 'create("release")' not in s and (GEN / "keystore.properties").exists():
        s = s.replace("android {", "android {" + SIGNING, 1)
        s = re.sub(r'(getByName\("release"\)\s*\{)',
                   r'\1\n            signingConfig = signingConfigs.getByName("release")', s, count=1)
    p.write_text(s, "utf-8")


def main() -> int:
    manifest = GEN / "app" / "src" / "main" / "AndroidManifest.xml"
    gradle = GEN / "app" / "build.gradle.kts"
    if not manifest.is_file() or not gradle.is_file():
        print(f"Нет проекта Android в {GEN}: сначала выполните `npx tauri android init` в папке desktop/")
        return 1
    patch_manifest(manifest)
    patch_gradle(gradle)
    print("Проект Android подготовлен:", GEN)
    return 0


if __name__ == "__main__":
    sys.exit(main())
