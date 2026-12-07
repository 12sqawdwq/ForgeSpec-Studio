#![windows_subsystem = "windows"]

fn main() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("could not start the ForgeSpec Studio desktop workbench");
}
