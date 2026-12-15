//! One stdio connection owns one Windows job. The job handle is never inherited.
#[cfg(not(windows))]
fn main() {
    std::process::exit(1);
}

#[cfg(windows)]
fn main() -> anyhow::Result<()> {
    use std::{
        env,
        io::{self, BufRead, Write},
        os::windows::{
            ffi::OsStrExt,
            io::{AsRawHandle, FromRawHandle, OwnedHandle},
        },
        path::{Path, PathBuf},
        ptr::null,
    };
    use windows_sys::Win32::{
        Foundation::*,
        System::{JobObjects::*, Threading::*},
    };
    fn check(ok: i32) -> io::Result<()> {
        if ok == 0 {
            Err(io::Error::last_os_error())
        } else {
            Ok(())
        }
    }
    let exe = PathBuf::from(
        env::args_os()
            .nth(1)
            .ok_or_else(|| io::Error::from(io::ErrorKind::InvalidInput))?,
    );
    let home = PathBuf::from(env::var_os("RUBIK_HOME").unwrap());
    let exports = PathBuf::from(env::var_os("RUBIK_EXPORT_DIR").unwrap());
    anyhow::ensure!(exe.is_absolute() && home.is_absolute() && exports.is_absolute());
    std::fs::create_dir_all(&exports)?;
    std::fs::create_dir_all(&home)?;
    // Pi may start a replacement while the previous transport is retiring.
    // Serialize this one home, never unrelated conversations.
    let lease = std::fs::OpenOptions::new()
        .create(true)
        .truncate(false)
        .write(true)
        .open(home.join("launcher.lock"))?;
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(4);
    loop {
        match lease.try_lock() {
            Ok(()) => break,
            Err(std::fs::TryLockError::WouldBlock) if std::time::Instant::now() < deadline => {
                std::thread::sleep(std::time::Duration::from_millis(50))
            }
            Err(e) => return Err(e.into()),
        }
    }
    let wide = |s: &Path| {
        s.as_os_str()
            .encode_wide()
            .chain(Some(0))
            .collect::<Vec<_>>()
    };
    let mut cmd = wide(Path::new(&format!("\"{}\"", exe.display())));
    let (child_in, mut input) = io::pipe()?;
    let (output, child_out) = io::pipe()?;
    let stderr = io::stderr();
    let (job, process) = unsafe {
        let handle = CreateJobObjectW(null(), null());
        anyhow::ensure!(!handle.is_null(), "{}", io::Error::last_os_error());
        let job = OwnedHandle::from_raw_handle(handle);
        let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        check(SetInformationJobObject(
            handle,
            JobObjectExtendedLimitInformation,
            (&limits as *const JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast::<std::ffi::c_void>(),
            size_of_val(&limits) as u32,
        ))?;
        let si = STARTUPINFOW {
            cb: size_of::<STARTUPINFOW>() as u32,
            dwFlags: STARTF_USESTDHANDLES,
            hStdInput: child_in.as_raw_handle(),
            hStdOutput: child_out.as_raw_handle(),
            hStdError: stderr.as_raw_handle(),
            ..Default::default()
        };
        for h in [si.hStdInput, si.hStdOutput, si.hStdError] {
            check(SetHandleInformation(
                h,
                HANDLE_FLAG_INHERIT,
                HANDLE_FLAG_INHERIT,
            ))?;
        }
        let mut pi = PROCESS_INFORMATION::default();
        check(CreateProcessW(
            wide(&exe).as_ptr(),
            cmd.as_mut_ptr(),
            null(),
            null(),
            1,
            CREATE_SUSPENDED | CREATE_NO_WINDOW,
            null(),
            wide(exe.parent().unwrap()).as_ptr(),
            &si,
            &mut pi,
        ))?;
        let process = OwnedHandle::from_raw_handle(pi.hProcess);
        let _thread = OwnedHandle::from_raw_handle(pi.hThread);
        if let Err(err) = check(AssignProcessToJobObject(handle, pi.hProcess)) {
            TerminateProcess(pi.hProcess, 1);
            return Err(err.into());
        }
        anyhow::ensure!(ResumeThread(pi.hThread) != u32::MAX);
        (job, process)
    };
    drop((child_in, child_out));
    // No inherited writer keeps the engine alive after Pi closes its input.
    std::thread::spawn(move || {
        let mut stdin = io::stdin().lock();
        let mut line = Vec::new();
        while stdin.read_until(b'\n', &mut line).unwrap_or(0) > 0 {
            if input.write_all(&line).is_err() {
                break;
            }
            line.clear();
        }
        drop(input);
        drop(job);
    });
    let mut stdout = io::stdout().lock();
    for line in io::BufReader::new(output).lines() {
        let line = line?;
        if line.contains(".csv") {
            let mut msg: serde_json::Value = serde_json::from_str(&line)?;
            if let Some(result) = msg.get_mut("result") {
                // v0.0.2-pre returns a private path in both MCP representations.
                publish(result, &home, &exports)?;
            }
            writeln!(stdout, "{}", msg)?;
        } else {
            writeln!(stdout, "{}", line)?;
        }
        stdout.flush()?;
    }
    drop(process);
    Ok(())
}

#[cfg(any(windows, test))]
fn publish(
    value: &mut serde_json::Value,
    home: &std::path::Path,
    exports: &std::path::Path,
) -> anyhow::Result<()> {
    use serde_json::Value;
    match value {
        Value::Object(fields) => {
            if let Some(Value::String(path)) = fields.get_mut("csv") {
                let src = std::path::Path::new(path);
                if src.parent() == Some(home) && src.extension().is_some_and(|ext| ext == "csv") {
                    let src = src.canonicalize()?;
                    anyhow::ensure!(src.parent() == Some(home.canonicalize()?.as_path()));
                    let dest = exports.join(src.file_name().unwrap());
                    let mut tmp = tempfile::NamedTempFile::new_in(exports)?;
                    std::io::copy(&mut std::fs::File::open(src)?, &mut tmp)?;
                    tmp.persist(&dest)?;
                    *path = dest.to_string_lossy().into_owned();
                }
            }
            if let Some(Value::String(text)) = fields.get_mut("text")
                && let Ok(mut data) = serde_json::from_str::<Value>(text)
                && data.get("csv").is_some()
            {
                publish(&mut data, home, exports)?;
                *text = data.to_string();
            }
            for val in fields.values_mut() {
                publish(val, home, exports)?;
            }
        }
        Value::Array(items) => {
            for item in items {
                publish(item, home, exports)?;
            }
        }
        _ => {}
    }
    Ok(())
}

#[test]
fn publishes_complete_csv_without_exposing_the_home() -> anyhow::Result<()> {
    let dir = tempfile::tempdir()?;
    let exports = tempfile::tempdir()?;
    let file = dir.path().join("result.csv");
    let rows = "key,count\nA,14\nB,17\n";
    std::fs::write(&file, rows)?;
    let data = serde_json::json!({"csv":file});
    let mut result =
        serde_json::json!({"structuredContent":data,"content":[{"text":data.to_string()}]});
    publish(&mut result, dir.path(), exports.path())?;
    let path = exports.path().join("result.csv");
    assert_eq!(result["structuredContent"]["csv"], path.to_str().unwrap());
    assert_eq!(std::fs::read_to_string(path)?, rows);
    let text: serde_json::Value =
        serde_json::from_str(result["content"][0]["text"].as_str().unwrap())?;
    assert_eq!(text, result["structuredContent"]);
    Ok(())
}
