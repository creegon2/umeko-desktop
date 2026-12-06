use serde::{Deserialize, Serialize};
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    fs::File,
    io::{BufReader, Read},
    path::{Path, PathBuf},
    time::{Duration, Instant},
};
use sysinfo::{Pid, ProcessRefreshKind, ProcessesToUpdate, System};

use crate::{Input, unix_ms};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
enum Role {
    Umeko,
    Pi,
    GlobalAgent,
    CommandHost,
    TerminalHost,
    WidgetHost,
    ScheduledTaskHost,
    McpServer,
    BackgroundCommand,
    CommandProcess,
    OtherChildProcess,
}

#[derive(Debug, Default, Clone, Copy, Serialize, Deserialize)]
struct StatusCounts {
    running: u32,
    queued: u32,
    completed: u32,
    error: u32,
    stopped: u32,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
struct Session {
    session_id: Option<String>,
    session_kind: String,
    busy: bool,
    subagents_by_status: StatusCounts,
    subagents_loaded_by_status: Option<StatusCounts>,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct KnownProcess {
    pid: u32,
    role: Role,
    #[serde(default)]
    mcp_configs: Vec<PathBuf>,
    #[serde(flatten)]
    session: Option<Session>,
}

#[derive(Default, Serialize)]
#[serde(rename_all = "camelCase")]
struct InstanceCounts {
    pi_processes: u32,
    global_agents: u32,
    command_hosts: u32,
    terminal_hosts: u32,
    widget_hosts: u32,
    scheduled_task_hosts: u32,
    mcp_servers: u32,
    background_commands: u32,
    command_processes: u32,
    other_child_processes: u32,
}

impl InstanceCounts {
    fn add(&mut self, role: Role) {
        match role {
            Role::Umeko => {}
            Role::Pi => self.pi_processes += 1,
            Role::GlobalAgent => self.global_agents += 1,
            Role::CommandHost => self.command_hosts += 1,
            Role::TerminalHost => self.terminal_hosts += 1,
            Role::WidgetHost => self.widget_hosts += 1,
            Role::ScheduledTaskHost => self.scheduled_task_hosts += 1,
            Role::McpServer => self.mcp_servers += 1,
            Role::BackgroundCommand => self.background_commands += 1,
            Role::CommandProcess => self.command_processes += 1,
            Role::OtherChildProcess => self.other_child_processes += 1,
        }
    }
}

struct TreeProcess {
    parent: Option<u32>,
    executable_name: String,
    start_time: u64,
}

fn basename(value: &str) -> String {
    value
        .rsplit(['/', '\\'])
        .next()
        .unwrap_or_default()
        .to_owned()
}

fn command_key(value: &str, is_windows: bool) -> String {
    let name = basename(value);
    if is_windows {
        let name = name.to_ascii_lowercase();
        return name.strip_suffix(".exe").unwrap_or(&name).to_owned();
    }
    name
}

fn mcp_commands(path: &Path) -> Option<HashSet<String>> {
    let input = BufReader::new(File::open(path).ok()?).take(2 * 1024 * 1024);
    let config: serde_json::Value = serde_json::from_reader(input).ok()?;
    Some(
        config
            .get("mcpServers")?
            .as_object()?
            .values()
            .filter_map(|server| server.get("command")?.as_str())
            .map(|command| command_key(command, cfg!(windows)))
            .filter(|name| !name.is_empty())
            .collect(),
    )
}

fn classify(
    tree: &BTreeMap<u32, TreeProcess>,
    main: u32,
    collector: u32,
    known: &HashMap<u32, &KnownProcess>,
    mcp: &HashMap<u32, HashSet<String>>,
    is_windows: bool,
) -> BTreeMap<u32, Role> {
    if !tree.contains_key(&main) {
        return BTreeMap::new();
    }
    let mut children = HashMap::<u32, Vec<u32>>::new();
    for (&pid, process) in tree {
        if let Some(parent) = process.parent
            && tree
                .get(&parent)
                .is_some_and(|p| p.start_time > 0 && process.start_time >= p.start_time)
        {
            children.entry(parent).or_default().push(pid);
        }
    }
    let mut roles = BTreeMap::from([(main, Role::Umeko)]);
    let mut pending = vec![(main, None, false)];
    while let Some((parent, pi, in_command)) = pending.pop() {
        for &pid in children.get(&parent).into_iter().flatten() {
            if pid == collector || roles.contains_key(&pid) {
                continue;
            }
            let role = if in_command {
                Role::CommandProcess
            } else if roles[&parent] == Role::CommandHost {
                if is_windows && command_key(&tree[&pid].executable_name, is_windows) == "conhost" {
                    Role::OtherChildProcess
                } else {
                    Role::BackgroundCommand
                }
            } else if let Some(known) = known.get(&pid) {
                known.role
            } else if pi.and_then(|owner| mcp.get(&owner)).is_some_and(|names| {
                names.contains(&command_key(&tree[&pid].executable_name, is_windows))
            }) {
                Role::McpServer
            } else {
                Role::OtherChildProcess
            };
            roles.insert(pid, role);
            let pi = if matches!(role, Role::Pi | Role::GlobalAgent) {
                Some(pid)
            } else {
                pi
            };
            pending.push((
                pid,
                pi,
                matches!(role, Role::BackgroundCommand | Role::CommandProcess),
            ));
        }
    }
    roles
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct ProcessSample<'a> {
    pid: u32,
    executable_name: String,
    role: Role,
    #[serde(flatten, skip_serializing_if = "Option::is_none")]
    session: Option<&'a Session>,
    #[serde(flatten, skip_serializing_if = "Option::is_none")]
    loaded: Option<Loaded>,
    working_set_bytes: u64,
    private_bytes: Option<u64>,
    cpu_percent_of_machine: f32,
    cpu_time_ms: u64,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Loaded {
    subagents_loaded_in_memory: Option<u64>,
    subagents_memory_query_unavailable: bool,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Memory {
    sampled_at_unix_ms: u64,
    machine_total_bytes: u64,
    machine_available_bytes: u64,
    machine_used_percent: f64,
    umeko_working_set_bytes: u64,
    umeko_private_bytes: Option<u64>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct CpuWindow {
    window_start_unix_ms: u64,
    window_end_unix_ms: u64,
    logical_cores: usize,
}

impl CpuWindow {
    fn percent(&self, before: Option<(u64, u64)>, start_time: u64, cpu_time_ms: u64) -> f32 {
        let start_time_ms = start_time.saturating_mul(1000);
        let delta_ms = match before {
            Some((previous_start, previous_cpu))
                if start_time > 0 && previous_start == start_time =>
            {
                cpu_time_ms.saturating_sub(previous_cpu)
            }
            None if start_time > 0
                && (self.window_start_unix_ms..=self.window_end_unix_ms)
                    .contains(&start_time_ms) =>
            {
                cpu_time_ms
            }
            _ => 0,
        };
        let elapsed_ms = self.window_end_unix_ms - self.window_start_unix_ms;
        if elapsed_ms == 0 {
            return 0.0;
        }
        (delta_ms as f64 * 100.0 / (elapsed_ms as f64 * self.logical_cores as f64))
            .clamp(0.0, 100.0) as f32
    }
}

#[cfg(windows)]
fn windows_display_version() -> Option<String> {
    use std::{ffi::c_void, ptr};

    #[link(name = "advapi32")]
    unsafe extern "system" {
        fn RegGetValueW(
            key: *mut c_void,
            subkey: *const u16,
            value: *const u16,
            flags: u32,
            value_type: *mut u32,
            data: *mut c_void,
            size_bytes: *mut u32,
        ) -> i32;
    }

    const HKEY_LOCAL_MACHINE: isize = 0x8000_0002_u32 as i32 as isize;
    const RRF_RT_REG_SZ: u32 = 0x0000_0002;
    let subkey: Vec<_> = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
        .encode_utf16()
        .chain([0])
        .collect();
    let value: Vec<_> = "DisplayVersion".encode_utf16().chain([0]).collect();
    let mut data = [0u16; 128];
    let mut size = std::mem::size_of_val(&data) as u32;
    // The strings are NUL-terminated and size is the writable buffer capacity in bytes.
    let status = unsafe {
        RegGetValueW(
            HKEY_LOCAL_MACHINE as *mut c_void,
            subkey.as_ptr(),
            value.as_ptr(),
            RRF_RT_REG_SZ,
            ptr::null_mut(),
            data.as_mut_ptr().cast(),
            &mut size,
        )
    };
    if status != 0 {
        return None;
    }
    let length = data
        .iter()
        .position(|&unit| unit == 0)
        .unwrap_or(data.len());
    let display = String::from_utf16(&data[..length]).ok()?;
    let trimmed = display.trim();
    (!trimmed.is_empty()).then(|| trimmed.to_owned())
}

#[cfg(any(windows, test))]
fn format_windows_version(
    mut version: String,
    display: Option<&str>,
    build: Option<&str>,
) -> String {
    if let Some(display) = display {
        version.push(' ');
        version.push_str(display);
    }
    if let Some(build) = build {
        version.push_str(" (");
        version.push_str(build);
        version.push(')');
    }
    version
}

fn os_version() -> Option<String> {
    let version = System::long_os_version().ok()?;
    #[cfg(windows)]
    return Some(format_windows_version(
        version,
        windows_display_version().as_deref(),
        System::kernel_version().ok().as_deref(),
    ));
    #[cfg(not(windows))]
    Some(version)
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Snapshot<'a> {
    umeko_version: &'a str,
    pi_version: &'a str,
    umeko_uptime_ms: Option<u64>,
    os_uptime_ms: Option<u64>,
    os_version: Option<String>,
    instances: InstanceCounts,
    processes: Vec<ProcessSample<'a>>,
    memory: Memory,
    cpu: CpuWindow,
}

pub(crate) fn collect(
    input: &Input,
    sample_time: Duration,
) -> Result<Snapshot<'_>, sysinfo::Error> {
    let mut system = System::new()?;
    system.refresh_cpu_list(sysinfo::CpuRefreshKind::nothing());
    let logical_cores = system.cpus().len().max(1);
    let refresh = ProcessRefreshKind::nothing().with_cpu().with_memory();
    #[cfg(not(windows))]
    let refresh = refresh.with_exe(sysinfo::UpdateKind::OnlyIfNotSet);
    system.refresh_processes_specifics(ProcessesToUpdate::All, true, refresh);
    let clock = Instant::now();
    let window_start_unix_ms = unix_ms();
    let before: HashMap<_, _> = system
        .processes()
        .iter()
        .map(|(&pid, process)| (pid, (process.start_time(), process.accumulated_cpu_time())))
        .collect();
    std::thread::sleep(sample_time);
    system.refresh_processes_specifics(ProcessesToUpdate::All, true, refresh);
    let elapsed_ms = clock.elapsed().as_millis() as u64;
    let cpu = CpuWindow {
        window_start_unix_ms,
        window_end_unix_ms: window_start_unix_ms.saturating_add(elapsed_ms),
        logical_cores,
    };
    system.refresh_memory();
    let sampled_at = unix_ms();
    let tree = system
        .processes()
        .iter()
        .map(|(pid, process)| {
            (
                pid.as_u32(),
                TreeProcess {
                    parent: process.parent().map(Pid::as_u32),
                    executable_name: process
                        .exe()
                        .and_then(Path::file_name)
                        .map(|name| basename(&name.to_string_lossy()))
                        .unwrap_or_else(|| basename(&process.name().to_string_lossy())),
                    start_time: process.start_time(),
                },
            )
        })
        .collect();
    let known: HashMap<_, _> = input.processes.iter().map(|row| (row.pid, row)).collect();
    let mut commands_by_config = HashMap::new();
    let mcp = known
        .iter()
        .filter(|(_, row)| !row.mcp_configs.is_empty())
        .map(|(&pid, row)| {
            let commands = row
                .mcp_configs
                .iter()
                .flat_map(|path| {
                    commands_by_config
                        .entry(path)
                        .or_insert_with(|| mcp_commands(path).unwrap_or_default())
                        .clone()
                })
                .collect();
            (pid, commands)
        })
        .collect();
    let roles = classify(
        &tree,
        input.main_pid,
        std::process::id(),
        &known,
        &mcp,
        cfg!(windows),
    );
    let mut instances = InstanceCounts::default();
    let processes: Vec<_> = roles
        .into_iter()
        .map(|(pid, role)| {
            instances.add(role);
            let sys_pid = Pid::from_u32(pid);
            let process = &system.processes()[&sys_pid];
            let cpu_time_ms = process.accumulated_cpu_time();
            let session = known.get(&pid).and_then(|known| known.session.as_ref());
            let loaded = session.map(|session| Loaded {
                subagents_loaded_in_memory: session.subagents_loaded_by_status.map(|counts| {
                    u64::from(counts.completed)
                        + u64::from(counts.error)
                        + u64::from(counts.stopped)
                }),
                subagents_memory_query_unavailable: session.subagents_loaded_by_status.is_none(),
            });
            ProcessSample {
                pid,
                executable_name: tree[&pid].executable_name.clone(),
                role,
                session,
                loaded,
                working_set_bytes: process.memory(),
                private_bytes: cfg!(windows).then(|| process.virtual_memory()),
                cpu_percent_of_machine: cpu.percent(
                    before.get(&sys_pid).copied(),
                    process.start_time(),
                    cpu_time_ms,
                ),
                cpu_time_ms,
            }
        })
        .collect();
    let total = system.total_memory();
    let available = system.available_memory();
    let memory = Memory {
        sampled_at_unix_ms: sampled_at,
        machine_total_bytes: total,
        machine_available_bytes: available,
        machine_used_percent: total.saturating_sub(available) as f64 * 100.0 / total.max(1) as f64,
        umeko_working_set_bytes: processes.iter().map(|p| p.working_set_bytes).sum(),
        umeko_private_bytes: cfg!(windows)
            .then(|| processes.iter().filter_map(|p| p.private_bytes).sum()),
    };
    Ok(Snapshot {
        umeko_version: &input.umeko_version,
        pi_version: &input.pi_version,
        umeko_uptime_ms: system
            .process(Pid::from_u32(input.main_pid))
            .map(|p| sampled_at.saturating_sub(p.start_time() * 1000)),
        os_uptime_ms: System::uptime().ok().map(|seconds| seconds * 1000),
        os_version: os_version(),
        instances,
        processes,
        memory,
        cpu,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_tree(rows: &[(u32, Option<u32>, &str, u64)]) -> BTreeMap<u32, TreeProcess> {
        rows.iter()
            .map(|&(pid, parent, name, start_time)| {
                (
                    pid,
                    TreeProcess {
                        parent,
                        executable_name: name.into(),
                        start_time,
                    },
                )
            })
            .collect()
    }

    #[test]
    fn windows_console_host_does_not_start_a_command_tree() {
        let tree = test_tree(&[
            (1, None, "umeko.exe", 1),
            (2, Some(1), "umeko-command-host.exe", 2),
            (3, Some(2), "CONHOST.EXE", 3),
            (4, Some(2), "cmd.exe", 3),
            (5, Some(4), "conhost.exe", 4),
            (6, Some(3), "helper.exe", 4),
        ]);
        let host = KnownProcess {
            pid: 2,
            role: Role::CommandHost,
            mcp_configs: vec![],
            session: None,
        };
        let known = HashMap::from([(2, &host)]);
        for (is_windows, expected_count, console, helper) in [
            (false, 2, Role::BackgroundCommand, Role::CommandProcess),
            (true, 1, Role::OtherChildProcess, Role::OtherChildProcess),
        ] {
            let roles = classify(&tree, 1, 999, &known, &HashMap::new(), is_windows);
            let mut counts = InstanceCounts::default();
            for &role in roles.values() {
                counts.add(role);
            }
            assert_eq!(
                counts.background_commands, expected_count,
                "Windows: {is_windows}"
            );
            assert_eq!(roles[&3], console);
            assert_eq!(roles[&4], Role::BackgroundCommand);
            assert_eq!(roles[&5], Role::CommandProcess);
            assert_eq!(roles[&6], helper);
        }
    }

    #[test]
    fn excludes_children_of_a_reused_parent_pid() {
        let tree = test_tree(&[(1, None, "umeko", 20), (2, Some(1), "old", 10)]);
        let roles = classify(
            &tree,
            1,
            999,
            &HashMap::new(),
            &HashMap::new(),
            cfg!(windows),
        );
        assert_eq!(roles, BTreeMap::from([(1, Role::Umeko)]));
    }

    #[test]
    fn requires_both_creation_times_for_a_parent_link() {
        for (parent_time, child_time) in [(0, 10), (10, 0), (0, 0)] {
            let tree = test_tree(&[
                (1, None, "umeko", parent_time),
                (2, Some(1), "child", child_time),
            ]);
            let roles = classify(
                &tree,
                1,
                999,
                &HashMap::new(),
                &HashMap::new(),
                cfg!(windows),
            );
            assert_eq!(roles, BTreeMap::from([(1, Role::Umeko)]));
        }
    }

    fn input_for(pid: u32) -> Input {
        serde_json::from_value(serde_json::json!({
            "mainPid": pid, "dataDirectory": ".", "agentDirectory": ".",
            "umekoVersion": "0.0.0", "piVersion": "", "processes": [],
        }))
        .unwrap()
    }

    #[test]
    fn cpu_delta_requires_a_matching_baseline_or_a_new_process_inside_the_window() {
        let window = CpuWindow {
            window_start_unix_ms: 1_500,
            window_end_unix_ms: 2_500,
            logical_cores: 4,
        };
        assert_eq!(window.percent(Some((1, 220)), 1, 1_220), 25.0);
        assert_eq!(window.percent(None, 2, 500), 12.5);
        assert_eq!(window.percent(None, 1, 2_000), 0.0);
        assert_eq!(window.percent(None, 3, 500), 0.0);
        assert_eq!(window.percent(None, 0, 2_000), 0.0);
        assert_eq!(window.percent(Some((1, 220)), 2, 500), 0.0);
        assert_eq!(window.percent(Some((0, 220)), 0, 500), 0.0);
        assert_eq!(window.percent(Some((1, 220)), 1, 10), 0.0);
        assert_eq!(window.percent(Some((1, 220)), 1, 4_500), 100.0);
    }

    #[test]
    fn windows_version_formats_with_and_without_display_version() {
        let version = "Windows 11 Pro";
        assert_eq!(
            format_windows_version(version.into(), Some("25H2"), Some("26200")),
            "Windows 11 Pro 25H2 (26200)"
        );
        assert_eq!(
            format_windows_version(version.into(), None, Some("26200")),
            "Windows 11 Pro (26200)"
        );
    }

    #[cfg(windows)]
    #[test]
    fn windows_os_version_includes_the_running_build() {
        let input = input_for(std::process::id());
        let snapshot = collect(&input, Duration::from_millis(1)).unwrap();
        let build = System::kernel_version().unwrap();
        assert!(
            snapshot
                .os_version
                .unwrap()
                .ends_with(&format!(" ({build})"))
        );
    }

    #[test]
    fn cpu_busy_child() {
        if std::env::var_os("UMEKO_SNAPSHOT_TEST_BUSY_CHILD").is_none() {
            return;
        }
        let mut state = 0u64;
        loop {
            state = std::hint::black_box(state.wrapping_add(1));
            if state == 1 {
                use std::io::Write;
                println!("\nready");
                std::io::stdout().flush().unwrap();
            }
        }
    }

    #[test]
    fn reports_busy_thread_as_a_share_of_the_machine() {
        use std::{
            io::BufRead,
            process::{Child, Command, Stdio},
            sync::mpsc,
        };

        struct RunningChild(Child);
        impl Drop for RunningChild {
            fn drop(&mut self) {
                let _ = self.0.kill();
                let _ = self.0.wait();
            }
        }

        let mut child = RunningChild(
            Command::new(std::env::current_exe().unwrap())
                .args(["--exact", "processes::tests::cpu_busy_child", "--nocapture"])
                .env("UMEKO_SNAPSHOT_TEST_BUSY_CHILD", "1")
                .stdout(Stdio::piped())
                .spawn()
                .unwrap(),
        );
        let stdout = child.0.stdout.take().unwrap();
        let (ready_tx, ready_rx) = mpsc::channel();
        let reader = std::thread::spawn(move || {
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                if line == "ready" {
                    let _ = ready_tx.send(());
                    break;
                }
            }
        });
        ready_rx.recv_timeout(Duration::from_secs(10)).unwrap();
        reader.join().unwrap();

        let input = input_for(std::process::id());
        let snapshot = collect(&input, Duration::from_millis(450)).unwrap();
        let process = snapshot
            .processes
            .iter()
            .find(|row| row.pid == child.0.id())
            .expect("the sampler must include the busy child");
        let expected = 100.0 / snapshot.cpu.logical_cores as f32;
        let measured = process.cpu_percent_of_machine;
        assert!(
            (expected * 0.25..=expected * 1.8).contains(&measured),
            "busy PID {}: got {measured}%, expected about {expected}% ({} logical cores)",
            process.pid,
            snapshot.cpu.logical_cores,
        );
    }

    #[test]
    fn classifies_the_umeko_tree_and_counts_command_roots() {
        let tree = [
            (1, None, "umeko"),
            (2, Some(1), "node"),
            (3, Some(1), "node"),
            (4, Some(2), "mcp"),
            (5, Some(2), "git"),
            (6, Some(1), "host"),
            (7, Some(6), "shell"),
            (8, Some(7), "ping"),
            (9, Some(1), "collector"),
            (10, Some(9), "ignored"),
            (11, None, "unrelated"),
            (12, Some(2), "shell"),
            (13, Some(12), "ping"),
        ]
        .into_iter()
        .map(|(pid, parent, name)| {
            (
                pid,
                TreeProcess {
                    parent,
                    executable_name: name.into(),
                    start_time: 1,
                },
            )
        })
        .collect();
        let processes = [
            (2, Role::Pi),
            (3, Role::GlobalAgent),
            (6, Role::CommandHost),
            (12, Role::BackgroundCommand),
        ]
        .map(|(pid, role)| KnownProcess {
            pid,
            role,
            mcp_configs: vec![],
            session: None,
        });
        let known = processes.iter().map(|row| (row.pid, row)).collect();
        let roles = classify(
            &tree,
            1,
            9,
            &known,
            &HashMap::from([(2, HashSet::from(["mcp".into()]))]),
            cfg!(windows),
        );
        assert_eq!(
            roles,
            BTreeMap::from([
                (1, Role::Umeko),
                (2, Role::Pi),
                (3, Role::GlobalAgent),
                (4, Role::McpServer),
                (5, Role::OtherChildProcess),
                (6, Role::CommandHost),
                (7, Role::BackgroundCommand),
                (8, Role::CommandProcess),
                (12, Role::BackgroundCommand),
                (13, Role::CommandProcess),
            ])
        );
    }

    #[test]
    fn json_shape_only_exposes_snapshot_fields() {
        let pid = std::process::id();
        let input: Input = serde_json::from_value(serde_json::json!({
            "mainPid":pid,"dataDirectory":".","agentDirectory":".","umekoVersion":"0.0.0","piVersion":"1.0",
            "processes":[{"pid":pid,"role":"pi","sessionId":"sample","sessionKind":"chat","busy":true,
                "subagentsByStatus":{"running":1,"queued":0,"completed":3,"error":1,"stopped":0},
                "subagentsLoadedByStatus":{"running":1,"queued":0,"completed":1,"error":0,"stopped":0},
                "title":"private","commandLine":"private"}]
        })).unwrap();
        let snapshot =
            serde_json::to_value(collect(&input, Duration::from_millis(1)).unwrap()).unwrap();
        let keys = |value: &serde_json::Value| {
            value
                .as_object()
                .unwrap()
                .keys()
                .cloned()
                .collect::<Vec<_>>()
        };
        assert_eq!(
            keys(&snapshot),
            [
                "cpu",
                "instances",
                "memory",
                "osUptimeMs",
                "osVersion",
                "piVersion",
                "processes",
                "umekoUptimeMs",
                "umekoVersion"
            ]
        );
        let row = snapshot["processes"]
            .as_array()
            .unwrap()
            .iter()
            .find(|row| row["pid"].as_u64() == Some(u64::from(pid)))
            .expect("the snapshot must contain the test process");
        assert_eq!(
            keys(row),
            [
                "busy",
                "cpuPercentOfMachine",
                "cpuTimeMs",
                "executableName",
                "pid",
                "privateBytes",
                "role",
                "sessionId",
                "sessionKind",
                "subagentsByStatus",
                "subagentsLoadedByStatus",
                "subagentsLoadedInMemory",
                "subagentsMemoryQueryUnavailable",
                "workingSetBytes"
            ]
        );
        assert_eq!(row["subagentsLoadedInMemory"], 1);
        assert!(!snapshot.to_string().contains("\"private\""));
    }
}
