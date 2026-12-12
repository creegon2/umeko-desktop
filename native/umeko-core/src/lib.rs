//! Zero-GIL native text acceleration for Umeko Desktop (macOS, Windows, Linux).
//!
//! Exposed over a small C ABI loaded via Python `ctypes.CDLL` (which releases
//! the GIL around every call). Keeps zero external crate dependencies so
//! offline/locked builds stay fast and reproducible across all targets.

mod links;
mod markdown;
mod syntax;

use std::cell::Cell;
use std::ffi::c_void;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::slice;

pub use links::{FencedRange, LinkSpan};
pub use markdown::DiffLine;
pub use syntax::HighlightSpan;

thread_local! {
    static LAST_PANIC: Cell<bool> = const { Cell::new(false) };
}

#[cfg(test)]
thread_local! {
    static FORCE_PANIC_IN_TEST: Cell<bool> = const { Cell::new(false) };
}

#[inline]
fn catch_ffi_bool<F: FnOnce() -> bool>(f: F) -> bool {
    LAST_PANIC.with(|flag| flag.set(false));
    match catch_unwind(AssertUnwindSafe(|| {
        #[cfg(test)]
        if FORCE_PANIC_IN_TEST.with(|flag| flag.replace(false)) {
            panic!("forced panic in cfg(test)");
        }
        f()
    })) {
        Ok(value) => value,
        Err(_) => {
            LAST_PANIC.with(|flag| flag.set(true));
            false
        }
    }
}

#[inline]
fn catch_ffi_void<F: FnOnce()>(f: F) {
    if catch_unwind(AssertUnwindSafe(|| {
        #[cfg(test)]
        if FORCE_PANIC_IN_TEST.with(|flag| flag.replace(false)) {
            panic!("forced panic in cfg(test)");
        }
        f();
    }))
    .is_err()
    {
        LAST_PANIC.with(|flag| flag.set(true));
    }
}

/// Return whether the previous FFI call on this thread panicked, and clear the flag.
#[no_mangle]
pub extern "C" fn umeko_core_take_last_panic() -> bool {
    LAST_PANIC.with(|flag| flag.replace(false))
}

#[repr(C)]
pub struct HighlightView {
    pub handle: *mut c_void,
    pub spans: *const HighlightSpan,
    pub count: usize,
    pub overflow: bool,
}

#[repr(C)]
pub struct LinkView {
    pub handle: *mut c_void,
    pub spans: *const LinkSpan,
    pub count: usize,
}

#[repr(C)]
pub struct FencedView {
    pub handle: *mut c_void,
    pub ranges: *const FencedRange,
    pub count: usize,
}

#[repr(C)]
pub struct BytesView {
    pub handle: *mut c_void,
    pub data: *const u8,
    pub len: usize,
}

#[repr(C)]
pub struct DiffView {
    pub handle: *mut c_void,
    pub lines: *const DiffLine,
    pub count: usize,
}

struct HighlightBox {
    spans: Vec<HighlightSpan>,
}

struct LinkBox {
    spans: Vec<LinkSpan>,
}

struct FencedBox {
    ranges: Vec<FencedRange>,
}

struct BytesBox {
    data: String,
}

struct DiffBox {
    lines: Vec<DiffLine>,
}

fn read_utf8<'a>(ptr: *const u8, len: usize) -> Option<&'a str> {
    if len == 0 {
        return Some("");
    }
    if ptr.is_null() {
        return None;
    }
    let bytes = unsafe { slice::from_raw_parts(ptr, len) };
    std::str::from_utf8(bytes).ok()
}

/// Tokenize `text` for canonical language name `lang` into per-line Qt UTF-16 spans.
#[no_mangle]
pub extern "C" fn umeko_core_highlight(
    text: *const u8,
    text_len: usize,
    lang: *const u8,
    lang_len: usize,
    max_spans: usize,
    out: *mut HighlightView,
) -> bool {
    catch_ffi_bool(|| {
        if out.is_null() {
            return false;
        }
        let (Some(src), Some(lang_str)) = (read_utf8(text, text_len), read_utf8(lang, lang_len)) else {
            return false;
        };
        let Some(language) = syntax::Language::from_name(lang_str) else {
            return false;
        };
        let (spans, overflow) = syntax::tokenize(src, language, max_spans);
        let boxed = Box::new(HighlightBox { spans });
        let ptr = boxed.spans.as_ptr();
        let count = boxed.spans.len();
        let handle = Box::into_raw(boxed) as *mut c_void;
        unsafe {
            *out = HighlightView {
                handle,
                spans: ptr,
                count,
                overflow,
            };
        }
        true
    })
}

#[no_mangle]
pub extern "C" fn umeko_core_highlight_free(handle: *mut c_void) {
    catch_ffi_void(|| {
        if !handle.is_null() {
            unsafe {
                drop(Box::from_raw(handle as *mut HighlightBox));
            }
        }
    });
}

/// Scan `text` for explicit web links (excluding fenced code blocks).
#[no_mangle]
pub extern "C" fn umeko_core_scan_links(
    text: *const u8,
    text_len: usize,
    out: *mut LinkView,
) -> bool {
    catch_ffi_bool(|| {
        if out.is_null() {
            return false;
        }
        let Some(src) = read_utf8(text, text_len) else {
            return false;
        };
        let spans = links::scan_links(src);
        let boxed = Box::new(LinkBox { spans });
        let ptr = boxed.spans.as_ptr();
        let count = boxed.spans.len();
        let handle = Box::into_raw(boxed) as *mut c_void;
        unsafe {
            *out = LinkView {
                handle,
                spans: ptr,
                count,
            };
        }
        true
    })
}

#[no_mangle]
pub extern "C" fn umeko_core_links_free(handle: *mut c_void) {
    catch_ffi_void(|| {
        if !handle.is_null() {
            unsafe {
                drop(Box::from_raw(handle as *mut LinkBox));
            }
        }
    });
}

/// Find Markdown fenced code block ranges (both char and UTF-16 offsets).
#[no_mangle]
pub extern "C" fn umeko_core_fenced_ranges(
    text: *const u8,
    text_len: usize,
    out: *mut FencedView,
) -> bool {
    catch_ffi_bool(|| {
        if out.is_null() {
            return false;
        }
        let Some(src) = read_utf8(text, text_len) else {
            return false;
        };
        let ranges = links::fenced_ranges(src);
        let boxed = Box::new(FencedBox { ranges });
        let ptr = boxed.ranges.as_ptr();
        let count = boxed.ranges.len();
        let handle = Box::into_raw(boxed) as *mut c_void;
        unsafe {
            *out = FencedView {
                handle,
                ranges: ptr,
                count,
            };
        }
        true
    })
}

#[no_mangle]
pub extern "C" fn umeko_core_fenced_free(handle: *mut c_void) {
    catch_ffi_void(|| {
        if !handle.is_null() {
            unsafe {
                drop(Box::from_raw(handle as *mut FencedBox));
            }
        }
    });
}

/// Split Markdown text into prose and fenced code blocks (returned as UTF-8 JSON).
#[no_mangle]
pub extern "C" fn umeko_core_split_blocks(
    text: *const u8,
    text_len: usize,
    is_markdown: bool,
    compact: bool,
    out: *mut BytesView,
) -> bool {
    catch_ffi_bool(|| {
        if out.is_null() {
            return false;
        }
        let Some(src) = read_utf8(text, text_len) else {
            return false;
        };
        let data = markdown::split_blocks_json(src, is_markdown, compact);
        let boxed = Box::new(BytesBox { data });
        let ptr = boxed.data.as_ptr();
        let len = boxed.data.len();
        let handle = Box::into_raw(boxed) as *mut c_void;
        unsafe {
            *out = BytesView {
                handle,
                data: ptr,
                len,
            };
        }
        true
    })
}

/// Compile CommonMark/GFM Markdown directly to Qt RichText HTML in native Rust.
#[no_mangle]
pub extern "C" fn umeko_core_render_markdown_html(
    text: *const u8,
    text_len: usize,
    dark: bool,
    base_px: u32,
    out: *mut BytesView,
) -> bool {
    catch_ffi_bool(|| {
        if out.is_null() {
            return false;
        }
        let Some(src) = read_utf8(text, text_len) else {
            return false;
        };
        let data = markdown::render_markdown_html(src, dark, base_px);
        let boxed = Box::new(BytesBox { data });
        let ptr = boxed.data.as_ptr();
        let len = boxed.data.len();
        let handle = Box::into_raw(boxed) as *mut c_void;
        unsafe {
            *out = BytesView {
                handle,
                data: ptr,
                len,
            };
        }
        true
    })
}

#[no_mangle]
pub extern "C" fn umeko_core_bytes_free(handle: *mut c_void) {
    catch_ffi_void(|| {
        if !handle.is_null() {
            unsafe {
                drop(Box::from_raw(handle as *mut BytesBox));
            }
        }
    });
}

/// Pure syntax check for plausible workspace file path tokens inside inline code.
#[no_mangle]
pub extern "C" fn umeko_core_is_code_path(text: *const u8, text_len: usize) -> bool {
    catch_ffi_bool(|| {
        let Some(src) = read_utf8(text, text_len) else {
            return false;
        };
        markdown::is_code_path(src)
    })
}

/// Classify lines of a `diff` block into add/del/hunk bands in a single pass.
#[no_mangle]
pub extern "C" fn umeko_core_classify_diff_lines(
    text: *const u8,
    text_len: usize,
    out: *mut DiffView,
) -> bool {
    catch_ffi_bool(|| {
        if out.is_null() {
            return false;
        }
        let Some(src) = read_utf8(text, text_len) else {
            return false;
        };
        let lines = markdown::classify_diff_lines(src);
        let boxed = Box::new(DiffBox { lines });
        let ptr = boxed.lines.as_ptr();
        let count = boxed.lines.len();
        let handle = Box::into_raw(boxed) as *mut c_void;
        unsafe {
            *out = DiffView {
                handle,
                lines: ptr,
                count,
            };
        }
        true
    })
}

#[no_mangle]
pub extern "C" fn umeko_core_diff_free(handle: *mut c_void) {
    catch_ffi_void(|| {
        if !handle.is_null() {
            unsafe {
                drop(Box::from_raw(handle as *mut DiffBox));
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ptr;

    struct SplitMix64(u64);

    impl SplitMix64 {
        fn next_u64(&mut self) -> u64 {
            self.0 = self.0.wrapping_add(0x9e3779b97f4a7c15);
            let mut z = self.0;
            z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
            z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
            z ^ (z >> 31)
        }

        fn next_usize(&mut self, bound: usize) -> usize {
            (self.next_u64() as usize) % bound
        }
    }

    fn utf16_table(text: &str) -> Vec<u32> {
        let mut table = Vec::with_capacity(text.chars().count() + 1);
        let mut units = 0u32;
        table.push(0);
        for ch in text.chars() {
            units += ch.len_utf16() as u32;
            table.push(units);
        }
        table
    }

    fn is_valid_blocks_json(s: &str) -> bool {
        let bytes = s.as_bytes();
        if bytes.first() != Some(&b'[') || bytes.last() != Some(&b']') {
            return false;
        }
        let mut i = 1usize;
        let end = bytes.len() - 1;
        let mut in_str = false;
        let mut escaped = false;
        let mut brace_depth = 0i32;
        while i < end {
            let b = bytes[i];
            if in_str {
                if escaped {
                    escaped = false;
                } else if b == b'\\' {
                    escaped = true;
                } else if b == b'"' {
                    in_str = false;
                } else if b < 0x20 {
                    return false;
                }
            } else {
                match b {
                    b'"' => in_str = true,
                    b'{' => brace_depth += 1,
                    b'}' => {
                        brace_depth -= 1;
                        if brace_depth < 0 {
                            return false;
                        }
                    }
                    _ => {}
                }
            }
            i += 1;
        }
        !in_str && !escaped && brace_depth == 0
    }

    fn exercise_all_exports(text: &str, check_all_langs: bool) {
        let bytes = text.as_bytes();
        let ptr_u8 = bytes.as_ptr();
        let len = bytes.len();
        let table = utf16_table(text);
        let char_count = table.len() - 1;
        let utf16_count = *table.last().unwrap() as usize;

        // 1. scan_links
        let mut lv = LinkView {
            handle: ptr::null_mut(),
            spans: ptr::null(),
            count: 0,
        };
        assert!(umeko_core_scan_links(ptr_u8, len, &mut lv));
        assert!(!umeko_core_take_last_panic());
        let spans = if lv.count == 0 {
            &[]
        } else {
            unsafe { slice::from_raw_parts(lv.spans, lv.count) }
        };
        for sp in spans {
            assert!(sp.char_start <= sp.char_end);
            assert!((sp.char_end as usize) <= char_count);
            assert!(sp.utf16_start <= sp.utf16_end);
            assert!((sp.utf16_end as usize) <= utf16_count);
            assert_eq!(table[sp.char_start as usize], sp.utf16_start);
            assert_eq!(table[sp.char_end as usize], sp.utf16_end);
        }
        umeko_core_links_free(lv.handle);
        assert!(!umeko_core_take_last_panic());

        // 2. fenced_ranges
        let mut fv = FencedView {
            handle: ptr::null_mut(),
            ranges: ptr::null(),
            count: 0,
        };
        assert!(umeko_core_fenced_ranges(ptr_u8, len, &mut fv));
        assert!(!umeko_core_take_last_panic());
        let ranges = if fv.count == 0 {
            &[]
        } else {
            unsafe { slice::from_raw_parts(fv.ranges, fv.count) }
        };
        for rg in ranges {
            assert!(rg.char_start <= rg.char_end);
            assert!((rg.char_end as usize) <= char_count);
            assert!(rg.utf16_start <= rg.utf16_end);
            assert!((rg.utf16_end as usize) <= utf16_count);
            assert_eq!(table[rg.char_start as usize], rg.utf16_start);
            assert_eq!(table[rg.char_end as usize], rg.utf16_end);
        }
        umeko_core_fenced_free(fv.handle);
        assert!(!umeko_core_take_last_panic());

        // 3. split_blocks
        let mut bv = BytesView {
            handle: ptr::null_mut(),
            data: ptr::null(),
            len: 0,
        };
        assert!(umeko_core_split_blocks(ptr_u8, len, true, false, &mut bv));
        assert!(!umeko_core_take_last_panic());
        let json_bytes = if bv.len == 0 {
            &[]
        } else {
            unsafe { slice::from_raw_parts(bv.data, bv.len) }
        };
        let json_str = std::str::from_utf8(json_bytes).expect("split_blocks must return valid UTF-8");
        assert!(is_valid_blocks_json(json_str), "invalid JSON from split_blocks: {json_str}");
        umeko_core_bytes_free(bv.handle);
        assert!(!umeko_core_take_last_panic());

        // 4. render_markdown_html
        let mut hv = BytesView {
            handle: ptr::null_mut(),
            data: ptr::null(),
            len: 0,
        };
        assert!(umeko_core_render_markdown_html(ptr_u8, len, false, 13, &mut hv));
        assert!(!umeko_core_take_last_panic());
        let html_bytes = if hv.len == 0 {
            &[]
        } else {
            unsafe { slice::from_raw_parts(hv.data, hv.len) }
        };
        assert!(std::str::from_utf8(html_bytes).is_ok());
        umeko_core_bytes_free(hv.handle);
        assert!(!umeko_core_take_last_panic());

        // 5. is_code_path
        let _ = umeko_core_is_code_path(ptr_u8, len);
        assert!(!umeko_core_take_last_panic());

        // 6. classify_diff_lines
        let mut dv = DiffView {
            handle: ptr::null_mut(),
            lines: ptr::null(),
            count: 0,
        };
        assert!(umeko_core_classify_diff_lines(ptr_u8, len, &mut dv));
        assert!(!umeko_core_take_last_panic());
        umeko_core_diff_free(dv.handle);
        assert!(!umeko_core_take_last_panic());

        // 7. highlight
        let langs: &[&str] = if check_all_langs {
            &[
                "python", "javascript", "typescript", "json", "yaml", "bash", "powershell",
                "c", "cpp", "csharp", "java", "go", "rust", "sql", "html", "xml", "css", "diff",
            ]
        } else {
            &["python", "rust", "yaml", "json", "bash", "sql"]
        };
        for lang in langs {
            let mut sv = HighlightView {
                handle: ptr::null_mut(),
                spans: ptr::null(),
                count: 0,
                overflow: false,
            };
            assert!(umeko_core_highlight(
                ptr_u8,
                len,
                lang.as_ptr(),
                lang.len(),
                4096,
                &mut sv
            ));
            assert!(!umeko_core_take_last_panic());
            umeko_core_highlight_free(sv.handle);
            assert!(!umeko_core_take_last_panic());
        }
    }

    #[test]
    fn trigger_strings_and_all_prefixes_across_all_exports() {
        let triggers = [
            "使用HTTP协议",
            "地址为www.example.com",
            "访问https://example.com",
            "独立链接 https://example.com 网址：www.example.org [文档](https://example.com/docs)",
        ];
        for s in triggers {
            let chars: Vec<char> = s.chars().collect();
            for end in 0..=chars.len() {
                let prefix: String = chars[..end].iter().collect();
                exercise_all_exports(&prefix, true);
            }
        }
        assert!(links::scan_links("使用HTTP协议").is_empty());
        assert!(links::scan_links("地址为www.example.com").is_empty());
        assert!(links::scan_links("访问https://example.com").is_empty());
        let valid = links::scan_links("https://example.com 网址：www.example.org [文档](https://example.com/docs)");
        assert_eq!(valid.len(), 3);
    }

    #[test]
    fn fixed_seed_generator_all_prefixes_no_panic_and_exact_offsets() {
        let pieces: &[&str] = &[
            "中", "文", "用", "为", "问", "址", "协", "议",
            "😀", "𠮷", "🚀",
            "a", "Z", "0", " ", "\n", "\r\n", "\t",
            "http", "HTTP", "http://", "https://", "HTTPS://", "www.", "WWW.",
            "example.com", "example.org/a_(b)", "[::1]:8080", "例子.中国",
            "，", "。", "：", "（", "）", "【", "】",
            ".", ",", ":", ";", "(", ")", "[", "]", "{", "}", "<", ">",
            "`", "```", "~~~", "\\", "\\中", "\\😀", "*", "**", "_", "__", "~", "~~",
            "\"", "'", "'''", "\"\"\"", "#", "//", "/*", "*/", "@@", "+", "-",
        ];
        let mut rng = SplitMix64(0x9E37_2026_1212_CAFE);
        for case_idx in 0..3000usize {
            let count = 1 + rng.next_usize(10);
            let mut s = String::new();
            for _ in 0..count {
                s.push_str(pieces[rng.next_usize(pieces.len())]);
            }
            // Test full generated string across all exports
            exercise_all_exports(&s, case_idx < 100);
            // Test every character prefix of the generated string across scan_links,
            // fenced_ranges, split_blocks, render_markdown_html, is_code_path,
            // classify_diff_lines, and highlight (first 250 full-export prefixes;
            // all 3000 strings' prefixes through scan_links + fenced_ranges).
            let mut byte_end = 0usize;
            for ch in s.chars() {
                byte_end += ch.len_utf8();
                let pref = &s[..byte_end];
                if case_idx < 250 {
                    exercise_all_exports(pref, false);
                } else {
                    let table = utf16_table(pref);
                    let char_count = table.len() - 1;
                    let utf16_count = *table.last().unwrap() as usize;
                    for sp in links::scan_links(pref) {
                        assert!(sp.char_start <= sp.char_end);
                        assert!((sp.char_end as usize) <= char_count);
                        assert!(sp.utf16_start <= sp.utf16_end);
                        assert!((sp.utf16_end as usize) <= utf16_count);
                        assert_eq!(table[sp.char_start as usize], sp.utf16_start);
                        assert_eq!(table[sp.char_end as usize], sp.utf16_end);
                    }
                    for rg in links::fenced_ranges(pref) {
                        assert!(rg.char_start <= rg.char_end);
                        assert!((rg.char_end as usize) <= char_count);
                        assert!(rg.utf16_start <= rg.utf16_end);
                        assert!((rg.utf16_end as usize) <= utf16_count);
                        assert_eq!(table[rg.char_start as usize], rg.utf16_start);
                        assert_eq!(table[rg.char_end as usize], rg.utf16_end);
                    }
                }
            }
        }
    }

    #[test]
    fn forced_panic_caught_at_extern_c_boundary_and_reported_once() {
        let sentinel_handle = 0x1234usize as *mut c_void;
        let sample = b"https://example.com";

        // 1. scan_links
        let mut lv = LinkView {
            handle: sentinel_handle,
            spans: ptr::null(),
            count: 99,
        };
        FORCE_PANIC_IN_TEST.with(|f| f.set(true));
        assert!(!umeko_core_scan_links(sample.as_ptr(), sample.len(), &mut lv));
        assert_eq!(lv.handle, sentinel_handle);
        assert_eq!(lv.count, 99);
        assert!(umeko_core_take_last_panic());
        assert!(!umeko_core_take_last_panic());

        // 2. highlight
        let mut hv = HighlightView {
            handle: sentinel_handle,
            spans: ptr::null(),
            count: 77,
            overflow: true,
        };
        let lang = b"python";
        FORCE_PANIC_IN_TEST.with(|f| f.set(true));
        assert!(!umeko_core_highlight(sample.as_ptr(), sample.len(), lang.as_ptr(), lang.len(), 100, &mut hv));
        assert_eq!(hv.handle, sentinel_handle);
        assert_eq!(hv.count, 77);
        assert!(umeko_core_take_last_panic());
        assert!(!umeko_core_take_last_panic());

        // 3. highlight with unknown language (normal false, NOT a panic)
        let bad_lang = b"no_such_lang";
        assert!(!umeko_core_highlight(sample.as_ptr(), sample.len(), bad_lang.as_ptr(), bad_lang.len(), 100, &mut hv));
        assert!(!umeko_core_take_last_panic());

        // 4. fenced_ranges
        let mut fv = FencedView {
            handle: sentinel_handle,
            ranges: ptr::null(),
            count: 55,
        };
        FORCE_PANIC_IN_TEST.with(|f| f.set(true));
        assert!(!umeko_core_fenced_ranges(sample.as_ptr(), sample.len(), &mut fv));
        assert_eq!(fv.handle, sentinel_handle);
        assert_eq!(fv.count, 55);
        assert!(umeko_core_take_last_panic());
        assert!(!umeko_core_take_last_panic());

        // 5. split_blocks & render_markdown_html
        let mut bv = BytesView {
            handle: sentinel_handle,
            data: ptr::null(),
            len: 44,
        };
        FORCE_PANIC_IN_TEST.with(|f| f.set(true));
        assert!(!umeko_core_split_blocks(sample.as_ptr(), sample.len(), true, false, &mut bv));
        assert_eq!(bv.handle, sentinel_handle);
        assert_eq!(bv.len, 44);
        assert!(umeko_core_take_last_panic());
        assert!(!umeko_core_take_last_panic());

        FORCE_PANIC_IN_TEST.with(|f| f.set(true));
        assert!(!umeko_core_render_markdown_html(sample.as_ptr(), sample.len(), false, 13, &mut bv));
        assert_eq!(bv.handle, sentinel_handle);
        assert_eq!(bv.len, 44);
        assert!(umeko_core_take_last_panic());
        assert!(!umeko_core_take_last_panic());

        // 6. is_code_path
        FORCE_PANIC_IN_TEST.with(|f| f.set(true));
        assert!(!umeko_core_is_code_path(sample.as_ptr(), sample.len()));
        assert!(umeko_core_take_last_panic());
        assert!(!umeko_core_take_last_panic());

        // 7. classify_diff_lines
        let mut dv = DiffView {
            handle: sentinel_handle,
            lines: ptr::null(),
            count: 33,
        };
        FORCE_PANIC_IN_TEST.with(|f| f.set(true));
        assert!(!umeko_core_classify_diff_lines(sample.as_ptr(), sample.len(), &mut dv));
        assert_eq!(dv.handle, sentinel_handle);
        assert_eq!(dv.count, 33);
        assert!(umeko_core_take_last_panic());
        assert!(!umeko_core_take_last_panic());

        // 8. *_free swallows panic without aborting
        FORCE_PANIC_IN_TEST.with(|f| f.set(true));
        umeko_core_links_free(ptr::null_mut());
        assert!(umeko_core_take_last_panic());
        assert!(!umeko_core_take_last_panic());
    }
}
