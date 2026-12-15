"""Decorate explicit web links and local file paths in the unchanged rendered document."""
import queue
import threading

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor, QTextFormat
import shiboken6

from .conversation_links import (_PATH_TOKEN_SEPARATORS, _drive_prefix, _space, _strip, fenced_ranges, local_target,
                                 python_scan_paths, recognize_links, usable_here, web_url)

LINK_PROPERTY = QTextFormat.UserProperty + 55
_SCANNERS = threading.BoundedSemaphore(2)


def utf16_offsets(text):
    result = [0]
    for character in text:
        result.append(result[-1] + (2 if ord(character) > 0xffff else 1))
    return result


def link_info(link, source):
    return {'kind':link.kind, 'target':link.target, '_source':source}


def _file_info(found, source, context, before=''):
    path, line, column = found
    info = {'kind': 'file', 'target': path, 'line': line, 'column': column, '_source': source, '_context': context}
    if before:
        info['before'] = before
    return info


def _words_before(plain, start):
    """Up to two words joined to a relative path by single spaces: `示例 项目\\说明.md`
    may name a folder with a space. The click checks which spelling exists."""
    words = []
    while len(words) < 2 and start > 0 and plain[start - 1] == ' ':
        end = start - 1
        begin = end
        while begin > 0 and not _space(plain[begin - 1]) and plain[begin - 1] not in _PATH_TOKEN_SEPARATORS:
            begin -= 1
        word = plain[begin:end]
        cut = max(word.rfind('('), word.rfind('['), word.rfind('<'))
        if cut >= 0:
            word = word[cut + 1:]
        if not word or '/' in word or '\\' in word or ':' in word:
            break
        words.insert(0, word)
        if cut >= 0:
            break
        start = begin
    return ' '.join(words)


def _anchor_info(href, generated, previous, paths):
    """Validate an anchor again: rendered Markdown anchors and our own decorations."""
    old = previous.get(href, {}) if generated else {}
    original = old.get('_source', href) if generated else href
    if old.get('kind') == 'file' or not generated:
        context = old.get('_context', 'href')
        if paths and not web_url(original):
            found = local_target(original, context)
            return _file_info(found, original, context, old.get('before', '')) if found else {}
    target = web_url(original)
    return {'kind': 'url', 'target': target, '_source': original} if target else {}


def _code_span(text, paths):
    """An inline code span whose whole text names a local file: `(lead, tail, info)` in UTF-16 units."""
    if not paths:
        return None
    found = local_target(text, 'code')
    if not found:
        return None
    stripped = _strip(text)
    lead = text.find(stripped) if stripped else 0
    units = utf16_offsets(text)
    return units[lead], units[lead + len(stripped)], _file_info(found, text, 'code')


def _plain_paths(plain, found, occupied, cancelled):
    """`found`: `(utf16_start, utf16_end, char_start, char_end, (path, line, column))`."""
    spans = []
    for start, end, cs, ce, target in found:
        if cancelled():
            return []
        if not usable_here(target[0]) or any(start < b and end > a for a, b in occupied):
            continue
        relative = not _drive_prefix(target[0]) and not target[0].startswith('/')
        before = _words_before(plain, cs) if relative else ''
        spans.append((start, end, _file_info(target, plain[cs:ce], 'bare', before)))
    return spans


def _resolve_native_spans(plain, fragments, previous, cancelled, paths=False):
    from . import native_core
    raw_fences = native_core.fenced_ranges(plain)
    if raw_fences is None:
        return None
    fences = [(ua, ub) for _, _, ua, ub in raw_fences]
    spans, occupied = [], []
    for start, end, text, href, generated, inline in fragments:
        if cancelled():
            return []
        if any(start < b and end > a for a, b in fences):
            continue
        if href:
            info = _anchor_info(href, generated, previous, paths)
            spans.append((start, end, info))
            occupied.append((start, end))
        elif inline:
            code = _code_span(text, paths)
            if code:
                a, b, info = start + code[0], start + code[1], code[2]
                spans.append((a, b, info))
                occupied.append((a, b))
                continue
            found = native_core.scan_links(text)
            if found is None:
                return None
            for cs, ce, us, ue, implicit_https, needs_idna in found:
                if cancelled():
                    return []
                raw = text[cs:ce]
                target = web_url(raw) if needs_idna else (('https://' + raw) if implicit_https else raw)
                if not target:
                    continue
                a, b = start + us, start + ue
                spans.append((a, b, {'kind': 'url', 'target': target, '_source': raw}))
                occupied.append((a, b))
    found = native_core.scan_links(plain)
    if found is None:
        return None
    for cs, ce, us, ue, implicit_https, needs_idna in found:
        if cancelled():
            return []
        if any(us < b and ue > a for a, b in occupied):
            continue
        raw = plain[cs:ce]
        target = web_url(raw) if needs_idna else (('https://' + raw) if implicit_https else raw)
        if not target:
            continue
        spans.append((us, ue, {'kind': 'url', 'target': target, '_source': raw}))
        occupied.append((us, ue))
    if paths:
        native_paths = native_core.scan_paths(plain)
        if native_paths is None:
            return None
        found = [(us, ue, cs, ce, target) for cs, ce, us, ue, target in native_paths]
        spans.extend(_plain_paths(plain, found, occupied, cancelled))
    return spans


def resolve_spans(plain, fragments, previous, cancelled, paths=False):
    """Only plain Python values enter the scanner; no Qt object crosses threads.

    `paths` also links local files (reply text only; tool output stays web-only).
    """
    if cancelled():
        return []
    native = _resolve_native_spans(plain, fragments, previous, cancelled, paths)
    if native is not None:
        return native
    units = utf16_offsets(plain)
    fences = [(units[a], units[b]) for a,b in fenced_ranges(plain)]
    spans, occupied = [], []
    for start, end, text, href, generated, inline in fragments:
        if cancelled(): return []
        if any(start < b and end > a for a,b in fences): continue
        if href:
            info = _anchor_info(href, generated, previous, paths)
            spans.append((start, end, info));occupied.append((start,end))
        elif inline:
            code = _code_span(text, paths)
            if code:
                a, b = start+code[0], start+code[1]
                spans.append((a,b,code[2]));occupied.append((a,b))
                continue
            offsets = utf16_offsets(text)
            for link in recognize_links(text, cancelled=cancelled):
                a, b = start+offsets[link.start], start+offsets[link.end]
                spans.append((a,b,link_info(link,text[link.start:link.end])));occupied.append((a,b))
    for link in recognize_links(plain, cancelled=cancelled):
        start, end = units[link.start], units[link.end]
        if not any(start < b and end > a for a,b in occupied):
            spans.append((start,end,link_info(link,plain[link.start:link.end])));occupied.append((start,end))
    if paths:
        found = [(units[a], units[b], a, b, target) for a, b, target in python_scan_paths(plain)]
        spans.extend(_plain_paths(plain, found, occupied, cancelled))
    return spans


class TextLinks(QObject):
    changed = Signal()
    resolved = Signal(int, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._quick = self._document = None
        self._enabled, self._active, self._paths = False, True, False
        self._color = QColor('#387756')
        self._applying, self._reading = False, False
        self._links, self._generation, self._pending = {}, 0, None
        self._results = queue.SimpleQueue()
        self._lifetime = {'alive': True, 'generation': 0}
        lifetime = self._lifetime
        self.destroyed.connect(lambda: lifetime.update(alive=False))
        self._applied_generation = -1
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._poll)
        self.resolved.connect(self._deliver)

    def get_document(self): return self._quick

    def set_document(self, quick):
        if quick is self._quick: return
        if self._document is not None and shiboken6.isValid(self._document):
            self._document.contentsChanged.disconnect(self._schedule)
        self._quick = quick
        self._document = quick.textDocument() if quick else None
        self._links = {}
        if self._document is not None:
            self._document.contentsChanged.connect(self._schedule)
        self.refresh()

    document = Property(QObject, get_document, set_document, notify=changed)

    def get_enabled(self): return self._enabled
    def set_enabled(self, value):
        if value != self._enabled:
            self._enabled = value;self.refresh()
    enabled = Property(bool, get_enabled, set_enabled, notify=changed)

    def get_active(self): return self._active
    def set_active(self, value):
        if value != self._active:
            current = self._applied_generation == self._generation
            self._active = value
            if current:
                # Hiding a retained page does not change its text or links.
                # Resume without rescanning and reformatting the document.
                self.changed.emit()
            else:
                self.refresh()
    active = Property(bool, get_active, set_active, notify=changed)

    def get_paths(self): return self._paths
    def set_paths(self, value):
        if value != self._paths:
            self._paths = value;self.refresh()
    # Reply text links local files too; tool output keeps web links only.
    localPaths = Property(bool, get_paths, set_paths, notify=changed)

    def get_color(self): return self._color
    def set_color(self, value):
        if value != self._color:
            self._color = value;self.refresh()
    color = Property(QColor, get_color, set_color, notify=changed)
    pending = Property(bool, lambda self: self._reading or self._pending is not None, notify=changed)

    def _schedule(self):
        if not self._applying: self.refresh()

    @Slot(str, result='QVariantMap')
    def linkInfo(self, href):
        return self._links.get(href, {}) if self._applied_generation == self._generation else {}

    @Slot()
    def refresh(self):
        if self._applying: return
        self._generation += 1
        self._lifetime['generation'] = self._generation
        self._pending = None
        if self._document is not None and self._enabled and self._active:
            plain, fragments = self._document.toPlainText(), []
            block = self._document.begin()
            while plain and block.isValid():
                iterator = block.begin()
                while not iterator.atEnd():
                    fragment = iterator.fragment();style = fragment.charFormat()
                    fragments.append((fragment.position(), fragment.position()+fragment.length(),
                        fragment.text(), style.anchorHref(), bool(style.property(LINK_PROPERTY)),
                        style.fontFixedPitch() or style.hasProperty(QTextFormat.FontFamilies)))
                    iterator += 1
                block = block.next()
            if plain:
                self._pending = (self._generation, plain, fragments, self._links, self._paths)
                self._timer.start(0)
        self.changed.emit()

    def _poll(self):
        if not self._reading:
            self._start()
            return
        try:
            generation, spans = self._results.get_nowait()
        except queue.Empty:
            self._timer.start(16)
            return
        self.resolved.emit(generation, spans)

    def _start(self):
        if self._reading or self._pending is None: return
        generation, plain, fragments, previous, paths = self._pending
        self._pending, self._reading = None, True
        lifetime, results = self._lifetime, self._results
        def cancelled():
            return not lifetime['alive'] or lifetime['generation'] != generation
        def read():
            acquired = False
            try:
                while not cancelled():
                    acquired = _SCANNERS.acquire(timeout=.05)
                    if acquired: break
                if not acquired or cancelled():
                    result = []
                elif paths:
                    result = resolve_spans(plain, fragments, previous, cancelled, paths)
                else:
                    result = resolve_spans(plain, fragments, previous, cancelled)
            except Exception:
                result = []
            finally:
                if acquired: _SCANNERS.release()
            # QML can destroy the C++ owner while this thread is scanning.
            # Hand off only Python data; its GUI timer owns Qt delivery.
            results.put((generation, result))
        threading.Thread(target=read, daemon=True, name='conversation-links').start()
        # Poll only while a scanner is active, at the desktop frame cadence.
        self._timer.start(16)
        self.changed.emit()

    @Slot(int, object)
    def _deliver(self, generation, spans):
        self._reading = False
        if generation == self._generation and self._document is not None and shiboken6.isValid(self._document) and self._enabled and self._active:
            self._applying = True
            try:
                links, cursor = {}, QTextCursor(self._document)
                cursor.beginEditBlock()
                for start, end, info in spans:
                    style = QTextCharFormat()
                    if info:
                        href = 'umeko-conversation:' + str(len(links))
                        links[href] = info
                        style.setAnchor(True);style.setAnchorHref(href)
                        style.setProperty(LINK_PROPERTY, True)
                        style.setForeground(self._color);style.setFontUnderline(True)
                    else:
                        style.setAnchor(False);style.setAnchorHref('')
                    cursor.setPosition(start);cursor.setPosition(end, QTextCursor.KeepAnchor)
                    cursor.mergeCharFormat(style)
                self._links = links
                self._applied_generation = generation
                cursor.endEditBlock()
            finally:
                self._applying = False
        self.changed.emit()
        self._start()
