#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{
    fs,
    io::{self, Read, Write},
    net::{SocketAddr, TcpStream},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::{Arc, Mutex},
    thread,
    time::{Duration, Instant},
};
use tauri::{Manager, RunEvent};

const BACKEND_ADDRESS: &str = "127.0.0.1:8710";
const SEED_VERSION: &str = "0.1.0";

fn copy_dir_recursive(source: &Path, destination: &Path) -> io::Result<()> {
    fs::create_dir_all(destination)?;
    for entry in fs::read_dir(source)? {
        let entry = entry?;
        let source_path = entry.path();
        let destination_path = destination.join(entry.file_name());
        if entry.file_type()?.is_dir() {
            copy_dir_recursive(&source_path, &destination_path)?;
        } else {
            fs::copy(&source_path, &destination_path)?;
        }
    }
    Ok(())
}

fn backend_is_ready() -> bool {
    let address: SocketAddr = BACKEND_ADDRESS.parse().expect("valid backend address");
    let Ok(mut stream) = TcpStream::connect_timeout(&address, Duration::from_millis(350)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
    if stream.write_all(b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n").is_err() {
        return false;
    }
    let mut response = String::new();
    stream.read_to_string(&mut response).is_ok()
        && response.contains("200 OK")
        && response.contains("\"status\":\"ok\"")
        && response.contains("bank-flow-analysis")
}

fn set_splash_status(app: &tauri::AppHandle, status: &str, detail: &str) {
    if let Some(window) = app.get_webview_window("splash") {
        let script = format!("window.setStatus({status:?}, {detail:?})");
        let _ = window.eval(&script);
    }
}

fn prepare_seed_data(resource_dir: &Path, app_data_dir: &Path, app: &tauri::AppHandle) -> Result<(), String> {
    let data_dir = app_data_dir.join("data");
    let marker = app_data_dir.join(format!(".seed-installed-{SEED_VERSION}"));
    let sqlite_exists = data_dir.join("app.sqlite").is_file();
    let duckdb_exists = data_dir.join("analysis.duckdb").is_file();
    if sqlite_exists && duckdb_exists {
        return Ok(());
    }
    if sqlite_exists || duckdb_exists {
        return Err("本机数据目录不完整。为避免覆盖已有数据，程序已停止初始化；请先备份并恢复 app.sqlite 与 analysis.duckdb。".into());
    }

    let seed_data = resource_dir.join("seed_data").join("data");
    if !seed_data.join("app.sqlite").is_file() || !seed_data.join("analysis.duckdb").is_file() {
        return Err(format!("安装包缺少数据库初始化资源：{}", seed_data.display()));
    }
    set_splash_status(app, "正在初始化本地数据库", "首次启动会准备本地数据目录，请不要关闭程序。");
    fs::create_dir_all(app_data_dir).map_err(|error| error.to_string())?;
    copy_dir_recursive(&seed_data, &data_dir).map_err(|error| error.to_string())?;
    fs::write(marker, "Local database initialized\n").map_err(|error| error.to_string())?;
    Ok(())
}

fn find_backend_executable(resource_dir: &Path) -> Result<PathBuf, String> {
    let candidates = [
        resource_dir
            .join("backend")
            .join("bank-flow-backend")
            .join("bank-flow-backend.exe"),
        resource_dir.join("backend").join("bank-flow-backend.exe"),
    ];
    candidates
        .into_iter()
        .find(|candidate| candidate.is_file())
        .ok_or_else(|| {
            format!(
                "安装包缺少本地分析服务：{}",
                resource_dir.join("backend").display()
            )
        })
}

fn start_backend(resource_dir: &Path, app_data_dir: &Path) -> Result<Child, String> {
    let backend = find_backend_executable(resource_dir)?;
    let log_dir = app_data_dir.join("data").join("logs");
    fs::create_dir_all(&log_dir).map_err(|error| error.to_string())?;
    let stdout = fs::File::create(log_dir.join("desktop-backend.out.log")).map_err(|error| error.to_string())?;
    let stderr = fs::File::create(log_dir.join("desktop-backend.error.log")).map_err(|error| error.to_string())?;
    let mut command = Command::new(backend);
    let paddle_cache = resource_dir.join("backend").join("ocr-models");
    command
        .env("BANK_FLOW_ROOT_DIR", app_data_dir)
        .env("PADDLE_PDX_CACHE_HOME", &paddle_cache)
        .env("PADDLE_HOME", &paddle_cache)
        .env("PYTHONUTF8", "1")
        .env("PYTHONNOUSERSITE", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::from(stdout))
        .stderr(Stdio::from(stderr));
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    command.spawn().map_err(|error| error.to_string())
}

fn finish_startup(app: &tauri::AppHandle) {
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.show();
        let _ = main.set_focus();
    }
    if let Some(splash) = app.get_webview_window("splash") {
        let _ = splash.close();
    }
}

fn fail_startup(app: &tauri::AppHandle, app_data_dir: &Path, message: &str) {
    let log_dir = app_data_dir.join("data").join("logs");
    let _ = fs::create_dir_all(&log_dir);
    let _ = fs::write(log_dir.join("desktop-startup-error.log"), message);
    set_splash_status(app, "启动失败", &format!("{message}\n错误信息已写入本地日志。"));
    if let Some(splash) = app.get_webview_window("splash") {
        let _ = splash.set_decorations(true);
        let _ = splash.set_always_on_top(false);
    }
}

fn main() {
    let backend_process: Arc<Mutex<Option<Child>>> = Arc::new(Mutex::new(None));
    let process_for_setup = Arc::clone(&backend_process);

    let app = tauri::Builder::default()
        .setup(move |app| {
            let handle = app.handle().clone();
            let resource_dir = app.path().resource_dir().map_err(|error| error.to_string())?;
            let app_data_dir = app.path().app_local_data_dir().map_err(|error| error.to_string())?;
            let process_state = Arc::clone(&process_for_setup);
            thread::spawn(move || {
                if let Err(error) = prepare_seed_data(&resource_dir, &app_data_dir, &handle) {
                    fail_startup(&handle, &app_data_dir, &error);
                    return;
                }
                set_splash_status(&handle, "正在启动分析服务", "正在检查本地数据库和分析引擎。");
                if !backend_is_ready() {
                    match start_backend(&resource_dir, &app_data_dir) {
                        Ok(child) => *process_state.lock().expect("backend process lock") = Some(child),
                        Err(error) => {
                            fail_startup(&handle, &app_data_dir, &error);
                            return;
                        }
                    }
                }
                let started = Instant::now();
                while started.elapsed() < Duration::from_secs(90) {
                    if backend_is_ready() {
                        finish_startup(&handle);
                        return;
                    }
                    let backend_exited = process_state
                        .lock()
                        .expect("backend process lock")
                        .as_mut()
                        .and_then(|child| child.try_wait().ok().flatten());
                    if let Some(status) = backend_exited {
                        fail_startup(
                            &handle,
                            &app_data_dir,
                            &format!(
                                "本地分析服务启动后提前退出（{status}）。请查看 data/logs/desktop-backend.error.log"
                            ),
                        );
                        return;
                    }
                    thread::sleep(Duration::from_millis(400));
                }
                fail_startup(&handle, &app_data_dir, "本地分析服务在 90 秒内未能启动");
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to build desktop application");

    app.run(move |_app_handle, event| {
        if matches!(event, RunEvent::Exit | RunEvent::ExitRequested { .. }) {
            if let Some(mut child) = backend_process.lock().expect("backend process lock").take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    });
}
