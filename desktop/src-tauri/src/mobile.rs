//! Android-«пульт»: только интерфейс. Ядро, рендер, голоса, кадры SD и MuseTalk работают на ПК;
//! телефон ходит к ядру по сети с токеном устройства (см. docs/android.md).

use crate::remote;

pub fn run() {
    tauri::Builder::default()
        // ссылка из QR (clipfactory://pair?…) открывает приложение и заполняет сопряжение
        .plugin(tauri_plugin_deep_link::init())
        .invoke_handler(tauri::generate_handler![remote::wake_pc, remote::download_file])
        .run(tauri::generate_context!())
        .expect("не удалось запустить Clip Factory");
}
