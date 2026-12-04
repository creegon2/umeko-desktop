"""Record timestamped measurements without retaining conversation data."""
from collections import deque
import json
import os
from pathlib import Path
from time import perf_counter_ns

from PySide6.QtCore import QTimer, Qt
from PySide6.QtQuick import QQuickItem


destination = os.getenv("UMEKO_SUBAGENT_MEASUREMENT")
events = deque()
avatars_running = False


def mark(name):
    if destination:
        events.append((perf_counter_ns(), name, 0))


def elapsed(name, start):
    if destination:
        end = perf_counter_ns()
        events.append((end, name, end - start))


def attach(window, subagents):
    if not destination:
        return

    def frame():
        if avatars_running:
            mark("frame")

    def sample():
        global avatars_running
        avatars_running = bool(subagents.controller._view.subagents_active)
        visible = 0
        for card in window.findChildren(QQuickItem, "subagentCardsProbe"):
            if not card.isVisible() or card.width() <= 0 or card.height() <= 0:
                continue
            bounds = card.mapRectToScene(card.boundingRect())
            parent = card.parentItem()
            while parent is not None:
                if parent.clip():
                    bounds = bounds.intersected(parent.mapRectToScene(parent.boundingRect()))
                parent = parent.parentItem()
            visible += not bounds.isEmpty()
        events.append((perf_counter_ns(), "visible_cards", visible))
        save()

    window.frameSwapped.connect(frame, Qt.ConnectionType.DirectConnection)
    timer = QTimer(window)
    timer.setInterval(1000)
    timer.timeout.connect(sample)
    timer.start()


def save():
    if destination and events:
        batch = [events.popleft() for _ in range(len(events))]
        payload = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in batch)
        with Path(destination).open("a", encoding="utf-8") as output:
            output.write(payload)
