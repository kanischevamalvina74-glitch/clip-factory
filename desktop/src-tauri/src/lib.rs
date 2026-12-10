//! Clip Factory: оболочка для Windows и Linux (`shell.rs`, запускает ядро) и Android-«пульт»
//! (`mobile.rs`, только интерфейс, ядро — на ПК). Общие команды пульта — `remote.rs`, Wake-on-LAN — `wol.rs`.

mod remote;
mod wol;

#[cfg(desktop)]
mod shell;

#[cfg(mobile)]
mod mobile;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    #[cfg(desktop)]
    shell::run();
    #[cfg(mobile)]
    mobile::run();
}
