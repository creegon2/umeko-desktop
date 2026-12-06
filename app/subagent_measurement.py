"""Buffer time spans and count history cards in the visual hierarchy."""
from collections import deque
from functools import wraps
import json
import os
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from time import perf_counter_ns as now

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal, Slot


destination = os.getenv("UMEKO_SUBAGENT_MEASUREMENT")
events = deque()


def mark(name, value=0):
    if destination:
        events.append((now(), name, value))


def elapsed(name, start):
    end = now()
    if destination:
        events.append((end, name, end - start))


def timed(name):
    def wrap(method):
        @wraps(method)
        def measured(*args, **kwargs):
            start = now()
            try:
                return method(*args, **kwargs)
            finally:
                elapsed(name, start)
        return measured
    return wrap


class WindowProbe(QObject):
    requested = Signal(str)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.active = False
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self.sample)
        self.requested.connect(self.change_window, Qt.ConnectionType.QueuedConnection)
        self.window.frameSwapped.connect(self.frame, Qt.ConnectionType.DirectConnection)
        self.stopped = Event()
        self.replies = SimpleQueue()
        self.folder = Path(destination).parent
        self.worker = Thread(target=self.read_requests, daemon=True, name="measurement-file")
        self.worker.start()

    def frame(self):
        if self.active:
            mark("frame")

    def sample(self):
        started = now()
        visible = 0
        try:
            content = self.window.contentItem()
            stack = [(content, QRectF(0, 0, self.window.width(), self.window.height()))]
            while stack:
                item, viewport = stack.pop()
                if not item.isVisible():
                    continue
                if item.clip():
                    viewport = viewport.intersected(item.mapRectToScene(item.boundingRect()))
                    if viewport.isEmpty():
                        continue
                name = item.objectName()
                if name == "subagentGroupCard" or name.startswith("subagentCard_"):
                    bounds = viewport.intersected(item.mapRectToScene(item.boundingRect()))
                    visible += not bounds.isEmpty()
                stack.extend((child, viewport) for child in item.childItems())
            mark("visible_cards", visible)
            return visible
        finally:
            elapsed("sample", started)

    @Slot(str)
    def change_window(self, command):
        start = now()
        self.active = command == "start"
        if self.active:
            self.timer.start()
        else:
            self.timer.stop()
        count = self.sample()
        self.replies.put((command, start, now(), count))

    def read_requests(self):
        last = None
        while not self.stopped.is_set():
            for command in ("start", "end"):
                request = self.folder / (command + ".probe-request")
                if request.is_file() and command != last:
                    last = command
                    request.unlink()
                    self.requested.emit(command)
            while not self.replies.empty():
                command, started, finished, visible = self.replies.get()
                response = self.folder / (command + ".probe-response")
                temporary = response.with_suffix(".tmp")
                temporary.write_text(json.dumps([started, finished, visible]), encoding="ascii")
                temporary.replace(response)
            self.stopped.wait(.025)

    def save(self):
        self.active = False
        self.stopped.set()
        self.worker.join()
        with Path(destination).open("w", encoding="utf-8") as target:
            for row in events:
                target.write(json.dumps(row, separators=(",", ":")) + "\n")


def attach(window):
    return WindowProbe(window) if destination else None
