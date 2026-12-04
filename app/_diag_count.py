"""Observation helpers used only by the diagnostics counting package."""
import atexit
from collections import deque
import copy
import functools
import json
import os
import sys
import threading
import time

from PySide6.QtCore import Qt


_path = os.environ.get("UMEKO_DIAG_COUNT_OUTPUT")
_pending = deque()
_stop = threading.Event()
_local = threading.local()


def event(kind, provider=None, report=None, **extra):
    if not _path:
        return
    current = threading.current_thread()
    _pending.append({
        "ns": time.perf_counter_ns(),
        "event": kind,
        "thread": current.name,
        "main": current is threading.main_thread(),
        "tid": threading.get_native_id(),
        "provider": provider,
        "report": report,
        **extra,
    })


def _writer():
    with open(_path, "a", encoding="utf-8") as stream:
        while True:
            while _pending:
                stream.write(json.dumps(_pending.popleft(), ensure_ascii=False) + "\n")
            stream.flush()
            if _stop.wait(0.2):
                while _pending:
                    stream.write(json.dumps(_pending.popleft(), ensure_ascii=False) + "\n")
                return


if _path:
    _worker = threading.Thread(target=_writer, name="diag-count-receipt", daemon=True)
    _worker.start()

    @atexit.register
    def _close():
        _stop.set()
        _worker.join()


def _controller_changed():
    # This direct observer executes in the thread actually emitting changed.
    # The original PySide connection and downstream QML delivery remain intact.
    frame = sys._getframe(1)
    stack = []
    while frame and len(stack) < 6:
        stack.append(f"{os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno}:{frame.f_code.co_name}")
        frame = frame.f_back
    event("controllerChanged", stack=stack)


def observe(controller):
    if _path:
        controller.changed.connect(_controller_changed, Qt.ConnectionType.DirectConnection)


def _begin():
    return time.perf_counter_ns(), time.thread_time_ns()


def _end(kind, name, started):
    elapsed, cpu = _begin()
    event(kind, name=name, begin_ns=started[0],
          elapsed_ns=elapsed - started[0], cpu_ns=cpu - started[1])


def getter(name):
    def decorate(function):
        if not _path:
            return function

        @functools.wraps(function)
        def measured(self):
            if name == "config" and not getattr(self, "_diag_count_settings_logged", False):
                self._diag_count_settings_logged = True
                data = {key: value for key, value in self.store.data.items() if key != "sessionMeta"}
                providers = data["providers"]
                event("settings", size=len(json.dumps(data, ensure_ascii=False).encode("utf-8")),
                      providers=len(providers), models=sum(len(item["models"]) for item in providers))
            previous = getattr(_local, "getter", None)
            _local.getter = name
            started = _begin()
            try:
                return function(self)
            finally:
                _end("getter", name, started)
                _local.getter = previous
        return measured
    return decorate


def deepcopy(value):
    if not _path:
        return copy.deepcopy(value)
    started = _begin()
    try:
        return copy.deepcopy(value)
    finally:
        _end("deepcopy", getattr(_local, "getter", None), started)
