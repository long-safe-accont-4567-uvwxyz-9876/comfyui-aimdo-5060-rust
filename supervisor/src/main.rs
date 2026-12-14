use std::env;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::thread::sleep;
use std::time::{Duration, Instant, SystemTime};

struct Config { heartbeat: PathBuf, manifest: PathBuf, max_restarts: u32, timeout: Duration, command: String, args: Vec<String> }
fn usage() -> ! { eprintln!("usage: supervisor --heartbeat PATH --manifest PATH --max-restarts N --heartbeat-timeout SEC -- COMMAND [ARGS]"); std::process::exit(2); }
fn parse() -> Config {
    let mut it = env::args().skip(1);
    let mut heartbeat = PathBuf::from("logs/heartbeat.json");
    let mut manifest = PathBuf::from("logs/supervisor-manifest.json");
    let mut max_restarts = 3u32; let mut timeout = 30u64; let mut command = None; let mut child_args = Vec::new();
    while let Some(a) = it.next() {
        if a == "--" { command = it.next(); child_args.extend(it); break; }
        match a.as_str() {
            "--heartbeat" => heartbeat = PathBuf::from(it.next().unwrap_or_else(|| usage())),
            "--manifest" => manifest = PathBuf::from(it.next().unwrap_or_else(|| usage())),
            "--max-restarts" => max_restarts = it.next().unwrap_or_else(|| usage()).parse().unwrap_or_else(|_| usage()),
            "--heartbeat-timeout" => timeout = it.next().unwrap_or_else(|| usage()).parse().unwrap_or_else(|_| usage()),
            _ => usage(),
        }
    }
    Config { heartbeat, manifest, max_restarts, timeout: Duration::from_secs(timeout), command: command.unwrap_or_else(|| usage()), args: child_args }
}
fn now() -> u64 { SystemTime::now().duration_since(SystemTime::UNIX_EPOCH).unwrap_or_default().as_secs() }
fn write_manifest(path: &Path, restarts: u32, state: &str, code: Option<i32>) {
    if let Some(p) = path.parent() { let _ = fs::create_dir_all(p); }
    let c = code.map(|v| v.to_string()).unwrap_or_else(|| "null".into());
    let text = format!("{{\"state\":\"{}\",\"restarts\":{},\"exit_code\":{},\"timestamp_unix\":{}}}\n", state, restarts, c, now());
    let tmp = path.with_extension("tmp"); if fs::write(&tmp, text).is_ok() { let _ = fs::rename(tmp, path); }
}
fn log(path: &Path, text: &str) { if let Some(p) = path.parent() { let _ = fs::create_dir_all(p); } if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(path) { let _ = writeln!(f, "{} {}", now(), text); } }
fn spawn(c: &Config) -> std::io::Result<Child> { Command::new(&c.command).args(&c.args).stdin(Stdio::inherit()).stdout(Stdio::inherit()).stderr(Stdio::inherit()).spawn() }
fn heartbeat_age(path: &Path) -> Option<Duration> { let m = fs::metadata(path).ok()?.modified().ok()?; Some(SystemTime::now().duration_since(m).unwrap_or_default()) }
fn terminate_tree(child: &mut Child) {
    // Child::kill is sufficient for a direct worker. On Windows, ComfyUI may
    // create Python descendants, so ask taskkill to terminate the whole tree.
    #[cfg(windows)]
    {
        let _ = Command::new("taskkill")
            .arg("/PID")
            .arg(child.id().to_string())
            .args(["/T", "/F"])
            .status();
    }
    let _ = child.kill();
    let _ = child.wait();
}
fn main() {
    let c = parse(); let log_path = c.manifest.with_file_name("supervisor.log"); let mut restarts = 0u32;
    loop {
        write_manifest(&c.manifest, restarts, "starting", None);
        let mut child = match spawn(&c) { Ok(v) => v, Err(e) => { log(&log_path, &format!("spawn failed: {}", e)); if restarts >= c.max_restarts { std::process::exit(1); } restarts += 1; sleep(Duration::from_millis(500)); continue; } };
        let started = Instant::now();
        loop { match child.try_wait() {
            Ok(Some(status)) => { let code = status.code(); log(&log_path, &format!("worker exited {:?}", code)); write_manifest(&c.manifest, restarts, "exited", code); if status.success() || restarts >= c.max_restarts { return; } restarts += 1; sleep(Duration::from_millis(500 * (restarts.min(8) as u64))); break; }
            Ok(None) => {
                if started.elapsed() > c.timeout
                    && heartbeat_age(&c.heartbeat).map(|x| x > c.timeout).unwrap_or(true)
                {
                    // A stale heartbeat means the CUDA worker may be blocked
                    // or its context may be poisoned. Do not keep waiting in
                    // the same process. Kill the tree, then restart it under
                    // the same bounded restart policy used for crashes.
                    write_manifest(&c.manifest, restarts, "stale_heartbeat", None);
                    log(&log_path, "stale heartbeat; terminating worker tree");
                    terminate_tree(&mut child);
                    if restarts >= c.max_restarts {
                        return;
                    }
                    restarts += 1;
                    sleep(Duration::from_millis(500 * (restarts.min(8) as u64)));
                    break;
                }
                sleep(Duration::from_millis(500));
            }
            Err(e) => { log(&log_path, &format!("wait failed: {}", e)); let _ = child.kill(); if restarts >= c.max_restarts { return; } restarts += 1; break; }
        }}
    }
}
