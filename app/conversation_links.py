"""Recognize explicit web links and local file paths in conversation text, without Qt or I/O.

Offsets are Python string offsets, not QTextDocument UTF-16 offsets.
Markdown parsing belongs to the renderer. The local path rules mirror
`native/umeko-core/src/links.rs`; tests compare both on the same input.
"""

from dataclasses import dataclass
import ipaddress
import re
import sys
from urllib.parse import urlsplit


@dataclass(frozen=True)
class ConversationLink:
    start: int
    end: int
    kind: str
    target: str
    line: int = 0
    column: int = 0


_MARKDOWN_LINK = re.compile(r"\[[^\]\r\n]*\]\((https?://[^\s<>]+|www\.[^\s<>]+)\)", re.IGNORECASE)
_WEB_TOKEN = re.compile(r"[^\s<>\"'`，。；！？、：【】《》（）,;]+")


def web_url(text: str) -> str | None:
    """Validate an explicit http(s) or www target without filesystem/network I/O."""
    if not text or text != text.strip() or re.search(r"\s|[<>\\\x00-\x1f]", text):
        return None
    explicit = bool(re.match(r"https?://", text, re.IGNORECASE))
    if not explicit and not text.lower().startswith("www."):
        return None
    candidate = text if explicit else "https://" + text
    try:
        parsed = urlsplit(candidate)
        host = parsed.hostname
        if (parsed.scheme.lower() not in {"http", "https"} or not host
                or parsed.username is not None or parsed.password is not None):
            return None
        if parsed.port is not None and not 0 < parsed.port <= 65535:
            return None
        ascii_host = host.encode("idna").decode("ascii").lower()
    except (ValueError, UnicodeError):
        return None
    try:
        ipaddress.ip_address(ascii_host)
        return candidate if explicit else None
    except ValueError:
        pass
    if explicit and ascii_host == "localhost":
        return candidate
    labels = ascii_host.split(".")
    if (len(ascii_host) > 253
            or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", p)
                   for p in labels)):
        return None
    if explicit:
        return candidate
    if len(labels) < 3:
        return None
    return candidate


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and (text[start].isspace() or text[start] in "([{（"):
        start += 1
    while end > start:
        last = text[end - 1]
        if last.isspace() or last in ".:!?，。；！？、）":
            end -= 1
        elif last in ")]}":
            opening = {")": "(", "]": "[", "}": "{"}[last]
            value = text[start:end]
            if value.count(last) > value.count(opening):
                end -= 1
            else:
                break
        else:
            break
    return start, end


def fenced_ranges(text: str) -> list[tuple[int, int]]:
    """Find Markdown-style fenced blocks in plain tool output, including EOF."""
    from . import native_core
    native = native_core.fenced_ranges(text)
    if native is not None:
        return [(a, b) for a, b, _, _ in native]
    ranges = []
    opening = None
    offset = 0
    for line in text.splitlines(keepends=True):
        match = re.match(r"^[ \t]{0,3}(`{3,}|~{3,})([^\r\n]*)", line)
        if opening is None:
            if match:
                marker = match[1]
                opening = (offset, marker[0], len(marker))
        elif (match and match[1][0] == opening[1]
              and len(match[1]) >= opening[2] and not match[2].strip()):
            ranges.append((opening[0], offset + len(line)))
            opening = None
        offset += len(line)
    if opening is not None:
        ranges.append((opening[0], len(text)))
    return ranges


def recognize_links(text: str, *, cancelled=lambda: False) -> list[ConversationLink]:
    """Return explicit web links, excluding fenced code and bare domains."""
    if cancelled():
        return []
    from . import native_core
    native = native_core.scan_links(text)
    if native is not None:
        links: list[ConversationLink] = []
        for cs, ce, _, _, implicit_https, needs_idna in native:
            if cancelled():
                return []
            raw = text[cs:ce]
            if needs_idna:
                url = web_url(raw)
                if not url:
                    continue
            else:
                url = ("https://" + raw) if implicit_https else raw
            links.append(ConversationLink(cs, ce, "url", url))
        return links
    links: list[ConversationLink] = []
    fences = fenced_ranges(text)
    # Tool details retain raw Markdown, so only its explicit web destination
    # receives an anchor. Reply Markdown anchors come from the renderer.
    occupied = list(fences)
    for markdown in _MARKDOWN_LINK.finditer(text):
        if cancelled():
            return []
        start, end = markdown.span(1)
        if any(start < right and end > left for left, right in occupied):
            continue
        url = web_url(markdown[1])
        if url:
            links.append(ConversationLink(start, end, "url", url))
            occupied.append(markdown.span())
    for token in _WEB_TOKEN.finditer(text):
        if cancelled():
            return []
        start, end = _trim(text, token.start(), token.end())
        if start >= end or any(start < right and end > left for left, right in occupied):
            continue
        url = web_url(text[start:end])
        if url:
            links.append(ConversationLink(start, end, "url", url))
    return sorted(links, key=lambda item: item.start)


# ---------------------------------------------------------------------------
# Local file paths. Pure string rules: no filesystem, network or registry
# access, so a long transcript never touches the disk or a remote share.
# Limits follow VS Code's terminal link detector (terminalLocalLinkDetector.ts).

MAX_PATH_CHARS = 1024
MAX_PATH_LINE_CHARS = 2000
MAX_PATHS_PER_LINE = 10
_RUST_SPACE_EXTRA = '\x1c\x1d\x1e\x1f'  # str.isspace() is broader than Rust's White_Space
_PATH_TOKEN_SEPARATORS = set('<>"\'`|,;，。；！？、：【】《》（）「」『』')
_WEB_SUFFIXES = ('COM', 'ORG', 'NET', 'CN', 'EDU', 'GOV', 'IO')
_KNOWN_NAMES = ('makefile', 'dockerfile', 'cmakelists.txt', 'readme', 'license', '.gitignore', '.env')
_ASCII_DIGITS = frozenset('0123456789')
_ASCII_ALNUM = frozenset('0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ')


def _space(ch):
    return ch.isspace() and ch not in _RUST_SPACE_EXTRA


def _strip(text):
    start, end = 0, len(text)
    while start < end and _space(text[start]):
        start += 1
    while end > start and _space(text[end - 1]):
        end -= 1
    return text[start:end]


def _ascii_upper(text):
    return ''.join(chr(ord(c) - 32) if 'a' <= c <= 'z' else c for c in text)


def _control(text):
    return any(ord(c) < 0x20 or c == '\x7f' for c in text)


def is_remote_or_device_path(raw: str) -> bool:
    """UNC and device paths: Windows contacts the host as soon as one reaches a filesystem call."""
    sep = '\\/'
    return (len(raw) >= 2 and raw[0] in sep and raw[1] in sep) or (
        len(raw) >= 4 and raw[0] in sep and raw[1] == '?' and raw[2] == '?' and raw[3] in sep)


def _drive_prefix(text):
    return len(text) >= 3 and text[0].isascii() and text[0].isalpha() and text[1] == ':' and text[2] in '/\\'


def _percent_decode(text):
    if '%' not in text:
        return text
    out, i, raw = bytearray(), 0, text.encode('utf-8')
    hexdigits = b'0123456789abcdefABCDEF'
    while i < len(raw):
        if raw[i] == 0x25:
            pair = raw[i + 1:i + 3]
            if len(pair) != 2 or any(b not in hexdigits for b in pair):
                return None
            out.append(int(pair.decode('ascii'), 16))
            i += 3
        else:
            out.append(raw[i])
            i += 1
    try:
        return out.decode('utf-8')
    except UnicodeDecodeError:
        return None


def _position(digits):
    if not digits or len(digits) > 9 or any(c not in _ASCII_DIGITS for c in digits):
        return None
    return max(1, int(digits))


def _split_location(raw):
    pos = raw.rfind('#L')
    if pos >= 0:
        suffix = raw[pos + 2:]
        first, _, rng = suffix.partition('-')
        range_ok = True
        if rng:
            r = rng[1:] if rng.startswith('L') else rng
            l, _, c = r.partition('C')
            range_ok = _position(l) is not None and (not c or _position(c) is not None)
        l, _, c = first.partition('C')
        if range_ok and _position(l) is not None:
            if not c:
                return raw[:pos], _position(l), 0
            if _position(c) is not None:
                return raw[:pos], _position(l), _position(c)
    body = raw
    dash = raw.rfind('-')
    if dash > 0:
        r = raw[dash + 1:]
        l, _, c = r.partition(':')
        colon = raw[:dash].rfind(':')
        if (_position(l) is not None and (not c or _position(c) is not None)
                and colon >= 0 and _position(raw[colon + 1:dash]) is not None):
            body = raw[:dash]
    last = body.rfind(':')
    if last <= 1:
        return raw, 0, 0
    tail = _position(body[last + 1:])
    if tail is None:
        return raw, 0, 0
    prev = body[:last].rfind(':')
    if prev > 1 and _position(body[prev + 1:last]) is not None:
        return raw[:prev], _position(body[prev + 1:last]), tail
    return raw[:last], tail, 0


def _reserved_device_name(segment):
    stem = _ascii_upper(segment.split('.')[0].rstrip(' '))
    if stem in ('CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$'):
        return True
    return len(stem) == 4 and stem[:3] in ('COM', 'LPT') and stem[3] in _ASCII_DIGITS


def _has_extension(segment):
    if any(_ascii_upper(segment) == _ascii_upper(name) for name in _KNOWN_NAMES):
        return True
    dot = segment.rfind('.')
    ext = segment[dot + 1:]
    return (dot > 0 and 1 <= len(ext) <= 10 and all(c in _ASCII_ALNUM for c in ext)
            and not all(c in _ASCII_DIGITS for c in ext))


def python_local_target(raw: str, context: str):
    """Pure-Python mirror of `links::local_target`: `(path, line, column)` or None."""
    text = _strip(raw) if context == 'code' else raw
    if not text or len(text.encode('utf-8')) > MAX_PATH_CHARS * 4 + 64 or len(text) > MAX_PATH_CHARS + 64:
        return None
    if _control(text):
        return None
    decode = context == 'href'
    if text[:5].lower() == 'file:' and text[:5].isascii():
        rest = text[5:]
        if rest.startswith('///'):
            local = rest[3:]
        elif rest.startswith('//'):
            after = rest[2:]
            end = min((i for i in (after.find('/'), after.find('\\')) if i >= 0), default=len(after))
            if after[:end].lower() != 'localhost' or not after[:end].isascii():
                return None
            local = after[end:]
            if not local or local[0] not in '/\\':
                return None
            local = local[1:]
        elif rest.startswith('/'):
            local = rest[1:]
        else:
            return None
        text = local if _drive_prefix(local) else '/' + local
        decode = True
    if context == 'href' and '?' in text:
        return None
    path, line, column = _split_location(text)
    if context == 'href' and line == 0 and '#' in path:
        path = path[:path.find('#')]
    spaced = any(_space(c) for c in path)  # as written: `file:///C:/a%20b/x.md` is one token
    if decode:
        path = _percent_decode(path)
        if path is None or _control(path):
            return None
    if not path or len(path) > MAX_PATH_CHARS or is_remote_or_device_path(path):
        return None
    drive = _drive_prefix(path)
    if not drive and len(path) >= 2 and path[0].isascii() and path[0].isalpha() and path[1] == ':':
        return None
    posix_root = path[0] == '/'
    if path[0] in '\\~':
        return None
    absolute = drive or posix_root
    rest = path[3 if drive else 1 if posix_root else 0:]
    if ':' in rest or any(c in '<>"|?*' for c in rest):
        return None
    if spaced and (context == 'bare' or (context == 'code' and not absolute)):
        return None
    segments = rest.replace('\\', '/').split('/')
    for segment in segments:
        if not segment:
            return None
        if segment not in ('.', '..'):
            if segment.endswith(' ') or segment.endswith('.') or _space(segment[0]):
                return None
            if _reserved_device_name(segment):
                return None
    if not _has_extension(segments[-1]):
        return None
    if not absolute and len(segments) >= 2 and segments[0].find('.') > 0:
        return None
    if not absolute and len(segments) == 1 and _ascii_upper(segments[0].rsplit('.', 1)[-1]) in _WEB_SUFFIXES:
        return None
    if context == 'bare' and not absolute and len(segments) < 2 and line == 0:
        return None
    return path, line, column


def _trim_path_token(text, start, end):
    while start < end and text[start] in '([{':
        start += 1
    counts = {c: 0 for c in '()[]{}'}
    for c in text[start:end]:
        if c in counts:
            counts[c] += 1
    while end > start:
        last = text[end - 1]
        if last in '.:!?':
            end -= 1
        elif last in ')]}':
            opening = {')': '(', ']': '[', '}': '{'}[last]
            if counts[last] > counts[opening]:
                counts[last] -= 1
                end -= 1
            else:
                break
        else:
            break
    return start, end


def _bare_candidate(token):
    head = token[:8].lower()
    return (not (head.startswith('http://') or head.startswith('https://') or head.startswith('www.'))
            and ('/' in token or '\\' in token or head.startswith('file:') or _split_location(token)[1] > 0))


def _may_hold_path(text):
    return any(c in text for c in '/\\:#')


def _spaced_drive_path(text, tokens, first, fences):
    """Mirror of `links::spaced_drive_path`: `(start, end, last_token, target)` or None."""
    a, b, _ = tokens[first]
    s, e = _trim_path_token(text, a, b)
    if s >= e or not _drive_prefix(text[s:e]) or python_local_target(text[s:e], 'bare'):
        return None
    backslash = text[s + 2] == '\\'
    best, words = None, 0
    for k in range(first + 1, min(len(tokens), first + 9)):
        gap = tokens[k - 1][1]
        ks, ke, _ = tokens[k]
        if ks != gap + 1 or text[gap] != ' ' or len(text[s:ke].encode('utf-8')) > MAX_PATH_CHARS * 4 + 64:
            break
        cut = max(text.rfind('/', s, gap), text.rfind('\\', s, gap))
        if _has_extension(text[cut + 1 if cut >= 0 else s:gap]):
            break
        word = text[ks:ke]
        if word[0] in '/\\.~' or _drive_prefix(word) or (word[:5].lower() == 'file:' and word[:5].isascii()):
            break
        if '/' in word or '\\' in word:
            if ('/' if backslash else '\\') in word:
                break
            words = 0
            _, te = _trim_path_token(text, s, ke)
            if any(s < r and te > l for l, r in fences):
                break
            target = python_local_target(text[s:te], 'code')
            if target and _drive_prefix(target[0]):
                best = (s, te, k, target)
        else:
            words += 1
            if words > 2:
                break
    return best


def python_scan_paths(text: str):
    """Pure-Python mirror of `links::scan_paths`: `[(start, end, (path, line, column))]`."""
    if not _may_hold_path(text):
        return []
    fences = fenced_ranges(text)
    found = []
    line_start = 0
    while line_start <= len(text):
        line_end = text.find('\n', line_start)
        if line_end < 0:
            line_end = len(text)
        line = text[line_start:line_end]
        if _may_hold_path(line) and len(line) <= MAX_PATH_LINE_CHARS:
            tokens, token, punct = [], None, False
            for offset, ch in enumerate(line):
                index = line_start + offset
                if _space(ch) or ch in _PATH_TOKEN_SEPARATORS:
                    if token is not None:
                        tokens.append((token, index, punct))
                        token, punct = None, False
                    if not _space(ch):
                        punct = True
                elif token is None:
                    token = index
            if token is not None:
                tokens.append((token, line_end, punct))
            count, cut_drive, i = 0, False, 0
            while i < len(tokens) and count < MAX_PATHS_PER_LINE:
                a, b, punct_before = tokens[i]
                if punct_before:
                    cut_drive = False
                if len(text[a:b].encode('utf-8')) > MAX_PATH_CHARS * 4 + 64:
                    i += 1
                    continue
                spaced = _spaced_drive_path(text, tokens, i, fences)
                if spaced:
                    found.append((spaced[0], spaced[1], spaced[3]))
                    count, cut_drive, i = count + 1, False, spaced[2] + 1
                    continue
                i += 1
                s, e = _trim_path_token(text, a, b)
                if s >= e or not _bare_candidate(text[s:e]) or any(s < r and e > l for l, r in fences):
                    continue
                target = python_local_target(text[s:e], 'bare')
                if target:
                    relative = not _drive_prefix(target[0]) and not target[0].startswith('/')
                    if relative and cut_drive:
                        continue
                    found.append((s, e, target))
                    count += 1
                    cut_drive = False
                elif _drive_prefix(text[s:e]):
                    cut_drive = True
        line_start = line_end + 1
    return found


def usable_here(path: str) -> bool:
    """A POSIX root path names no drive on Windows, so it is not linked there."""
    return not (sys.platform == 'win32' and path.startswith('/'))


def local_target(raw: str, context: str):
    """`(path, line, column)` for a local file named by `raw`, or None. Rust first, same rules in Python."""
    from . import native_core
    native = native_core.local_target(raw, context)
    found = (native or None) if native is not None else python_local_target(raw, context)
    return found if found and usable_here(found[0]) else None


def recognize_paths(text: str, *, cancelled=lambda: False) -> list[ConversationLink]:
    """Local file paths written as plain text, outside fenced code."""
    if cancelled():
        return []
    from . import native_core
    native = native_core.scan_paths(text)
    if native is not None:
        spans = [(cs, ce, target) for cs, ce, _us, _ue, target in native]
    else:
        spans = python_scan_paths(text)
    return [ConversationLink(start, end, 'file', path, line, column)
            for start, end, (path, line, column) in spans if usable_here(path)]
