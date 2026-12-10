//! Команды «пульта» (Android-приложение; на ПК тоже зарегистрированы, но интерфейс их там не вызывает):
//! разбудить ПК (Wake-on-LAN) и скачать готовый ролик с ПК в «Загрузки» телефона.

use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::time::Duration;
use tauri::{AppHandle, Manager};

use crate::wol;

/// Разбудить компьютер: волшебный пакет на широковещательные адреса его сети (UDP 9 и 7).
/// Работает только из той же сети (Wi-Fi дома): через Tailscale/интернет широковещание не проходит.
#[tauri::command(async)]
pub fn wake_pc(macs: Vec<String>, broadcasts: Vec<String>) -> Result<usize, String> {
    wol::wake(&macs, &broadcasts)
}

/// Имя файла без путей и опасных символов; расширение — только из разрешённых.
pub fn safe_file_name(name: &str) -> String {
    let base = Path::new(name).file_name().and_then(|s| s.to_str()).unwrap_or("clip.mp4");
    let mut out: String = base
        .chars()
        .map(|c| if c.is_alphanumeric() || matches!(c, '.' | '-' | '_' | ' ') { c } else { '_' })
        .collect::<String>()
        .trim()
        .trim_start_matches('.')
        .chars()
        .take(100)
        .collect();
    let ext_ok = [".mp4", ".zip", ".jpg", ".png", ".wav"].iter().any(|e| out.to_lowercase().ends_with(e));
    if out.is_empty() {
        out = "clip".into();
    }
    if !ext_ok {
        out.push_str(".mp4");
    }
    out
}

/// Свободное имя: clip.mp4, clip (1).mp4, …
fn unique(dir: &Path, name: &str) -> PathBuf {
    let p = dir.join(name);
    if !p.exists() {
        return p;
    }
    let (stem, ext) = match name.rfind('.') {
        Some(i) => (&name[..i], &name[i..]),
        None => (name, ""),
    };
    (1..1000).map(|i| dir.join(format!("{stem} ({i}){ext}"))).find(|p| !p.exists()).unwrap_or(p)
}

/// Куда сохранять. Android: общая папка Download/ClipFactory (видна в «Файлах», ролики — в галерее);
/// если туда писать нельзя (Android 10 и старше без разрешения) — папка приложения.
fn download_dirs(app: &AppHandle) -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    if cfg!(target_os = "android") {
        dirs.push(PathBuf::from("/storage/emulated/0/Download/ClipFactory"));
    } else if let Ok(d) = app.path().download_dir() {
        dirs.push(d.join("ClipFactory"));
    }
    if let Ok(d) = app.path().app_data_dir() {
        dirs.push(d.join("downloads"));
    }
    dirs
}

/// Скачать файл с ядра на ПК потоком (без загрузки целиком в память). url — адрес ядра с токеном
/// (`http://<ПК>:8791/r/<токен>/api/…`); только http/https. Возвращает путь сохранённого файла.
#[tauri::command(async)]
pub fn download_file(app: AppHandle, url: String, file_name: String) -> Result<String, String> {
    if !(url.starts_with("http://") || url.starts_with("https://")) {
        return Err("Скачивать можно только с компьютера по http".into());
    }
    let agent = ureq::AgentBuilder::new()
        .timeout_connect(Duration::from_secs(10))
        .timeout_read(Duration::from_secs(60))
        .build();
    let resp = agent
        .get(&url)
        .call()
        .map_err(|e| match e {
            ureq::Error::Status(code, _) => format!("Компьютер ответил {code}"),
            ureq::Error::Transport(_) => "Компьютер недоступен: он спит или телефон не в той сети".to_string(),
        })?;
    let mut reader = resp.into_reader();
    let name = safe_file_name(&file_name);
    let mut last_err = String::from("нет папки для загрузок");
    for dir in download_dirs(&app) {
        if std::fs::create_dir_all(&dir).is_err() {
            last_err = format!("нельзя создать {}", dir.display());
            continue;
        }
        let dest = unique(&dir, &name);
        let tmp = dest.with_extension("part");
        let mut f = match std::fs::File::create(&tmp) {
            Ok(f) => f,
            Err(e) => {
                last_err = format!("нельзя писать в {}: {e}", dir.display());
                continue;
            }
        };
        let mut buf = vec![0u8; 256 * 1024];
        loop {
            let n = reader.read(&mut buf).map_err(|e| {
                let _ = std::fs::remove_file(&tmp);
                format!("Загрузка прервалась: {e}")
            })?;
            if n == 0 {
                break;
            }
            f.write_all(&buf[..n]).map_err(|e| {
                let _ = std::fs::remove_file(&tmp);
                format!("Не хватает места или нет доступа: {e}")
            })?;
        }
        f.sync_all().ok();
        drop(f);
        std::fs::rename(&tmp, &dest).map_err(|e| format!("Не удалось сохранить файл: {e}"))?;
        return Ok(dest.display().to_string());
    }
    Err(format!("Не удалось сохранить файл: {last_err}"))
}
