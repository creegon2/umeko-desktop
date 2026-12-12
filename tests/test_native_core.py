"""Parity, bounds, and fallback tests for the native Rust `umeko-core` library."""
import ctypes
import os
import random
import unittest
from unittest.mock import patch

from app import conversation_links, native_core, syntax_highlight, text_links


SAMPLES = {
    'python': '@dataclass\nclass Box:\n    def get(self, x: int = 42) -> str:\n        # 中文注释 😀\n        return f"𠮷={x}"\n',
    'javascript': '// js\nexport async function run(a = 1) { return `hi ${a}`; }\n',
    'typescript': 'interface Item { id: number; name: string }\nconst x: Item = { id: 1, name: "a" };\n',
    'json': '{"key": "value", "count": 42, "ok": true, "none": null}\n',
    'yaml': '# cfg\nname: "umeko"\nenabled: true\ncount: 3\n',
    'bash': '#!/bin/bash\nif [ "$USER" = "umeko" ]; then echo "ok"; fi\n',
    'powershell': '<# doc #>\nfunction Get-ItemInfo { param($Path = "C:\\a") return 1 }\n',
    'c': '#include <stdio.h>\nint main(void) { return 0; /* end */ }\n',
    'cpp': 'template<typename T> class Vec { public: size_t size() const { return 0; } };\n',
    'csharp': 'public class App { public async Task Run() { var s = "ok"; } }\n',
    'java': '@Override\npublic class Main { public static void main(String[] args) { int n = 7; } }\n',
    'go': 'package main\nfunc main() { s := `raw`; n := 10; _ = s; _ = n }\n',
    'rust': '#[derive(Debug)]\nfn parse<\'a>(s: &\'a str) -> Option<usize> { let r = r#"hi"#; Some(r.len()) }\n',
    'sql': '-- query\nSELECT COUNT(*) FROM messages WHERE id > 10 AND role = \'user\';\n',
    'html': '<!-- comment --><div class="card" data-id="1">&amp;</div>\n',
    'xml': '<root attr="1"><!-- x --><item/></root>\n',
    'css': '/* style */\n@media screen { .card { color: #ff00aa; width: 100%; } }\n',
    'diff': 'diff --git a/a b/a\n@@ -1,2 +1,2 @@\n-old\n+new\n',
}


class NativeCoreTests(unittest.TestCase):
    def setUp(self):
        native_core.reset_cache()

    def tearDown(self):
        native_core.reset_cache()

    def test_all_18_languages_produce_valid_utf16_spans(self):
        if not native_core.available():
            self.skipTest('umeko-core native library not built')
        valid_groups = set(syntax_highlight.COLORS[False].keys())
        self.assertEqual(set(SAMPLES.keys()), syntax_highlight.LANGUAGES)
        for lang, code in SAMPLES.items():
            with self.subTest(language=lang):
                tokens = syntax_highlight.tokenize(code, lang)
                self.assertGreater(tokens.count, 0)
                raw_lines = code.split('\n')
                for line_idx, spans in tokens.lines.items():
                    self.assertGreaterEqual(line_idx, 0)
                    self.assertLess(line_idx, len(raw_lines))
                    line_utf16 = len(raw_lines[line_idx].rstrip('\r').encode('utf-16-le')) // 2
                    for start, length, group in spans:
                        self.assertIn(group, valid_groups)
                        self.assertGreaterEqual(start, 0)
                        self.assertGreater(length, 0)
                        self.assertLessEqual(start + length, line_utf16)

    def test_link_scanner_matches_python_fallback_exactly(self):
        if not native_core.available():
            self.skipTest('umeko-core native library not built')
        corpus = [
            '😀 https://example.com/a?q=1#part http://localhost:8123 www.example.org',
            '结果：example.com，网址（www.example.org）。另见 https://example.com/a_(b).',
            'https://example.com\n```python\nhttps://example.org\n```\nwww.example.net\n~~~\nhttp://example.edu',
            '[文档](https://example.com/docs_(1)) 和 [站点](www.example.org/x) 以及 https://例子.中国/路径',
            'http://127.0.0.1:3000/x https://[::1]:3000 file:///tmp/a javascript:alert(1) https://user:pw@a.com',
            '纯文本没有链接 123/456 src/app.py:12 README.md example.com',
            '使用HTTP协议',
            '地址为www.example.com',
            '访问https://example.com',
            'https://example.com 网址：www.example.org [文档](https://example.com/docs)',
            '使用HTTP协议，地址为www.example.com，访问https://example.com，另见 https://example.com 与 网址：www.example.org 和 [文档](https://example.com/docs)',
        ]
        for trigger in ('使用HTTP协议', '地址为www.example.com', '访问https://example.com'):
            for end in range(1, len(trigger) + 1):
                corpus.append(trigger[:end])
        for text in corpus:
            with self.subTest(text=text[:40]):
                native_links = conversation_links.recognize_links(text)
                native_fences = conversation_links.fenced_ranges(text)
                native_spans = text_links.resolve_spans(text, [], {}, lambda: False)
                with patch.dict(os.environ, {'UMEKO_DISABLE_NATIVE_CORE': '1'}):
                    native_core.reset_cache()
                    self.assertFalse(native_core.available())
                    py_links = conversation_links.recognize_links(text)
                    py_fences = conversation_links.fenced_ranges(text)
                    py_spans = text_links.resolve_spans(text, [], {}, lambda: False)
                native_core.reset_cache()
                self.assertEqual(native_links, py_links)
                self.assertEqual(native_fences, py_fences)
                self.assertEqual(native_spans, py_spans)

    def test_fallback_works_when_native_core_disabled(self):
        with patch.dict(os.environ, {'UMEKO_DISABLE_NATIVE_CORE': '1'}):
            native_core.reset_cache()
            self.assertFalse(native_core.available())
            links = conversation_links.recognize_links('see https://example.com')
            self.assertEqual(len(links), 1)
            self.assertEqual(links[0].target, 'https://example.com')

    def test_simulated_panic_falls_back_and_logs_once_without_text(self):
        secret_text = '访问https://example.com 隐私片段TOKEN_SHOULD_NOT_APPEAR https://example.org'
        expected_len = len(secret_text.encode('utf-8'))

        class FakePanicLib:
            def __init__(self):
                self._panicked = False

            def umeko_core_scan_links(self, _src, _len, _out):
                self._panicked = True
                return False

            def umeko_core_fenced_ranges(self, _src, _len, _out):
                self._panicked = True
                return False

            def umeko_core_is_code_path(self, _src, _len):
                self._panicked = True
                return False

            def umeko_core_highlight(self, _src, _len, _lang, _lang_len, _max, _out):
                self._panicked = False
                return False

            def umeko_core_take_last_panic(self):
                was = self._panicked
                self._panicked = False
                return was

        fake = FakePanicLib()
        with patch.object(native_core, '_library', return_value=fake):
            with self.assertLogs('app.native_core', level='WARNING') as cm:
                self.assertIsNone(native_core.scan_links(secret_text))
                # Calling twice (including through conversation_links and text_links) must still log only once.
                links = conversation_links.recognize_links(secret_text)
                self.assertEqual([item.target for item in links], ['https://example.org'])
                spans = text_links.resolve_spans(secret_text, [], {}, lambda: False)
                self.assertEqual([info['target'] for _, _, info in spans], ['https://example.org'])
            scan_warnings = [m for m in cm.output if 'scan_links' in m]
            self.assertEqual(len(scan_warnings), 1)
            self.assertIn(f'input_len={expected_len}', scan_warnings[0])
            self.assertNotIn('TOKEN_SHOULD_NOT_APPEAR', scan_warnings[0])
            self.assertNotIn('访问https://example.com', scan_warnings[0])

            # is_code_path checks panic flag even though return type is bool.
            with self.assertLogs('app.native_core', level='WARNING') as cm_path:
                self.assertIsNone(native_core.is_code_path('app/main.py'))
                self.assertIsNone(native_core.is_code_path('app/main.py'))
            self.assertEqual(len(cm_path.output), 1)
            self.assertIn('is_code_path', cm_path.output[0])
            self.assertNotIn('app/main.py', cm_path.output[0])

            # Unknown language in highlight returns false normally and must not log a warning.
            with self.assertNoLogs('app.native_core', level='WARNING'):
                self.assertIsNone(native_core.highlight('x = 1', 'unknown-language', 100))

    def test_library_without_take_last_panic_export_still_works(self):
        # A v0.9.1-era umeko_core library has every other export but not
        # umeko_core_take_last_panic; _library() must still load it and the
        # wrappers must never touch the missing export.
        class FakeFunction:
            def __init__(self, impl):
                self._impl = impl
                self.argtypes = None
                self.restype = None
                self.calls = 0

            def __call__(self, *args):
                self.calls += 1
                return self._impl(*args)

        span = native_core._LINK_SPAN_STRUCT.pack(0, 19, 0, 19, 0, 0)
        span_buffer = ctypes.create_string_buffer(span, len(span))

        def fill_links(_src, _len, out):
            view = out._obj
            view.handle = 1
            view.spans = ctypes.addressof(span_buffer)
            view.count = 1
            return True

        class OldLibrary:
            def __init__(self):
                self.scan_result = True
                self.code_path_result = True
                self.umeko_core_highlight = FakeFunction(lambda *_args: False)
                self.umeko_core_highlight_free = FakeFunction(lambda _handle: None)
                self.umeko_core_scan_links = FakeFunction(
                    lambda src, size, out: fill_links(src, size, out) if self.scan_result else False
                )
                self.umeko_core_links_free = FakeFunction(lambda _handle: None)
                self.umeko_core_fenced_ranges = FakeFunction(lambda *_args: False)
                self.umeko_core_fenced_free = FakeFunction(lambda _handle: None)
                self.umeko_core_split_blocks = FakeFunction(lambda *_args: False)
                self.umeko_core_render_markdown_html = FakeFunction(lambda *_args: False)
                self.umeko_core_bytes_free = FakeFunction(lambda _handle: None)
                self.umeko_core_is_code_path = FakeFunction(lambda *_args: self.code_path_result)
                self.umeko_core_classify_diff_lines = FakeFunction(lambda *_args: False)
                self.umeko_core_diff_free = FakeFunction(lambda _handle: None)

        old_lib = OldLibrary()
        self.assertFalse(hasattr(old_lib, 'umeko_core_take_last_panic'))
        environ = {key: value for key, value in os.environ.items() if key != 'UMEKO_DISABLE_NATIVE_CORE'}
        native_core.reset_cache()
        with patch.dict(os.environ, environ, clear=True), \
                patch('app.native_core.ctypes.CDLL', return_value=old_lib) as cdll, \
                patch.object(native_core.Path, 'is_file', return_value=True):
            self.assertIs(native_core.available(), True)
            cdll.assert_called_once()
            with self.assertNoLogs('app.native_core', level='WARNING'):
                old_lib.scan_result = True
                self.assertEqual(native_core.scan_links('https://example.com'), [(0, 19, 0, 19, 0, 0)])
                self.assertEqual(old_lib.umeko_core_links_free.calls, 1)

                old_lib.scan_result = False
                self.assertIsNone(native_core.scan_links('访问https://example.com'))
                self.assertIsNone(native_core.highlight('x = 1', 'python', 100))
                self.assertEqual(old_lib.umeko_core_links_free.calls, 1)
                self.assertEqual(old_lib.umeko_core_highlight_free.calls, 0)

                old_lib.code_path_result = True
                self.assertIs(native_core.is_code_path('app/main.py'), True)
                old_lib.code_path_result = False
                self.assertIs(native_core.is_code_path('not a path'), False)

    def test_unknown_language_highlight_logs_no_warning_with_real_library(self):
        if not native_core.available():
            self.skipTest('umeko-core native library not built')
        with self.assertNoLogs('app.native_core', level='WARNING'):
            self.assertIsNone(native_core.highlight('x = 1', 'unknown-language', 100))

    def test_random_fixed_seed_link_parity_with_python(self):
        if not native_core.available():
            self.skipTest('umeko-core native library not built')
        rng = random.Random(20261212)
        pieces = [
            '中', '文', '使用', '地址为', '访问', '网址：', '😀', '𠮷',
            ' ', '\n', 'http', 'HTTP', 'http://', 'https://', 'www.', 'WWW.',
            'example.com', 'example.org/a_(b)', 'localhost:8080', '例子.中国',
            '，', '。', '（', '）', '(', ')', '[', ']', '`', '```', '~~~', '\\', 'a', '1',
        ]
        for _ in range(300):
            text = ''.join(rng.choice(pieces) for _ in range(rng.randint(1, 14)))
            native_links = conversation_links.recognize_links(text)
            native_fences = conversation_links.fenced_ranges(text)
            native_spans = text_links.resolve_spans(text, [], {}, lambda: False)
            with patch.dict(os.environ, {'UMEKO_DISABLE_NATIVE_CORE': '1'}):
                native_core.reset_cache()
                py_links = conversation_links.recognize_links(text)
                py_fences = conversation_links.fenced_ranges(text)
                py_spans = text_links.resolve_spans(text, [], {}, lambda: False)
            native_core.reset_cache()
            self.assertEqual(native_links, py_links, f'link mismatch on {text!r}')
            self.assertEqual(native_fences, py_fences, f'fence mismatch on {text!r}')
            self.assertEqual(native_spans, py_spans, f'span mismatch on {text!r}')


if __name__ == '__main__':
    unittest.main()
