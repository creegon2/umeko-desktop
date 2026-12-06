"""Record rendering timings and sizes without retaining conversation text."""

import atexit
from contextvars import ContextVar
import csv
from functools import wraps
import os
from queue import Empty, SimpleQueue
from threading import Thread, get_native_id
from time import perf_counter

from PySide6.QtCore import QObject, Property, Slot
from PySide6.QtQuick import QQuickTextDocument


enabled = bool(os.environ.get("UMEKO_STREAM_TIMINGS"))
origin = ContextVar("stream_origin", default="parent")
scope = ContextVar("stream_scope", default="")
rows = SimpleQueue()
fields = ("step", "tid", "size", "count", "start", "end", "origin", "scope", "input",
          "rebuilt", "signals", "dirty_from", "projection_start", "visible_rows", "partial",
          "fragment_count", "message_index", "block_index", "document_blocks")


def write_rows():
    with open(os.environ["UMEKO_STREAM_TIMINGS"], "w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(fields)
        batch = []
        deadline = perf_counter() + 0.5
        while True:
            try:
                row = rows.get(timeout=max(0, deadline - perf_counter()))
            except Empty:
                row = False
            if row is None:
                writer.writerows(batch)
                return
            if row:
                batch.append(row)
            if perf_counter() >= deadline:
                writer.writerows(batch)
                output.flush()
                batch.clear()
                deadline = perf_counter() + 0.5


if enabled:
    worker = Thread(target=write_rows, name="stream-timing-writer", daemon=True)
    worker.start()

    @atexit.register
    def finish_writer():
        rows.put(None)
        worker.join()


def record(step, start, size, count=0, *, end=None, source=None, assigned="-", rebuilt=-1,
           signals=-1, dirty=-1, projected=-1, visible=-1, partial=-1, fragments=-1,
           message=-1, block=-1, document_blocks=-1):
    if enabled:
        rows.put((step, get_native_id(), size, count, start, perf_counter() if end is None else end,
                  source or origin.get(), scope.get() or "-", assigned, rebuilt, signals, dirty,
                  projected, visible, partial, fragments, message, block, document_blocks))


def tail_size(messages):
    return len(messages[-1].get("text") or "") if messages else 0


def conversation(function):
    if not enabled:
        return function

    @wraps(function)
    def measured(self, messages):
        owner = self.parent()
        source = "subagent" if type(owner).__name__ == "Subagents" else "other"
        token = origin.set(source)
        start = perf_counter()
        try:
            return function(self, messages)
        finally:
            record("ConversationState.update", start, tail_size(messages), len(messages))
            origin.reset(token)

    return measured


def document_size(document):
    return (document.characterCount() - 1, document.blockCount()) if document is not None else (-1, -1)


def timed(step, dimensions):
    def decorate(function):
        if not enabled:
            return function

        @wraps(function)
        def measured(*args, **kwargs):
            size, count = dimensions(*args, **kwargs)
            mark = scope.set("link_delivery") if step == "TextLinks._deliver" else None
            start = perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                record(step, start, size, count)
                if mark is not None:
                    scope.reset(mark)

        return measured

    return decorate


class QmlStreamTiming(QObject):
    active = Property(bool, lambda self: enabled, constant=True)

    @Slot(result=float)
    def start(self):
        return perf_counter()

    @Slot(str, int, int, float)
    def finish(self, step, size, count, start):
        record(step, start, size, count)

    @Slot(QObject, str, str, int, int, bool, str)
    def assign(self, editor, value, kind, message, block, same, source):
        quick = editor.property("textDocument")
        document = quick.textDocument() if isinstance(quick, QQuickTextDocument) else None
        size = len(value.encode("utf-16-le", errors="surrogatepass")) // 2
        count = 0
        rebuilt = False
        if document is not None:
            old_length = document.characterCount() - 1

            def changed(position, removed, added):
                nonlocal count, rebuilt
                count += 1
                rebuilt |= old_length > 0 and position == 0 and removed >= old_length and added == 0

            document.contentsChange.connect(changed)
        start = perf_counter()
        try:
            editor.setProperty("text", value)
        finally:
            end = perf_counter()
            if document is not None:
                document.contentsChange.disconnect(changed)
            record(kind, start, size, end=end, source=source,
                   assigned="same_input" if same else "changed_input", rebuilt=int(rebuilt),
                   signals=count, message=message, block=block,
                   document_blocks=document.blockCount() if document is not None else -1)


def attach_smoke(engine, qml_root):
    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtQml import QQmlComponent

    component = QQmlComponent(engine, QUrl.fromLocalFile(str(qml_root / "MessageBody.qml")))
    fixture = component.create()
    if fixture is None:
        raise RuntimeError("The timing fixture could not be loaded")
    fixture.setParent(engine)
    fixture.setProperty("width", 480)
    first = "# Public sample\n\nA paragraph with www.example.org.\n\n$$x^2$$\n\n```python\nprint(2)\n```\n\nTail"
    fixture.setProperty("text", first)
    QTimer.singleShot(100, lambda: fixture.setProperty("text", first + " grows."))
    QTimer.singleShot(300, lambda: fixture.setProperty("text", first + " grows again."))
