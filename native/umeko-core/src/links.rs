//! Fast, zero-GIL explicit web link & Markdown fenced-block scanner.
//!
//! Mirrors `app/conversation_links.py` without filesystem or network I/O.
//! Emits both Python Unicode scalar (`char_*`) and Qt UTF-16 (`utf16_*`) offsets.

use std::net::{Ipv4Addr, Ipv6Addr};
use std::str::FromStr;

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct FencedRange {
    pub char_start: u32,
    pub char_end: u32,
    pub utf16_start: u32,
    pub utf16_end: u32,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct LinkSpan {
    pub char_start: u32,
    pub char_end: u32,
    pub utf16_start: u32,
    pub utf16_end: u32,
    /// 1 if source starts with `www.` (needs `https://` prefix), 0 if explicit `http(s)://`.
    pub implicit_https: u8,
    /// 1 if host contains non-ASCII characters (caller validates with Python IDNA `web_url`).
    pub needs_idna: u8,
    pub _pad: [u8; 2],
}

#[inline]
fn has_link_prefix_candidate(bytes: &[u8]) -> bool {
    if bytes.len() < 4 {
        return false;
    }
    for w in bytes.windows(4) {
        if (w[0] | 0x20) == b'h'
            && (w[1] | 0x20) == b't'
            && (w[2] | 0x20) == b't'
            && (w[3] | 0x20) == b'p'
        {
            return true;
        }
        if (w[0] | 0x20) == b'w'
            && (w[1] | 0x20) == b'w'
            && (w[2] | 0x20) == b'w'
            && w[3] == b'.'
        {
            return true;
        }
    }
    false
}

fn fenced_byte_ranges(src: &str) -> Vec<(usize, usize)> {
    let bytes = src.as_bytes();
    let n = bytes.len();
    let mut ranges = Vec::new();
    let mut opening: Option<(usize, u8, usize)> = None;
    let mut i = 0;

    while i < n {
        let line_start = i;
        while i < n && bytes[i] != b'\n' && bytes[i] != b'\r' {
            i += 1;
        }
        let content_end = i;
        if i < n {
            if bytes[i] == b'\r' && i + 1 < n && bytes[i + 1] == b'\n' {
                i += 2;
            } else {
                i += 1;
            }
        }
        let line_end = i;

        // Match ^[ \t]{0,3}(`{3,}|~{3,})([^\r\n]*)
        let mut p = line_start;
        let mut indent = 0;
        while p < content_end && indent < 3 && (bytes[p] == b' ' || bytes[p] == b'\t') {
            p += 1;
            indent += 1;
        }
        if p < content_end && (bytes[p] == b'`' || bytes[p] == b'~') {
            let ch = bytes[p];
            let m_start = p;
            while p < content_end && bytes[p] == ch {
                p += 1;
            }
            let m_len = p - m_start;
            if m_len >= 3 {
                let rest = &src[p..content_end];
                match opening {
                    None => {
                        opening = Some((line_start, ch, m_len));
                    }
                    Some((open_start, open_ch, open_len)) => {
                        if ch == open_ch && m_len >= open_len && rest.trim().is_empty() {
                            ranges.push((open_start, line_end));
                            opening = None;
                        }
                    }
                }
            }
        }
    }
    if let Some((open_start, _, _)) = opening {
        ranges.push((open_start, n));
    }
    ranges
}

pub fn fenced_ranges(src: &str) -> Vec<FencedRange> {
    let raw = fenced_byte_ranges(src);
    if raw.is_empty() {
        return Vec::new();
    }
    let mut out = Vec::with_capacity(raw.len());
    let mut byte_pos = 0usize;
    let mut char_pos = 0u32;
    let mut utf16_pos = 0u32;

    let advance = |target: usize, byte_pos: &mut usize, char_pos: &mut u32, utf16_pos: &mut u32| {
        if target > *byte_pos {
            let seg = &src[*byte_pos..target];
            if seg.is_ascii() {
                let len = seg.len() as u32;
                *char_pos += len;
                *utf16_pos += len;
            } else {
                for ch in seg.chars() {
                    *char_pos += 1;
                    *utf16_pos += ch.len_utf16() as u32;
                }
            }
            *byte_pos = target;
        }
    };

    for (a, b) in raw {
        advance(a, &mut byte_pos, &mut char_pos, &mut utf16_pos);
        let cs = char_pos;
        let us = utf16_pos;
        advance(b, &mut byte_pos, &mut char_pos, &mut utf16_pos);
        out.push(FencedRange {
            char_start: cs,
            char_end: char_pos,
            utf16_start: us,
            utf16_end: utf16_pos,
        });
    }
    out
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum UrlVerdict {
    Invalid,
    Valid { implicit_https: bool, needs_idna: bool },
}

fn validate_url(text: &str) -> UrlVerdict {
    if text.is_empty() || text.trim().len() != text.len() {
        return UrlVerdict::Invalid;
    }
    for ch in text.chars() {
        if ch.is_whitespace() || matches!(ch, '<' | '>' | '\\') || (ch as u32) <= 0x1f {
            return UrlVerdict::Invalid;
        }
    }

    let bytes = text.as_bytes();
    let (explicit, after_scheme) = if bytes.len() >= 7 && bytes[..7].eq_ignore_ascii_case(b"http://") {
        (true, &text[7..])
    } else if bytes.len() >= 8 && bytes[..8].eq_ignore_ascii_case(b"https://") {
        (true, &text[8..])
    } else if bytes.len() >= 4 && bytes[..4].eq_ignore_ascii_case(b"www.") {
        (false, text)
    } else {
        return UrlVerdict::Invalid;
    };

    // Authority ends at first '/', '?', or '#'
    let auth_end = after_scheme
        .find(|c| matches!(c, '/' | '?' | '#'))
        .unwrap_or(after_scheme.len());
    let authority = &after_scheme[..auth_end];
    if authority.is_empty() || authority.contains('@') {
        return UrlVerdict::Invalid;
    }

    // Split host and optional :port
    let (host, port_str) = if let Some(rest) = authority.strip_prefix('[') {
        let Some(close) = rest.find(']') else {
            return UrlVerdict::Invalid;
        };
        let ipv6_str = &rest[..close];
        let after_bracket = &rest[close + 1..];
        let port = if after_bracket.is_empty() {
            None
        } else if let Some(p) = after_bracket.strip_prefix(':') {
            Some(p)
        } else {
            return UrlVerdict::Invalid;
        };
        if let Some(p) = port {
            if !valid_port(p) {
                return UrlVerdict::Invalid;
            }
        }
        return if explicit && Ipv6Addr::from_str(ipv6_str).is_ok() {
            UrlVerdict::Valid {
                implicit_https: false,
                needs_idna: false,
            }
        } else {
            UrlVerdict::Invalid
        };
    } else if let Some(colon) = authority.rfind(':') {
        (&authority[..colon], Some(&authority[colon + 1..]))
    } else {
        (authority, None)
    };

    if host.is_empty() {
        return UrlVerdict::Invalid;
    }
    if let Some(p) = port_str {
        if !valid_port(p) {
            return UrlVerdict::Invalid;
        }
    }

    // Non-ASCII internationalized hostname: let Python validate with stdlib IDNA.
    if !host.is_ascii() {
        return UrlVerdict::Valid {
            implicit_https: !explicit,
            needs_idna: true,
        };
    }

    if Ipv4Addr::from_str(host).is_ok() {
        return if explicit {
            UrlVerdict::Valid {
                implicit_https: false,
                needs_idna: false,
            }
        } else {
            UrlVerdict::Invalid
        };
    }

    if explicit && host.eq_ignore_ascii_case("localhost") {
        return UrlVerdict::Valid {
            implicit_https: false,
            needs_idna: false,
        };
    }

    if host.len() > 253 {
        return UrlVerdict::Invalid;
    }
    let mut label_count = 0usize;
    for label in host.split('.') {
        label_count += 1;
        if label.is_empty() || label.len() > 63 {
            return UrlVerdict::Invalid;
        }
        let lb = label.as_bytes();
        if !lb[0].is_ascii_alphanumeric() || !lb[lb.len() - 1].is_ascii_alphanumeric() {
            return UrlVerdict::Invalid;
        }
        if !lb.iter().all(|&b| b.is_ascii_alphanumeric() || b == b'-') {
            return UrlVerdict::Invalid;
        }
    }

    if !explicit && label_count < 3 {
        return UrlVerdict::Invalid;
    }

    UrlVerdict::Valid {
        implicit_https: !explicit,
        needs_idna: false,
    }
}

#[inline]
fn valid_port(p: &str) -> bool {
    if p.is_empty() {
        return true; // Python urlsplit allows empty port e.g. `http://example.com:` -> port is None
    }
    if !p.bytes().all(|b| b.is_ascii_digit()) {
        return false;
    }
    match p.parse::<u32>() {
        Ok(v) => (1..=65535).contains(&v),
        Err(_) => false,
    }
}

#[inline]
fn is_web_token_sep(ch: char) -> bool {
    ch.is_whitespace()
        || matches!(
            ch,
            '<' | '>' | '"' | '\'' | '`' | '，' | '。' | '；' | '！' | '？' | '、' | '：' | '【'
            | '】' | '《' | '》' | '（' | '）' | ',' | ';'
        )
}

fn trim_token(src: &str, mut start: usize, mut end: usize) -> (usize, usize) {
    while start < end {
        let ch = src[start..end].chars().next().unwrap();
        if ch.is_whitespace() || matches!(ch, '(' | '[' | '{' | '（') {
            start += ch.len_utf8();
        } else {
            break;
        }
    }
    while end > start {
        let ch = src[start..end].chars().next_back().unwrap();
        if ch.is_whitespace() || matches!(ch, '.' | ':' | '!' | '?' | '，' | '。' | '；' | '！' | '？' | '、' | '）') {
            end -= ch.len_utf8();
        } else if matches!(ch, ')' | ']' | '}') {
            let opening = match ch {
                ')' => '(',
                ']' => '[',
                _ => '{',
            };
            let slice = &src[start..end];
            let close_count = slice.bytes().filter(|&b| b == ch as u8).count();
            let open_count = slice.bytes().filter(|&b| b == opening as u8).count();
            if close_count > open_count {
                end -= 1;
            } else {
                break;
            }
        } else {
            break;
        }
    }
    (start, end)
}

#[inline]
fn overlaps(occupied: &[(usize, usize)], start: usize, end: usize) -> bool {
    occupied.iter().any(|&(l, r)| start < r && end > l)
}

pub fn scan_links(src: &str) -> Vec<LinkSpan> {
    if !has_link_prefix_candidate(src.as_bytes()) {
        return Vec::new();
    }

    let mut occupied = fenced_byte_ranges(src);
    let mut found: Vec<(usize, usize, bool, bool)> = Vec::new();
    let bytes = src.as_bytes();
    let n = bytes.len();

    // Pass 1: Markdown links `[[^\]\r\n]*](https?://[^\s<>]+|www\.[^\s<>]+)`
    // Track lines without a closing `]` so lines with many `[` stay strictly O(N).
    let mut i = 0;
    let mut no_close_until = 0usize;
    while i < n {
        if bytes[i] == b'[' && i >= no_close_until {
            let mut j = i + 1;
            while j < n && !matches!(bytes[j], b']' | b'\r' | b'\n') {
                j += 1;
            }
            if j >= n || bytes[j] != b']' {
                no_close_until = j;
            } else if j + 1 < n && bytes[j + 1] == b'(' {
                let url_start = j + 2;
                let rem_bytes = &bytes[url_start..];
                let starts_web = rem_bytes.len() >= 7 && rem_bytes[..7].eq_ignore_ascii_case(b"http://")
                    || rem_bytes.len() >= 8 && rem_bytes[..8].eq_ignore_ascii_case(b"https://")
                    || rem_bytes.len() >= 4 && rem_bytes[..4].eq_ignore_ascii_case(b"www.");
                if starts_web {
                    // Greedy scan of `[^\s<>]+` and find last `)` within it (matches regex behavior)
                    let mut last_close = None;
                    for (off, ch) in src[url_start..].char_indices() {
                        if ch.is_whitespace() || ch == '<' || ch == '>' {
                            break;
                        }
                        if ch == ')' {
                            last_close = Some(url_start + off);
                        }
                    }
                    if let Some(url_end) = last_close {
                        if url_end > url_start && !overlaps(&occupied, url_start, url_end) {
                            if let UrlVerdict::Valid { implicit_https, needs_idna } = validate_url(&src[url_start..url_end]) {
                                found.push((url_start, url_end, implicit_https, needs_idna));
                                occupied.push((i, url_end + 1));
                                i = url_end + 1;
                                continue;
                            }
                        }
                    }
                }
            }
        }
        i += 1;
    }

    // Pass 2: Bare explicit web tokens
    let mut tok_start: Option<usize> = None;
    for (idx, ch) in src.char_indices() {
        if is_web_token_sep(ch) {
            if let Some(st) = tok_start.take() {
                if has_link_prefix_candidate(&bytes[st..idx]) {
                    let (a, b) = trim_token(src, st, idx);
                    if a < b && !overlaps(&occupied, a, b) {
                        if let UrlVerdict::Valid { implicit_https, needs_idna } = validate_url(&src[a..b]) {
                            found.push((a, b, implicit_https, needs_idna));
                        }
                    }
                }
            }
        } else if tok_start.is_none() {
            tok_start = Some(idx);
        }
    }
    if let Some(st) = tok_start {
        if has_link_prefix_candidate(&bytes[st..n]) {
            let (a, b) = trim_token(src, st, n);
            if a < b && !overlaps(&occupied, a, b) {
                if let UrlVerdict::Valid { implicit_https, needs_idna } = validate_url(&src[a..b]) {
                    found.push((a, b, implicit_https, needs_idna));
                }
            }
        }
    }

    if found.is_empty() {
        return Vec::new();
    }
    found.sort_by_key(|item| item.0);

    // Single pass to compute exact Unicode scalar and Qt UTF-16 offsets
    let mut out = Vec::with_capacity(found.len());
    let mut byte_pos = 0usize;
    let mut char_pos = 0u32;
    let mut utf16_pos = 0u32;

    let advance = |target: usize, byte_pos: &mut usize, char_pos: &mut u32, utf16_pos: &mut u32| {
        if target > *byte_pos {
            let seg = &src[*byte_pos..target];
            if seg.is_ascii() {
                let len = seg.len() as u32;
                *char_pos += len;
                *utf16_pos += len;
            } else {
                for ch in seg.chars() {
                    *char_pos += 1;
                    *utf16_pos += ch.len_utf16() as u32;
                }
            }
            *byte_pos = target;
        }
    };

    for (a, b, implicit_https, needs_idna) in found {
        advance(a, &mut byte_pos, &mut char_pos, &mut utf16_pos);
        let cs = char_pos;
        let us = utf16_pos;
        advance(b, &mut byte_pos, &mut char_pos, &mut utf16_pos);
        out.push(LinkSpan {
            char_start: cs,
            char_end: char_pos,
            utf16_start: us,
            utf16_end: utf16_pos,
            implicit_https: u8::from(implicit_https),
            needs_idna: u8::from(needs_idna),
            _pad: [0; 2],
        });
    }
    out
}

// ---------------------------------------------------------------------------
// Local file paths in reply text.
//
// Pure string rules: no filesystem, network or registry access happens here,
// so scanning a long transcript never touches the disk or a remote share.
// Existence is checked only when the user clicks a link.
//
// Limits follow VS Code's terminal link detector (terminalLocalLinkDetector.ts):
// lines over 2000 characters are not scanned, a path over 1024 characters is
// ignored and at most 10 paths are linked per line.

/// Paths longer than this (Unicode scalars) are never linked.
pub const MAX_PATH_CHARS: usize = 1024;
/// Lines longer than this (Unicode scalars) are not scanned for bare paths.
pub const MAX_PATH_LINE_CHARS: usize = 2000;
/// At most this many bare paths are linked on one line.
pub const MAX_PATHS_PER_LINE: usize = 10;

/// Where a path candidate was written; each place has its own shape rules.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PathContext {
    /// Plain reply prose: needs a separator and a file extension, no spaces.
    Bare,
    /// The whole text of an inline code span.
    Code,
    /// The destination of a Markdown link (`[label](target)`).
    Href,
}

impl PathContext {
    pub fn from_u8(value: u8) -> Option<Self> {
        match value {
            0 => Some(Self::Bare),
            1 => Some(Self::Code),
            2 => Some(Self::Href),
            _ => None,
        }
    }
}

/// A local file named in reply text, with an optional 1-based line/column.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LocalTarget {
    pub path: String,
    pub line: u32,
    pub column: u32,
}

/// UNC (`\\host\share`, `//host/share`, mixed separators) and Win32/NT device
/// paths (`\\?\`, `\\.\`, `\??\`). Windows contacts the host (SMB/WebDAV, with
/// NTLM credentials) as soon as such a path reaches a filesystem call.
pub fn is_remote_or_device_path(raw: &str) -> bool {
    let b = raw.as_bytes();
    let sep = |c: u8| c == b'\\' || c == b'/';
    (b.len() >= 2 && sep(b[0]) && sep(b[1])) || (b.len() >= 4 && sep(b[0]) && b[1] == b'?' && b[2] == b'?' && sep(b[3]))
}

#[inline]
fn is_sep(ch: char) -> bool {
    ch == '/' || ch == '\\'
}

fn has_drive_prefix(b: &[u8]) -> bool {
    b.len() >= 3 && b[0].is_ascii_alphabetic() && b[1] == b':' && (b[2] == b'/' || b[2] == b'\\')
}

fn starts_with_ci(text: &str, prefix: &str) -> bool {
    text.len() >= prefix.len() && text.as_bytes()[..prefix.len()].eq_ignore_ascii_case(prefix.as_bytes())
}

fn percent_decode(text: &str) -> Option<String> {
    if !text.contains('%') {
        return Some(text.to_string());
    }
    let b = text.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'%' {
            let hex = |c: u8| (c as char).to_digit(16);
            let (Some(h), Some(l)) = (b.get(i + 1).copied().and_then(hex), b.get(i + 2).copied().and_then(hex)) else {
                return None;
            };
            out.push((h * 16 + l) as u8);
            i += 3;
        } else {
            out.push(b[i]);
            i += 1;
        }
    }
    String::from_utf8(out).ok()
}

/// Parse 1-9 ASCII digits; 0 becomes 1 (Codex `SourceLocation::single`).
fn parse_position(digits: &str) -> Option<u32> {
    if digits.is_empty() || digits.len() > 9 || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    Some(digits.parse::<u32>().ok()?.max(1))
}

/// Split `:line[:col][-end[:col]]` or `#Lline[Ccol][-L?end[Ccol]]` off the end.
fn split_location(raw: &str) -> (&str, u32, u32) {
    if let Some(pos) = raw.rfind("#L") {
        let suffix = &raw[pos + 2..];
        let (first, _range) = suffix.split_once('-').unwrap_or((suffix, ""));
        let range_ok = _range.is_empty() || {
            let r = _range.strip_prefix('L').unwrap_or(_range);
            let (l, c) = r.split_once('C').unwrap_or((r, ""));
            parse_position(l).is_some() && (c.is_empty() || parse_position(c).is_some())
        };
        let (l, c) = first.split_once('C').unwrap_or((first, ""));
        if range_ok {
            if let Some(line) = parse_position(l) {
                if c.is_empty() {
                    return (&raw[..pos], line, 0);
                }
                if let Some(col) = parse_position(c) {
                    return (&raw[..pos], line, col);
                }
            }
        }
    }
    // `path:line`, `path:line:col`, optionally followed by `-line[:col]`.
    let body = match raw.rfind('-') {
        Some(dash) if dash > 0 && {
            let r = &raw[dash + 1..];
            let (l, c) = r.split_once(':').unwrap_or((r, ""));
            parse_position(l).is_some() && (c.is_empty() || parse_position(c).is_some())
                && raw[..dash].rfind(':').is_some_and(|colon| parse_position(&raw[colon + 1..dash]).is_some())
        } => &raw[..dash],
        _ => raw,
    };
    let Some(last) = body.rfind(':') else {
        return (raw, 0, 0);
    };
    if last <= 1 {
        return (raw, 0, 0);
    }
    let Some(tail) = parse_position(&body[last + 1..]) else {
        return (raw, 0, 0);
    };
    if let Some(prev) = body[..last].rfind(':') {
        if prev > 1 {
            if let Some(line) = parse_position(&body[prev + 1..last]) {
                return (&raw[..prev], line, tail);
            }
        }
    }
    (&raw[..last], tail, 0)
}

fn is_reserved_device_name(segment: &str) -> bool {
    let stem = segment.split('.').next().unwrap_or("").trim_end_matches(' ');
    let upper = stem.to_ascii_uppercase();
    match upper.as_str() {
        "CON" | "PRN" | "AUX" | "NUL" | "CONIN$" | "CONOUT$" => true,
        _ => {
            let b = upper.as_bytes();
            b.len() == 4 && (upper.starts_with("COM") || upper.starts_with("LPT")) && b[3].is_ascii_digit()
        }
    }
}

const WEB_SUFFIXES: [&str; 7] = ["com", "org", "net", "cn", "edu", "gov", "io"];
const KNOWN_NAMES: [&str; 7] = ["makefile", "dockerfile", "cmakelists.txt", "readme", "license", ".gitignore", ".env"];

fn has_file_extension(segment: &str) -> bool {
    if KNOWN_NAMES.iter().any(|name| segment.eq_ignore_ascii_case(name)) {
        return true;
    }
    let Some(dot) = segment.rfind('.') else {
        return false;
    };
    let ext = &segment[dot + 1..];
    dot > 0
        && (1..=10).contains(&ext.len())
        && ext.bytes().all(|b| b.is_ascii_alphanumeric())
        && !ext.bytes().all(|b| b.is_ascii_digit())
}

/// Validate one candidate and return the file it names, or `None`.
pub fn local_target(raw: &str, context: PathContext) -> Option<LocalTarget> {
    let mut text = if context == PathContext::Code { raw.trim() } else { raw };
    if text.is_empty() || text.len() > MAX_PATH_CHARS * 4 + 64 || text.chars().count() > MAX_PATH_CHARS + 64 {
        return None;
    }
    if text.chars().any(|c| (c as u32) < 0x20 || c == '\u{7f}') {
        return None;
    }
    let mut decode = context == PathContext::Href;
    let mut uri_path = String::new();
    if starts_with_ci(text, "file:") {
        let rest = &text[5..];
        let local = if let Some(r) = rest.strip_prefix("///") {
            r
        } else if let Some(after) = rest.strip_prefix("//") {
            let end = after.find(['/', '\\']).unwrap_or(after.len());
            if !after[..end].eq_ignore_ascii_case("localhost") {
                return None; // file://host/... names a remote share.
            }
            after[end..].strip_prefix(['/', '\\'])?
        } else {
            rest.strip_prefix('/')?
        };
        if !has_drive_prefix(local.as_bytes()) {
            uri_path.push('/');
        }
        uri_path.push_str(local);
        text = &uri_path;
        decode = true;
    }
    let decoded;
    if context == PathContext::Href && text.contains('?') {
        return None;
    }
    let (located, line, column) = split_location(text);
    let mut path = located;
    if context == PathContext::Href && line == 0 {
        // `docs/guide.md#section` opens the document.
        if let Some(hash) = path.find('#') {
            path = &path[..hash];
        }
    }
    // Judge spaces as written: `file:///C:/a%20b/x.md` is one token in prose.
    let spaced = path.chars().any(char::is_whitespace);
    if decode {
        decoded = percent_decode(path)?;
        path = &decoded;
        if path.chars().any(|c| (c as u32) < 0x20 || c == '\u{7f}') {
            return None;
        }
    }
    if path.is_empty() || path.chars().count() > MAX_PATH_CHARS || is_remote_or_device_path(path) {
        return None;
    }
    let b = path.as_bytes();
    let drive = has_drive_prefix(b);
    if !drive && b.len() >= 2 && b[0].is_ascii_alphabetic() && b[1] == b':' {
        return None; // `C:foo` is relative to the drive's current directory.
    }
    let posix_root = b[0] == b'/';
    if b[0] == b'\\' || b[0] == b'~' {
        return None;
    }
    let absolute = drive || posix_root;
    let start = if drive { 3 } else if posix_root { 1 } else { 0 };
    let rest = &path[start..];
    if rest.contains(':') || rest.chars().any(|c| matches!(c, '<' | '>' | '"' | '|' | '?' | '*')) {
        return None;
    }
    if spaced && (context == PathContext::Bare || (context == PathContext::Code && !absolute)) {
        return None;
    }
    let mut segments = 0usize;
    let mut first = "";
    let mut last = "";
    for segment in rest.split(is_sep) {
        if segment.is_empty() {
            return None;
        }
        if segment != "." && segment != ".." {
            if segment.ends_with(' ') || segment.ends_with('.') || segment.starts_with(char::is_whitespace) {
                return None;
            }
            if is_reserved_device_name(segment) {
                return None;
            }
        }
        if segments == 0 {
            first = segment;
        }
        last = segment;
        segments += 1;
    }
    if !has_file_extension(last) {
        return None;
    }
    if !absolute && segments >= 2 && first.find('.').is_some_and(|dot| dot > 0) {
        // `example.com/a.html` is a web address without a scheme, not a file.
        return None;
    }
    if !absolute && segments == 1 && last.rsplit('.').next().is_some_and(|ext| {
        WEB_SUFFIXES.iter().any(|suffix| ext.eq_ignore_ascii_case(suffix))
    }) {
        // A bare `example.com` stays text, as plain domains do since #83.
        return None;
    }
    if context == PathContext::Bare && !absolute && segments < 2 && line == 0 {
        return None;
    }
    Some(LocalTarget { path: path.to_string(), line, column })
}

#[inline]
fn is_path_token_sep(ch: char) -> bool {
    ch.is_whitespace()
        || matches!(
            ch,
            '<' | '>' | '"' | '\'' | '`' | '|' | ',' | ';' | '，' | '。' | '；' | '！' | '？' | '、' | '：'
                | '【' | '】' | '《' | '》' | '（' | '）' | '「' | '」' | '『' | '』'
        )
}

fn trim_path_token(src: &str, mut start: usize, mut end: usize) -> (usize, usize) {
    while start < end {
        let ch = src[start..end].chars().next().unwrap();
        if matches!(ch, '(' | '[' | '{') {
            start += ch.len_utf8();
        } else {
            break;
        }
    }
    // Count brackets once so a run of closing brackets trims in linear time.
    let mut counts = [0usize; 6];
    for &b in &src.as_bytes()[start..end] {
        if let Some(slot) = b"()[]{}".iter().position(|&c| c == b) {
            counts[slot] += 1;
        }
    }
    while end > start {
        let ch = src[start..end].chars().next_back().unwrap();
        if matches!(ch, '.' | ':' | '!' | '?') {
            end -= ch.len_utf8();
        } else if let Some(slot) = b")]}".iter().position(|&c| c as char == ch) {
            let (open, close) = (counts[slot * 2], counts[slot * 2 + 1]);
            if close > open {
                counts[slot * 2 + 1] -= 1;
                end -= 1;
            } else {
                break;
            }
        } else {
            break;
        }
    }
    (start, end)
}

/// A local path found in plain reply text, with Python and Qt offsets.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PathSpan {
    pub char_start: u32,
    pub char_end: u32,
    pub utf16_start: u32,
    pub utf16_end: u32,
    pub target: LocalTarget,
}

fn bare_path_candidate(token: &str) -> bool {
    !(starts_with_ci(token, "http://") || starts_with_ci(token, "https://") || starts_with_ci(token, "www."))
        && (token.contains('/') || token.contains('\\') || starts_with_ci(token, "file:") || split_location(token).1 > 0)
}

#[inline]
fn may_hold_path(text: &str) -> bool {
    text.bytes().any(|b| matches!(b, b'/' | b'\\' | b':' | b'#'))
}

/// `C:\示例 项目\说明.md` written in prose: spaces may sit in folder names, so a
/// drive path that is not a file on its own continues across single spaces up to a
/// word that holds another separator of the same kind. A name that already looks like
/// a file, a word that starts like a new path, or more than two words without a
/// separator ends it. Returns the longest such path.
fn spaced_drive_path(
    src: &str,
    tokens: &[(usize, usize, bool)],
    first: usize,
    fences: &[(usize, usize)],
) -> Option<(usize, usize, usize, LocalTarget)> {
    let (a, b, _) = tokens[first];
    let (s, e) = trim_path_token(src, a, b);
    if s >= e || !has_drive_prefix(&src.as_bytes()[s..e]) || local_target(&src[s..e], PathContext::Bare).is_some() {
        return None;
    }
    // The folder separators the path already uses; a word with the other kind, or
    // one that starts like a new path, is the next path in the sentence.
    let backslash = src[s..e].as_bytes()[2] == b'\\';
    let mut best = None;
    let mut words = 0usize;
    for k in first + 1..tokens.len().min(first + 9) {
        let gap = tokens[k - 1].1;
        let (ks, ke, _) = tokens[k];
        if ks != gap + 1 || src.as_bytes()[gap] != b' ' || ke - s > MAX_PATH_CHARS * 4 + 64 {
            break;
        }
        let segment = src[s..gap].rfind(['/', '\\']).map_or(s, |p| s + p + 1);
        if has_file_extension(&src[segment..gap]) {
            break;
        }
        let word = &src[ks..ke];
        if word.starts_with(['/', '\\', '.', '~']) || has_drive_prefix(word.as_bytes()) || starts_with_ci(word, "file:") {
            break;
        }
        if word.contains(['/', '\\']) {
            if word.contains(if backslash { '/' } else { '\\' }) {
                break;
            }
            words = 0;
            let (_, te) = trim_path_token(src, s, ke);
            if overlaps(fences, s, te) {
                break;
            }
            if let Some(target) = local_target(&src[s..te], PathContext::Code).filter(|t| has_drive_prefix(t.path.as_bytes())) {
                best = Some((s, te, k, target));
            }
        } else {
            words += 1;
            if words > 2 {
                break;
            }
        }
    }
    best
}

/// Find local file paths written as plain text (outside fenced code).
pub fn scan_paths(src: &str) -> Vec<PathSpan> {
    if !may_hold_path(src) {
        return Vec::new();
    }
    let fences = fenced_byte_ranges(src);
    let mut found: Vec<(usize, usize, LocalTarget)> = Vec::new();
    let mut tokens: Vec<(usize, usize, bool)> = Vec::new();
    let mut line_start = 0usize;
    while line_start <= src.len() {
        let line_end = src[line_start..].find('\n').map_or(src.len(), |p| line_start + p);
        let line = &src[line_start..line_end];
        let scan = may_hold_path(line) && (line.len() <= MAX_PATH_LINE_CHARS || line.chars().count() <= MAX_PATH_LINE_CHARS);
        if scan {
            // (start, end, punctuation since the previous token)
            tokens.clear();
            let mut token: Option<usize> = None;
            let mut punct = false;
            for (off, ch) in line.char_indices() {
                let idx = line_start + off;
                if is_path_token_sep(ch) {
                    if let Some(st) = token.take() {
                        tokens.push((st, idx, punct));
                        punct = false;
                    }
                    if !ch.is_whitespace() {
                        punct = true;
                    }
                } else if token.is_none() {
                    token = Some(idx);
                }
            }
            if let Some(st) = token {
                tokens.push((st, line_end, punct));
            }
            let mut on_line = 0usize;
            // After `C:\示例` that is not a path even across spaces, `项目\报告.pdf` is
            // the rest of that path, not a workspace file: skip relative candidates
            // until punctuation, the line end, or another accepted path.
            let mut after_cut_drive = false;
            let mut i = 0usize;
            while i < tokens.len() && on_line < MAX_PATHS_PER_LINE {
                let (a, b, punct_before) = tokens[i];
                if punct_before {
                    after_cut_drive = false;
                }
                if b - a > MAX_PATH_CHARS * 4 + 64 {
                    i += 1;
                    continue;
                }
                if let Some((s, e, last, target)) = spaced_drive_path(src, &tokens, i, &fences) {
                    found.push((s, e, target));
                    on_line += 1;
                    after_cut_drive = false;
                    i = last + 1;
                    continue;
                }
                i += 1;
                let (s, e) = trim_path_token(src, a, b);
                if s >= e || !bare_path_candidate(&src[s..e]) || overlaps(&fences, s, e) {
                    continue;
                }
                match local_target(&src[s..e], PathContext::Bare) {
                    Some(target) => {
                        let relative = !has_drive_prefix(target.path.as_bytes()) && !target.path.starts_with('/');
                        if relative && after_cut_drive {
                            continue;
                        }
                        found.push((s, e, target));
                        on_line += 1;
                        after_cut_drive = false;
                    }
                    None => {
                        if has_drive_prefix(&src.as_bytes()[s..e]) {
                            after_cut_drive = true;
                        }
                    }
                }
            }
        }
        line_start = line_end + 1;
    }
    if found.is_empty() {
        return Vec::new();
    }
    let mut out = Vec::with_capacity(found.len());
    let mut byte_pos = 0usize;
    let mut char_pos = 0u32;
    let mut utf16_pos = 0u32;
    let advance = |target: usize, byte_pos: &mut usize, char_pos: &mut u32, utf16_pos: &mut u32| {
        if target > *byte_pos {
            for ch in src[*byte_pos..target].chars() {
                *char_pos += 1;
                *utf16_pos += ch.len_utf16() as u32;
            }
            *byte_pos = target;
        }
    };
    for (a, b, target) in found {
        advance(a, &mut byte_pos, &mut char_pos, &mut utf16_pos);
        let (cs, us) = (char_pos, utf16_pos);
        advance(b, &mut byte_pos, &mut char_pos, &mut utf16_pos);
        out.push(PathSpan { char_start: cs, char_end: char_pos, utf16_start: us, utf16_end: utf16_pos, target });
    }
    out
}

fn push_target_json(out: &mut String, target: &LocalTarget) {
    out.push('[');
    crate::markdown::push_json_str(out, &target.path);
    out.push(',');
    out.push_str(&target.line.to_string());
    out.push(',');
    out.push_str(&target.column.to_string());
    out.push(']');
}

/// `[[char_start, char_end, utf16_start, utf16_end, [path, line, column]], ...]`
pub fn scan_paths_json(src: &str) -> String {
    let spans = scan_paths(src);
    let mut out = String::with_capacity(2 + spans.len() * 64);
    out.push('[');
    for (idx, span) in spans.iter().enumerate() {
        if idx > 0 {
            out.push(',');
        }
        out.push('[');
        for value in [span.char_start, span.char_end, span.utf16_start, span.utf16_end] {
            out.push_str(&value.to_string());
            out.push(',');
        }
        push_target_json(&mut out, &span.target);
        out.push(']');
    }
    out.push(']');
    out
}

/// `[path, line, column]` or `null`.
pub fn local_target_json(raw: &str, context: PathContext) -> String {
    match local_target(raw, context) {
        Some(target) => {
            let mut out = String::new();
            push_target_json(&mut out, &target);
            out
        }
        None => "null".to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn path_texts(text: &str) -> Vec<(String, String, u32, u32)> {
        scan_paths(text)
            .iter()
            .map(|s| {
                let matched: String = text.chars().skip(s.char_start as usize).take((s.char_end - s.char_start) as usize).collect();
                (matched, s.target.path.clone(), s.target.line, s.target.column)
            })
            .collect()
    }

    #[test]
    fn bare_paths_need_a_separator_and_an_extension() {
        let text = "已修改 src/app.py:12 和 C:\\工作\\报告.md:3:7，另见 ./docs/说明.txt。\n\
                    a/b、1/2、and/or、TCP/IP、C:\\x\\y、example.com/a.html、v1.2/notes.md 都是普通文字。";
        assert_eq!(
            path_texts(text),
            vec![
                ("src/app.py:12".into(), "src/app.py".into(), 12, 0),
                ("C:\\工作\\报告.md:3:7".into(), "C:\\工作\\报告.md".into(), 3, 7),
                ("./docs/说明.txt".into(), "./docs/说明.txt".into(), 0, 0),
            ]
        );
    }

    #[test]
    fn drive_paths_continue_across_spaces_in_folder_names() {
        let text = "1. 说明文档：C:\\示例 项目\\说明.md\n\
                    2. 程序：C:\\Program Files (x86)\\Umeko\\umeko.exe 已安装\n\
                    3. C:\\a\\b.md 和 src\\c.py\n\
                    4. C:\\x\\会议 纪要.md\n\
                    5. C:\\x\\docs 一 二 三 src\\c.py";
        assert_eq!(
            path_texts(text),
            vec![
                ("C:\\示例 项目\\说明.md".into(), "C:\\示例 项目\\说明.md".into(), 0, 0),
                ("C:\\Program Files (x86)\\Umeko\\umeko.exe".into(), "C:\\Program Files (x86)\\Umeko\\umeko.exe".into(), 0, 0),
                ("C:\\a\\b.md".into(), "C:\\a\\b.md".into(), 0, 0),
                ("src\\c.py".into(), "src\\c.py".into(), 0, 0),
            ]
        );
    }

    #[test]
    fn a_file_name_with_a_line_number_and_an_encoded_file_uri_are_linked() {
        let text = "见 main.py:12 和 main.py:12:5，file:///C:/a/%E7%A4%BA%E4%BE%8B%20b/x.md。\n\
                    10:30、1.2:3、example.com:443、main.py 都是普通文字。";
        assert_eq!(
            path_texts(text),
            vec![
                ("main.py:12".into(), "main.py".into(), 12, 0),
                ("main.py:12:5".into(), "main.py".into(), 12, 5),
                ("file:///C:/a/%E7%A4%BA%E4%BE%8B%20b/x.md".into(), "C:/a/示例 b/x.md".into(), 0, 0),
            ]
        );
    }

    #[test]
    fn path_offsets_count_python_scalars_and_qt_utf16_units() {
        let text = "😀 见 C:/repo/main.rs:42";
        let spans = scan_paths(text);
        assert_eq!(spans.len(), 1);
        assert_eq!((spans[0].char_start, spans[0].utf16_start), (4, 5));
        assert_eq!((spans[0].char_end, spans[0].utf16_end), (22, 23));
    }

    #[test]
    fn remote_and_device_paths_are_never_linked() {
        for bad in [
            "\\\\host\\share\\a.pdf",
            "//host/share/a.pdf",
            "\\/host/share/a.pdf",
            "/\\host\\share\\a.pdf",
            "\\\\?\\C:\\x\\a.pdf",
            "\\\\.\\C:\\x\\a.pdf",
            "\\\\?\\UNC\\host\\share\\a.pdf",
            "\\??\\C:\\x\\a.pdf",
            "file://host/share/a.pdf",
            "file:////host/share/a.pdf",
            "file://localhost//host/share/a.pdf",
        ] {
            assert!(scan_paths(bad).is_empty(), "plain text must not link {bad}");
            for context in [PathContext::Bare, PathContext::Code, PathContext::Href] {
                assert_eq!(local_target(bad, context), None, "{context:?} must reject {bad}");
            }
        }
        assert!(is_remote_or_device_path("\\\\host\\share"));
        assert!(is_remote_or_device_path("//host"));
        assert!(!is_remote_or_device_path("C:\\x"));
    }

    #[test]
    fn rejects_drive_relative_streams_devices_and_odd_names() {
        for bad in [
            "C:foo\\a.py", "C:\\x\\a.py:stream", "C:\\x\\CON.txt", "src/nul.py", "src/lpt1.md", "\\x\\a.py",
            "~/a.py", "src/a?.py", "src/a*.py", "src/a .py", "src/a./b.py", "src//a.py", "src/", "mailto:a/b.py",
            "javascript:a/b.js", "C:\\x\\0.9.0", "src/archive.123",
        ] {
            assert_eq!(local_target(bad, PathContext::Bare), None, "{bad}");
        }
    }

    #[test]
    fn inline_code_allows_bare_names_and_spaced_absolute_paths() {
        let target = |raw| local_target(raw, PathContext::Code).map(|t| (t.path, t.line, t.column));
        assert_eq!(target("README.md"), Some(("README.md".into(), 0, 0)));
        assert_eq!(target(" app/qml/Main.qml#L946 "), Some(("app/qml/Main.qml".into(), 946, 0)));
        assert_eq!(target("C:\\示例 项目\\数据 表.xlsx"), Some(("C:\\示例 项目\\数据 表.xlsx".into(), 0, 0)));
        assert_eq!(target("tests/test_x.py#L10C3-L20"), Some(("tests/test_x.py".into(), 10, 3)));
        assert_eq!(target("src/a.rs:5-9"), Some(("src/a.rs".into(), 5, 0)));
        assert_eq!(target("python scripts/build.py"), None);
        assert_eq!(target("0.9.0"), None);
        assert_eq!(target("deepseek-v4-flash"), None);
    }

    #[test]
    fn markdown_destinations_decode_file_uris_and_drop_fragments() {
        let target = |raw| local_target(raw, PathContext::Href).map(|t| (t.path, t.line, t.column));
        assert_eq!(target("file:///C:/%E7%A4%BA%E4%BE%8B%20%E9%A1%B9%E7%9B%AE/a.pdf"), Some(("C:/示例 项目/a.pdf".into(), 0, 0)));
        assert_eq!(target("file://localhost/C:/x/a.pdf"), Some(("C:/x/a.pdf".into(), 0, 0)));
        assert_eq!(target("file:///home/u/a.md"), Some(("/home/u/a.md".into(), 0, 0)));
        assert_eq!(target("docs/guide.md#install"), Some(("docs/guide.md".into(), 0, 0)));
        assert_eq!(target("docs/guide.md#L7"), Some(("docs/guide.md".into(), 7, 0)));
        assert_eq!(target("README.md?x=1"), None);
        assert_eq!(target("file:///C:/x/a%00.pdf"), None);
        assert_eq!(target("file:///C:/x/a%zz.pdf"), None);
    }

    #[test]
    fn a_drive_path_cut_at_a_space_links_no_fragment() {
        let text = "见 C:\\甲 乙 丙 丁 戊\\己.pdf 以外的 C:\\work\\report.pdf:3，以及 src/a.py";
        let paths: Vec<String> = path_texts(text).into_iter().map(|t| t.0).collect();
        assert_eq!(paths, vec!["C:\\work\\report.pdf:3".to_string(), "src/a.py".to_string()]);
    }

    #[test]
    fn bare_file_uri_and_fenced_code() {
        let text = "见 file:///C:/x/a.pdf\n```\nsrc/in_fence.py\n```\nsrc/after.py";
        let paths: Vec<String> = path_texts(text).into_iter().map(|t| t.1).collect();
        assert_eq!(paths, vec!["C:/x/a.pdf".to_string(), "src/after.py".to_string()]);
    }

    #[test]
    fn long_lines_and_dense_lines_stay_bounded() {
        let long = format!("{} src/a.py", "x".repeat(MAX_PATH_LINE_CHARS));
        assert!(scan_paths(&long).is_empty());
        let dense = (0..20).map(|i| format!("src/f{i}.py")).collect::<Vec<_>>().join(" ");
        assert_eq!(scan_paths(&dense).len(), MAX_PATHS_PER_LINE);
        let deep = format!("src/{}a.py", "d/".repeat(600));
        assert!(scan_paths(&deep).is_empty());
        let slashes = "/".repeat(200_000);
        assert!(scan_paths(&slashes).is_empty());
        let parens = format!("src/a.py{}", ")".repeat(1500));
        assert_eq!(scan_paths(&parens).len(), 1);
    }

    #[test]
    fn web_links_are_left_to_the_web_scanner() {
        assert!(scan_paths("https://example.com/a.py www.example.com/x/b.md").is_empty());
    }

    #[test]
    fn recognizes_explicit_urls_with_emoji_utf16_offsets() {
        let text = "😀 https://example.com/a?q=1#part http://localhost:8123 www.example.org";
        let spans = scan_links(text);
        assert_eq!(spans.len(), 3);
        // "😀 " is 2 Unicode scalars, 3 UTF-16 code units
        assert_eq!(spans[0].char_start, 2);
        assert_eq!(spans[0].utf16_start, 3);
        assert_eq!(spans[0].implicit_https, 0);
        assert_eq!(spans[2].implicit_https, 1);
    }

    #[test]
    fn skips_fenced_code_and_unclosed_fences() {
        let text = "https://example.com\n```python\nhttps://example.org\n```\nwww.example.net\n~~~\nhttp://example.edu";
        let spans = scan_links(text);
        assert_eq!(spans.len(), 2);
        let s0: String = text.chars().skip(spans[0].char_start as usize).take((spans[0].char_end - spans[0].char_start) as usize).collect();
        let s1: String = text.chars().skip(spans[1].char_start as usize).take((spans[1].char_end - spans[1].char_start) as usize).collect();
        assert_eq!(s0, "https://example.com");
        assert_eq!(s1, "www.example.net");
    }

    #[test]
    fn trims_cjk_punctuation_and_preserves_balanced_parens() {
        let text = "结果：example.com，网址（www.example.org）。另见 https://example.com/a_(b).";
        let spans = scan_links(text);
        let matched: Vec<String> = spans.iter().map(|s| {
            text.chars().skip(s.char_start as usize).take((s.char_end - s.char_start) as usize).collect()
        }).collect();
        assert_eq!(matched, vec!["www.example.org", "https://example.com/a_(b)"]);
    }

    #[test]
    fn rejects_unsafe_and_malformed_urls() {
        for bad in [
            "file:///tmp/readme", "javascript:alert(1)", "ftp://example.com",
            "https://example.com:99999", "https://user:password@example.com",
            "https://bad_host.com", "https://-bad.com", "https://", "www.",
            "name@example.com", "not_example.com", "/missing/example.com",
        ] {
            assert!(scan_links(bad).is_empty(), "should reject {bad}");
        }
    }

    #[test]
    fn accepts_ipv6_ipv4_and_marks_idna() {
        let text = "http://127.0.0.1:3000/x https://[::1]:3000 https://例子.中国";
        let spans = scan_links(text);
        assert_eq!(spans.len(), 3);
        assert_eq!(spans[0].needs_idna, 0);
        assert_eq!(spans[1].needs_idna, 0);
        assert_eq!(spans[2].needs_idna, 1);
    }

    #[test]
    fn multibyte_prefix_tokens_never_panic_on_char_boundaries() {
        for sample in [
            "HTTP:不通",
            "HTTPS:不通",
            "http:a不通",
            "www不通",
            "WWW中文",
            "中文http://example.com",
            "访问https://example.com",
            "网址www.example.com",
            "HTTP:😀",
            "www😀",
        ] {
            let _ = scan_links(sample);
        }
        let mixed = "HTTP:不通 随后访问 https://example.com/ok";
        let spans = scan_links(mixed);
        assert_eq!(spans.len(), 1);
        let matched: String = mixed
            .chars()
            .skip(spans[0].char_start as usize)
            .take((spans[0].char_end - spans[0].char_start) as usize)
            .collect();
        assert_eq!(matched, "https://example.com/ok");
    }

    #[test]
    fn pathological_unclosed_brackets_scan_in_linear_time() {
        let mut text = "[".repeat(50_000);
        text.push_str(" https://example.com/done");
        let spans = scan_links(&text);
        assert_eq!(spans.len(), 1);
    }
}
