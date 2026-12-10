//! Оболочка Clip Factory для Windows и Linux (AppImage, .deb). На Android не собирается (см. mobile.rs).
//!
//! При запуске показывается заставка, ядро (clipfactory-core.exe, FastAPI на
//! 127.0.0.1:8790) поднимается в отдельном потоке, оболочка ждёт ответа
//! /api/health и только потом открывает главное окно с интерфейсом.
//! Главный поток не ждёт ядро никогда (урок Amadeus: синхронное ожидание
//! вешало окно — «Не отвечает», Application Hang 1002).
//!
//! Журналы: %APPDATA%\ClipFactory\logs\ (desktop.log — оболочка, core.log — ядро).
//! Папка данных: настраивается в приложении, хранится в %APPDATA%\ClipFactory\desktop.json.
//! Linux: всё в $XDG_DATA_HOME/ClipFactory (обычно ~/.local/share/ClipFactory): данные, logs/,
//! desktop.json — та же папка, что у ядра, запущенного из исходников.
//!
//! Обновления: tauri-plugin-updater. Публичный ключ и адрес latest.json задаются при сборке
//! (CLIPFACTORY_UPDATER_PUBKEY, CLIPFACTORY_UPDATE_URL). Без ключа сборка работает, а
//! проверка обновлений честно отвечает «не настроены».

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_updater::UpdaterExt;

const PORT: u16 = 8790;
/// Сколько ждём первого ответа ядра. Холодный старт с HDD бывает долгим.
const START_TIMEOUT: Duration = Duration::from_secs(180);
const VERSION: &str = env!("CARGO_PKG_VERSION");
/// Публичный ключ подписи обновлений (minisign, из `tauri signer generate`). Задаётся при сборке.
const UPDATER_PUBKEY: Option<&str> = option_env!("CLIPFACTORY_UPDATER_PUBKEY");
/// Откуда брать latest.json. Задаётся при сборке; по умолчанию — последний релиз на GitHub.
const UPDATE_URL: Option<&str> = option_env!("CLIPFACTORY_UPDATE_URL");
const DEFAULT_UPDATE_URL: &str =
    "https://github.com/kanischevamalvina74-glitch/clip-factory/releases/latest/download/latest.json";

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

// ---------- пути ----------

/// %APPDATA%\ClipFactory — журналы и desktop.json (маленькие файлы).
#[cfg(windows)]
fn appdata_root() -> PathBuf {
    std::env::var_os("APPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir)
        .join("ClipFactory")
}

/// Linux и прочие: $XDG_DATA_HOME/ClipFactory, по умолчанию ~/.local/share/ClipFactory.
/// Там же журналы (logs/), desktop.json и данные по умолчанию.
#[cfg(not(windows))]
fn appdata_root() -> PathBuf {
    let xdg = std::env::var_os("XDG_DATA_HOME").map(PathBuf::from).filter(|p| p.is_absolute());
    xdg.or_else(|| std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".local").join("share")))
        .unwrap_or_else(std::env::temp_dir)
        .join("ClipFactory")
}

fn logs_dir() -> PathBuf {
    appdata_root().join("logs")
}

fn config_path() -> PathBuf {
    appdata_root().join("desktop.json")
}

fn now_secs() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}

/// Строка в desktop.log. Ошибки записи журнала игнорируем: журнал не должен ронять приложение.
fn log(msg: &str) {
    let dir = logs_dir();
    let _ = std::fs::create_dir_all(&dir);
    if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(dir.join("desktop.log")) {
        let _ = writeln!(f, "[{}] {}", now_secs(), msg);
    }
}

/// Если журнал вырос больше 5 МБ, старый откладываем в *.old.log.
fn rotate(path: &Path) {
    if let Ok(meta) = std::fs::metadata(path) {
        if meta.len() > 5 * 1024 * 1024 {
            let old = path.with_extension("old.log");
            let _ = std::fs::remove_file(&old);
            let _ = std::fs::rename(path, old);
        }
    }
}

#[derive(Default, Serialize, Deserialize, Clone)]
struct DesktopConfig {
    /// Своя папка данных (проекты, ролики, голоса, музыка, модули). None — по умолчанию.
    data_dir: Option<String>,
}

fn load_config() -> DesktopConfig {
    std::fs::read_to_string(config_path())
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

fn save_config(cfg: &DesktopConfig) -> Result<(), String> {
    let _ = std::fs::create_dir_all(appdata_root());
    let text = serde_json::to_string_pretty(cfg).map_err(|e| e.to_string())?;
    std::fs::write(config_path(), text).map_err(|e| format!("не удалось сохранить настройки оболочки: {e}"))
}

fn writable_dir(dir: &Path) -> bool {
    if std::fs::create_dir_all(dir).is_err() {
        return false;
    }
    let probe = dir.join(".cf-write-test");
    let ok = std::fs::write(&probe, b"ok").is_ok();
    let _ = std::fs::remove_file(probe);
    ok
}

/// Папка данных по умолчанию:
/// 1) если уже есть данные от запуска из исходников (%APPDATA%\ClipFactory\settings.json) — она;
/// 2) <папка установки>\data — так данные лежат там, куда поставили программу (например, D:);
///    деинсталлятор Tauri удаляет только свои файлы, папку data он не трогает;
/// 3) %LOCALAPPDATA%\ClipFactory\data, если в папку установки писать нельзя.
#[cfg(windows)]
fn default_data_dir() -> PathBuf {
    let legacy = appdata_root();
    if legacy.join("settings.json").is_file() {
        return legacy;
    }
    if let Some(dir) = std::env::current_exe().ok().and_then(|p| p.parent().map(|d| d.join("data"))) {
        if writable_dir(&dir) {
            return dir;
        }
    }
    std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(appdata_root)
        .join("ClipFactory")
        .join("data")
}

/// Linux: папка установки (/usr/lib/…, смонтированный AppImage) только для чтения, поэтому данные —
/// в ~/.local/share/ClipFactory, как у ядра из исходников (clipfactory.config.default_data_dir).
#[cfg(not(windows))]
fn default_data_dir() -> PathBuf {
    appdata_root()
}

fn data_dir() -> PathBuf {
    match load_config().data_dir {
        Some(d) if !d.trim().is_empty() => PathBuf::from(d),
        _ => default_data_dir(),
    }
}

// ---------- ядро ----------

struct CoreState {
    child: Mutex<Option<Child>>,
    /// Идёт запуск: второй запуск в это время не начинаем.
    starting: AtomicBool,
}

fn addr() -> SocketAddr {
    SocketAddr::from(([127, 0, 0, 1], PORT))
}

fn port_open() -> bool {
    TcpStream::connect_timeout(&addr(), Duration::from_millis(300)).is_ok()
}

/// Ядро отвечает 200 на /api/health и это именно Clip Factory.
fn core_healthy() -> bool {
    let Ok(mut s) = TcpStream::connect_timeout(&addr(), Duration::from_millis(300)) else {
        return false;
    };
    let _ = s.set_read_timeout(Some(Duration::from_secs(3)));
    let _ = s.set_write_timeout(Some(Duration::from_secs(3)));
    let req = format!("GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nConnection: close\r\n\r\n");
    if s.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut buf = Vec::new();
    let _ = s.take(64 * 1024).read_to_end(&mut buf);
    let text = String::from_utf8_lossy(&buf);
    text.starts_with("HTTP/1.1 200") && text.contains("\"ok\":true") && text.contains("Clip Factory")
}

fn resource_dir(app: &AppHandle) -> PathBuf {
    app.path()
        .resource_dir()
        .ok()
        .or_else(|| std::env::current_exe().ok().and_then(|p| p.parent().map(Path::to_path_buf)))
        .unwrap_or_default()
}

fn core_log_path() -> PathBuf {
    logs_dir().join("core.log")
}

fn spawn_core(app: &AppHandle) -> Result<Child, String> {
    let res = resource_dir(app);
    let data = data_dir();
    std::fs::create_dir_all(&data).map_err(|e| format!("не удалось создать папку данных {}: {e}", data.display()))?;
    let _ = std::fs::create_dir_all(logs_dir());
    let log_path = core_log_path();
    rotate(&log_path);
    let out = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log_path)
        .map_err(|e| format!("не удалось открыть журнал {}: {e}", log_path.display()))?;
    let err = out.try_clone().map_err(|e| e.to_string())?;

    // ffmpeg и piper лежат рядом в bin/ и piper/ — ядро находит их через PATH. В .deb для Linux
    // bin/ нет: там ffmpeg системный (зависимость пакета), он найдётся дальше по PATH.
    let mut paths = vec![res.join("bin"), res.join("piper")];
    if let Some(old) = std::env::var_os("PATH") {
        paths.extend(std::env::split_paths(&old));
    }
    let path_var = std::env::join_paths(paths).map_err(|e| e.to_string())?;

    let exe = res.join("core").join(if cfg!(windows) { "clipfactory-core.exe" } else { "clipfactory-core" });
    let mut cmd = if exe.is_file() {
        let mut c = Command::new(&exe);
        c.current_dir(res.join("core"));
        c
    } else {
        // Запуск из исходников (cargo tauri dev): системный Python и папка core/ репозитория.
        let src = std::env::current_dir()
            .unwrap_or_default()
            .ancestors()
            .map(|p| p.join("core"))
            .find(|p| p.join("clipfactory").join("main.py").is_file())
            .ok_or_else(|| format!("не найдено ядро: нет {}", exe.display()))?;
        let default_python = if cfg!(windows) { "python" } else { "python3" };
        let python = std::env::var("CLIPFACTORY_PYTHON").unwrap_or_else(|_| default_python.into());
        let mut c = Command::new(python);
        c.args(["-m", "clipfactory"]).current_dir(src);
        c
    };
    cmd.env("CLIPFACTORY_DATA", &data)
        .env("CLIPFACTORY_PORT", PORT.to_string())
        .env("CLIPFACTORY_PARENT_PID", std::process::id().to_string())
        .env("PYTHONUNBUFFERED", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .env("PATH", path_var)
        .stdin(Stdio::null())
        .stdout(Stdio::from(out))
        .stderr(Stdio::from(err));
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // Скрытая консоль: ядро и запущенные им ffmpeg/piper не мигают окнами cmd.
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        // Своя группа процессов: при остановке гасим ядро вместе с ffmpeg/piper (kill -- -PGID).
        cmd.process_group(0);
        // AppImage подставляет свои LD_LIBRARY_PATH/PYTHONHOME для оболочки; собранному ядру
        // (у PyInstaller свои библиотеки) и системному ffmpeg они только мешают.
        if std::env::var_os("APPIMAGE").is_some() {
            for var in ["LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH"] {
                cmd.env_remove(var);
            }
        }
    }
    let child = cmd.spawn().map_err(|e| format!("не удалось запустить ядро: {e}"))?;
    log(&format!("core spawned pid={} data={}", child.id(), data.display()));
    Ok(child)
}

/// Останавливает ядро вместе с дочерними процессами (ffmpeg, piper).
fn stop_core(app: &AppHandle) {
    let Some(state) = app.try_state::<CoreState>() else { return };
    let child = state.child.lock().ok().and_then(|mut g| g.take());
    if let Some(mut child) = child {
        let pid = child.id();
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            let _ = Command::new("taskkill")
                .args(["/PID", &pid.to_string(), "/T", "/F"])
                .creation_flags(CREATE_NO_WINDOW)
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status();
        }
        #[cfg(unix)]
        {
            // Ядро запущено в своей группе (process_group(0)): SIGTERM всей группе, потом SIGKILL.
            let group = format!("-{pid}");
            let _ = Command::new("kill").args(["-TERM", "--", &group]).stdout(Stdio::null()).stderr(Stdio::null()).status();
            let t = Instant::now();
            while t.elapsed() < Duration::from_secs(3) {
                if matches!(child.try_wait(), Ok(Some(_))) {
                    break;
                }
                std::thread::sleep(Duration::from_millis(100));
            }
            let _ = Command::new("kill").args(["-KILL", "--", &group]).stdout(Stdio::null()).stderr(Stdio::null()).status();
        }
        let _ = child.kill();
        let _ = child.wait();
        log(&format!("core stopped pid={pid}"));
    }
}

/// Запускает ядро (если оно ещё не отвечает) и ждёт /api/health.
/// progress(сек) вызывается раз в секунду. Вызывать только НЕ из главного потока.
fn ensure_core(app: &AppHandle, progress: &dyn Fn(u64)) -> Result<(), String> {
    if core_healthy() {
        log("core already healthy on :8790");
        return Ok(());
    }
    let state = app.state::<CoreState>();
    let have_child = state.child.lock().map(|g| g.is_some()).unwrap_or(false);
    if !have_child {
        if port_open() {
            return Err(format!(
                "Порт {PORT} занят другой программой. Закройте её (или старое окно Clip Factory) и нажмите «Повторить»."
            ));
        }
        let child = spawn_core(app)?;
        *state.child.lock().map_err(|e| e.to_string())? = Some(child);
    }
    let started = Instant::now();
    let mut last_tick = 0;
    loop {
        if core_healthy() {
            log(&format!("core healthy after {} s", started.elapsed().as_secs()));
            return Ok(());
        }
        // Ядро упало на старте — не ждём 3 минуты.
        if let Ok(mut guard) = state.child.lock() {
            if let Some(child) = guard.as_mut() {
                if let Ok(Some(status)) = child.try_wait() {
                    guard.take();
                    return Err(format!(
                        "Ядро завершилось при запуске ({status}). Подробности в журнале: {}",
                        core_log_path().display()
                    ));
                }
            }
        }
        if started.elapsed() > START_TIMEOUT {
            return Err(format!(
                "Ядро не ответило за {} с. Подробности в журнале: {}",
                START_TIMEOUT.as_secs(),
                core_log_path().display()
            ));
        }
        let secs = started.elapsed().as_secs();
        if secs != last_tick {
            last_tick = secs;
            progress(secs);
        }
        std::thread::sleep(Duration::from_millis(250));
    }
}

// ---------- окна ----------

fn splash_update(app: &AppHandle, state: &str, text: &str) {
    if let Some(w) = app.get_webview_window("splash") {
        let payload = json!({ "state": state, "text": text, "log": core_log_path().display().to_string() });
        let _ = w.eval(&format!("window.cfSplash && window.cfSplash({payload})"));
    }
}

fn open_main(app: &AppHandle) {
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.eval("location.reload()");
        let _ = main.show();
        let _ = main.set_focus();
    } else {
        let built = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
            .title("Clip Factory")
            .inner_size(1440.0, 900.0)
            .min_inner_size(1000.0, 640.0)
            .center()
            .build();
        if let Err(e) = built {
            log(&format!("main window failed: {e}"));
            splash_update(app, "error", &format!("Не удалось открыть окно: {e}"));
            return;
        }
    }
    if let Some(splash) = app.get_webview_window("splash") {
        let _ = splash.close();
    }
}

/// Фоновый запуск: заставка → ядро → главное окно.
fn start_in_background(app: AppHandle) {
    if app.state::<CoreState>().starting.swap(true, Ordering::SeqCst) {
        return;
    }
    std::thread::spawn(move || {
        splash_update(&app, "starting", "Запускаю ядро…");
        let progress = |s: u64| splash_update(&app, "starting", &format!("Запускаю ядро… {s} с"));
        match ensure_core(&app, &progress) {
            Ok(()) => open_main(&app),
            Err(e) => {
                log(&format!("start failed: {e}"));
                splash_update(&app, "error", &e);
            }
        }
        app.state::<CoreState>().starting.store(false, Ordering::SeqCst);
    });
}

// ---------- команды для интерфейса ----------

fn info_value() -> Value {
    let cfg = load_config();
    json!({
        "version": VERSION,
        "data_dir": data_dir().display().to_string(),
        "default_data_dir": default_data_dir().display().to_string(),
        "custom_data_dir": cfg.data_dir.is_some(),
        "logs_dir": logs_dir().display().to_string(),
        "core_log": core_log_path().display().to_string(),
        "port": PORT,
        "updates_configured": non_empty(UPDATER_PUBKEY).is_some(),
        "os": std::env::consts::OS,
        // Linux: обновляется сам только AppImage; .deb обновляется новым пакетом через apt.
        "self_update": self_update_supported(),
    })
}

#[tauri::command]
fn desktop_info() -> Value {
    info_value()
}

/// Повторить запуск с заставки.
#[tauri::command]
fn retry_core(app: AppHandle) {
    start_in_background(app);
}

/// Перезапуск ядра из настроек. async: ожидание идёт не в главном потоке.
#[tauri::command(async)]
fn restart_core(app: AppHandle) -> Result<Value, String> {
    stop_core(&app);
    let t = Instant::now();
    while port_open() && t.elapsed() < Duration::from_secs(10) {
        std::thread::sleep(Duration::from_millis(200));
    }
    ensure_core(&app, &|_| {})?;
    Ok(info_value())
}

/// Сменить папку данных (None/пусто — вернуть по умолчанию) и перезапустить ядро.
/// Данные из старой папки не переносятся автоматически.
#[tauri::command(async)]
fn set_data_dir(app: AppHandle, path: Option<String>) -> Result<Value, String> {
    let path = path.map(|p| p.trim().trim_matches('"').to_string()).filter(|p| !p.is_empty());
    if let Some(p) = &path {
        let dir = PathBuf::from(p);
        if !dir.is_absolute() {
            let example = if cfg!(windows) { "D:\\ClipFactory\\data" } else { "/home/user/ClipFactory" };
            return Err(format!("Укажите полный путь, например {example}"));
        }
        if !writable_dir(&dir) {
            return Err(format!("В папку {} нельзя записывать", dir.display()));
        }
    }
    save_config(&DesktopConfig { data_dir: path })?;
    log(&format!("data dir set to {}", data_dir().display()));
    restart_core(app)
}

/// Открыть папку в Проводнике (Linux — xdg-open): "data" — данные, "logs" — журналы.
#[tauri::command]
fn open_folder(which: String) -> Result<(), String> {
    let dir = match which.as_str() {
        "data" => data_dir(),
        "logs" => logs_dir(),
        _ => return Err("неизвестная папка".into()),
    };
    let _ = std::fs::create_dir_all(&dir);
    let program = if cfg!(windows) { "explorer" } else if cfg!(target_os = "macos") { "open" } else { "xdg-open" };
    Command::new(program).arg(&dir).spawn().map(|_| ()).map_err(|e| e.to_string())
}

// ---------- обновления ----------

fn non_empty(v: Option<&'static str>) -> Option<&'static str> {
    v.map(str::trim).filter(|s| !s.is_empty())
}

/// Может ли эта сборка поставить обновление сама. Windows — да (NSIS), Linux — только AppImage
/// (переменная APPIMAGE задаётся рантаймом AppImage); .deb ставится заново через apt.
fn self_update_supported() -> bool {
    cfg!(windows) || cfg!(target_os = "macos") || std::env::var_os("APPIMAGE").is_some()
}

fn update_url() -> &'static str {
    non_empty(UPDATE_URL).unwrap_or(DEFAULT_UPDATE_URL)
}

fn updater(app: &AppHandle) -> Result<tauri_plugin_updater::Updater, String> {
    let key = non_empty(UPDATER_PUBKEY).ok_or_else(|| "Обновления в этой сборке не настроены".to_string())?;
    let url = tauri::Url::parse(update_url()).map_err(|e| format!("неверный адрес обновлений: {e}"))?;
    app.updater_builder()
        .pubkey(key)
        .endpoints(vec![url])
        .map_err(|e| e.to_string())?
        .build()
        .map_err(|e| e.to_string())
}

/// Есть ли новая версия. Ничего не скачивает.
#[tauri::command]
async fn check_update(app: AppHandle) -> Result<Value, String> {
    let up = updater(&app)?;
    let found = up.check().await.map_err(|e| format!("Не удалось проверить обновления: {e}"))?;
    log(&format!("update check: {}", found.as_ref().map(|u| u.version.as_str()).unwrap_or("нет")));
    Ok(match found {
        Some(u) => json!({
            "available": true,
            "current": VERSION,
            "version": u.version,
            "notes": u.body,
            "date": u.date.map(|d| d.to_string()),
        }),
        None => json!({ "available": false, "current": VERSION }),
    })
}

/// Скачать, проверить подпись, остановить ядро и поставить обновление.
/// Установщик NSIS сам закрывает программу и запускает новую версию; в AppImage файл заменяется на месте.
#[tauri::command]
async fn install_update(app: AppHandle) -> Result<(), String> {
    if !self_update_supported() {
        return Err("Пакет .deb обновляется новым пакетом: скачайте clip-factory_<версия>_amd64.deb со страницы \
                    релизов и выполните sudo apt install ./<файл>.deb"
            .into());
    }
    let up = updater(&app)?;
    let Some(u) = up.check().await.map_err(|e| format!("Не удалось проверить обновления: {e}"))? else {
        return Err("Обновлений нет".into());
    };
    log(&format!("update download {} -> {}", VERSION, u.version));
    let bytes = u
        .download(|_, _| {}, || {})
        .await
        .map_err(|e| format!("Не удалось скачать обновление: {e}"))?;
    stop_core(&app);
    log("update install");
    u.install(bytes).map_err(|e| format!("Не удалось установить обновление: {e}"))?;
    app.restart();
}

#[tauri::command]
fn quit_app(app: AppHandle) {
    app.exit(0);
}

pub fn run() {
    log(&format!("Clip Factory {VERSION} start"));
    tauri::Builder::default()
        // Первым: второй запуск только поднимает уже открытое окно.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            let w = app.get_webview_window("main").or_else(|| app.get_webview_window("splash"));
            if let Some(w) = w {
                let _ = w.unminimize();
                let _ = w.show();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(CoreState { child: Mutex::new(None), starting: AtomicBool::new(false) })
        .setup(|app| {
            start_in_background(app.handle().clone());
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            crate::remote::wake_pc,
            crate::remote::download_file,
            desktop_info,
            retry_core,
            restart_core,
            set_data_dir,
            open_folder,
            check_update,
            install_update,
            quit_app
        ])
        .build(tauri::generate_context!())
        .expect("не удалось запустить Clip Factory")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                stop_core(app);
            }
        });
}
