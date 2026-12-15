use super::*;
use std::sync::atomic::{AtomicBool, Ordering};

pub static CANCELLED: AtomicBool = AtomicBool::new(false);

pub fn checkpoint() -> Result<()> {
    if CANCELLED.load(Ordering::Acquire) {
        bail!("TODO-TEXT:assets.cancelled")
    }
    Ok(())
}

#[cfg(windows)]
fn available(dir: &Path) -> Result<u64> {
    use std::os::windows::ffi::OsStrExt;
    use windows_sys::Win32::Storage::FileSystem::GetDiskFreeSpaceExW;
    let wide: Vec<_> = dir.as_os_str().encode_wide().chain(Some(0)).collect();
    let mut free = 0;
    if unsafe {
        GetDiskFreeSpaceExW(
            wide.as_ptr(),
            &mut free,
            std::ptr::null_mut(),
            std::ptr::null_mut(),
        )
    } == 0
    {
        return Err(io::Error::last_os_error().into());
    }
    Ok(free)
}

pub fn space(dir: &Path, bytes: u64) -> Result<()> {
    #[cfg(windows)]
    if available(dir)? < bytes {
        bail!("TODO-TEXT:assets.space")
    }
    let _ = (dir, bytes);
    Ok(())
}

pub fn reserve(bytes: u64) -> u64 {
    bytes.saturating_mul(33).div_ceil(10)
}

pub fn expanded(path: &Path) -> Result<u64> {
    let mut archive = zip::ZipArchive::new(File::open(path)?)?;
    let mut size = 0u64;
    for i in 0..archive.len() {
        size = size
            .checked_add(archive.by_index_raw(i)?.size())
            .context("ZIP size overflow")?;
    }
    Ok(size)
}

fn table(path: &Path) -> Result<()> {
    let ext = path
        .extension()
        .unwrap_or_default()
        .to_string_lossy()
        .to_ascii_lowercase();
    if !matches!(ext.as_str(), "csv" | "xlsx") {
        bail!("TODO-TEXT:data.type")
    }
    let mut file = File::open(path)?;
    let mut head = [0; 8];
    let n = file.read(&mut head)?;
    if n == 0 {
        bail!("TODO-TEXT:data.empty")
    }
    if ext == "csv" {
        use std::io::Seek;
        file.rewind()?;
        let mut buf = [0u8; 8192];
        loop {
            let n = file.read(&mut buf)?;
            if n == 0 {
                bail!("TODO-TEXT:data.empty")
            }
            if buf[..n]
                .strip_prefix(b"\xef\xbb\xbf")
                .unwrap_or(&buf[..n])
                .iter()
                .any(|c| !c.is_ascii_whitespace() && !b",;\"".contains(c))
            {
                return Ok(());
            }
        }
    }
    if head == [0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1] {
        bail!("TODO-TEXT:data.password")
    }
    let mut book = zip::ZipArchive::new(file).context("TODO-TEXT:data.invalid")?;
    for i in 0..book.len() {
        let entry = book.by_index_raw(i)?;
        if entry.encrypted() {
            bail!("TODO-TEXT:data.password")
        }
    }
    if book.by_name("xl/workbook.xml").is_err() {
        bail!("TODO-TEXT:data.invalid")
    }
    for i in 0..book.len() {
        if !book
            .by_index_raw(i)?
            .name()
            .starts_with("xl/worksheets/sheet")
        {
            continue;
        }
        let mut sheet = book.by_index(i)?;
        let mut buf = [0u8; 16384];
        let mut tail = String::new();
        loop {
            let n = sheet.read(&mut buf)?;
            if n == 0 {
                break;
            }
            tail.push_str(&String::from_utf8_lossy(&buf[..n]));
            if ["<v>", "<t>", "<t ", "<f>", ":v>", ":t>"]
                .iter()
                .any(|pat| tail.contains(pat))
            {
                return Ok(());
            }
            tail = tail
                .chars()
                .rev()
                .take(8)
                .collect::<Vec<_>>()
                .into_iter()
                .rev()
                .collect();
        }
    }
    bail!("TODO-TEXT:data.empty")
}

pub fn preflight(req: &Request) -> Result<Value> {
    for file in &req.paths {
        table(file)?
    }
    fs::create_dir_all(&req.path)?;
    let input = req.paths.iter().try_fold(0u64, |n, p| {
        fs::metadata(p).map(|m| n.saturating_add(m.len()))
    })?;
    space(&req.path, reserve(input).max(1))?;
    Ok(json!({"ok":true}))
}

pub fn batch(store: &Store, catalog: &Catalog, req: &Request) -> Result<Value> {
    let group: Vec<_> = catalog
        .assets
        .iter()
        .filter(|a| a.capability == "data-qa")
        .collect();
    if group.len() != 2 || group.iter().any(|a| store.variant(a).is_none()) {
        bail!("TODO-TEXT:assets.platform")
    }
    let mut matches = BTreeMap::new();
    for path in &req.paths {
        let bytes = fs::metadata(path)?.len();
        if !group
            .iter()
            .any(|a| store.variant(a).unwrap().1.bytes == bytes)
        {
            bail!("TODO-TEXT:assets.invalid")
        }
        let digest = copy_hashed(File::open(path)?, io::sink(), bytes)?;
        let asset = group
            .iter()
            .find(|a| {
                let s = store.variant(a).unwrap().1;
                s.bytes == bytes && s.sha256 == digest.sha256
            })
            .context("TODO-TEXT:assets.invalid")?;
        matches.insert(asset.id.as_str(), path);
    }
    let mut missing = Vec::new();
    for asset in group {
        let (platform, source) = store.variant(asset).unwrap();
        if store.installed(asset, platform, source).is_ok() {
            continue;
        }
        if let Some(path) = matches.get(asset.id.as_str()) {
            let import: Request =
                serde_json::from_value(json!({"root":req.root,"resources":req.resources,
                "operation":"import","id":asset.id,"path":path}))?;
            store.install(asset, &import)?;
        } else {
            missing.push(source.filename());
        }
    }
    Ok(json!({"missing":missing}))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_empty_password_and_legacy() -> Result<()> {
        let dir = tempfile::tempdir()?;
        for (name, data, reason) in [
            ("a.xls", b"x".as_slice(), "type"),
            ("a.csv", b"  \n", "empty"),
            ("a.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "password"),
        ] {
            let path = dir.path().join(name);
            fs::write(&path, data)?;
            assert!(table(&path).unwrap_err().to_string().ends_with(reason));
        }
        assert_eq!(reserve(101), 334);
        Ok(())
    }

    #[test]
    fn batch_matches_content_not_names_and_keeps_installed_assets() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let root = dir.path();
        let pair = [
            ("data-qa-engine", "two.zip", b"one".as_slice()),
            ("data-qa-bge-base-zh", "one.zip", b"two".as_slice()),
        ];
        let mut assets = vec![];
        let mut paths = vec![];
        for (id, name, content) in pair {
            let path = root.join(name);
            fs::write(&path, content)?;
            paths.push(path);
            let meta = copy_hashed(content, io::sink(), 3)?;
            assets.push(json!({"id":id,"capability":"data-qa","kind":"weights","names":[id,id],"version":"1",
                "variants":{"all":{"format":"file","bytes":meta.bytes,"sha256":meta.sha256,"paths":{"entry":id},
                "url":format!("https://github.com/example/test/releases/download/v1/{id}")}}}));
        }
        let store = Store {
            root,
            resources: root,
            platform: platform(),
        };
        let catalog: Catalog = serde_json::from_value(json!({"schema":1,"assets":assets}))?;
        let mut req: Request = serde_json::from_value(
            json!({"operation":"import-batch","root":root,"resources":root,"paths":[paths[1]]}),
        )?;
        assert_eq!(
            batch(&store, &catalog, &req)?["missing"],
            json!(["data-qa-engine"])
        );
        let wrong = root.join("wrong.zip");
        fs::write(&wrong, b"xxx")?;
        req.paths = vec![wrong];
        assert!(batch(&store, &catalog, &req).is_err());
        paths.reverse();
        req.paths = paths;
        assert_eq!(batch(&store, &catalog, &req)?["missing"], json!([]));
        Ok(())
    }
}
