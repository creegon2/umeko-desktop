
"""Collect allocation counts in a separate diagnostic build."""
from collections import Counter
import gc
import json
from pathlib import Path
import re
import sys
import time
import tracemalloc

from PySide6.QtCore import QTimer
from PySide6.QtQuick import QQuickItem
from shiboken6 import getCppPointer

from . import math_render, native_core, syntax_highlight
from .chat_model import ChatModel
from .transcript_index import memory_weight


TOP_LINES = 30


def allocation_location(frame):
    parts = Path(frame.filename).parts
    for package in ('app', 'umeko_provider_sdk'):
        if package in parts:
            return '/'.join(parts[parts.index(package):]), frame.lineno
    return parts[-1] if parts else '<unknown>', frame.lineno


def allocation_lines(snapshot):
    current = {}
    for stat in snapshot.statistics('lineno'):
        key = allocation_location(stat.traceback[0])
        count, size = current.get(key, (0, 0))
        current[key] = (count + stat.count, size + stat.size)
    return current


def changes(current, previous):
    rows = []
    if previous is not None:
        for key in current.keys() | previous.keys():
            count, size = current.get(key, (0, 0))
            old_count, old_size = previous.get(key, (0, 0))
            if (count, size) != (old_count, old_size):
                rows.append((key, count - old_count, size - old_size))
    return sorted(rows, key=lambda row: (-abs(row[2]), row[0]))[:TOP_LINES]


def tracebacks(snapshot, lines):
    if not lines:
        return []
    selected = {tuple(line) for line, _, size in lines if size > 0}
    if not selected:
        return []
    filters = []
    for stat in snapshot.statistics('lineno'):
        frame = stat.traceback[0]
        if allocation_location(frame) in selected:
            filters.append(tracemalloc.Filter(True, frame.filename, frame.lineno))
    if not filters:
        return []
    return [
        ([allocation_location(frame) for frame in stat.traceback], stat.count, stat.size)
        for stat in snapshot.filter_traces(filters).statistics('traceback')[:TOP_LINES]
    ]


def session_sizes(controller, *, light):
    rows = []
    for index, record in enumerate(controller._pool.records.values(), start=1):
        current = record is controller._pool.current
        body_bytes = record.body_bytes
        if not light:
            body_bytes = memory_weight((record.messages, record.history, record.tree, record.resources))
        elif record.body_dirty:
            body_bytes = None
        rows.append({
            'ordinal': index,
            'current': current,
            'loaded': record.loaded,
            'indexed_rows': record.transcript.count if record.transcript is not None else 0,
            'cached_body_bytes': record.body_bytes,
            'cached_body_dirty': record.body_dirty,
            'body_graph_bytes': body_bytes,
            'messages': len(record.messages),
            'subagents': len(record.subagents),
            'subagent_rows_graph_bytes': memory_weight(record.subagents),
        })
    return rows


def python_types():
    counts, sizes = Counter(), Counter()
    builtin_containers = (dict, list, tuple, set, frozenset)
    for value in gc.get_objects():
        cls = type(value)
        name = f'{cls.__module__}.{cls.__qualname__}'
        counts[name] += 1
        if cls in builtin_containers:
            sizes[name] += sys.getsizeof(value)
    return {
        'gc_tracked_object_counts_by_type': dict(counts.most_common()),
        'builtin_container_shallow_bytes': dict(sizes),
    }


def qt_objects(app, engine, controller):
    seen = set()
    pending = [app, engine, controller, *engine.rootObjects()]
    by_class, instances = Counter(), Counter()
    is_delegate = {}
    subagent_model = controller._subagents.model
    subagent_model_pointer = getCppPointer(subagent_model)[0]
    while pending:
        obj = pending.pop()
        pointer = getCppPointer(obj)[0]
        if pointer in seen:
            continue
        seen.add(pointer)
        meta = obj.metaObject()
        name = meta.className()
        by_class[name] += 1
        if isinstance(obj, ChatModel):
            instances['chat_models'] += 1
        if pointer == subagent_model_pointer:
            instances['subagent_models'] += 1
        if isinstance(obj, QQuickItem):
            pending.extend(obj.childItems())
            if name not in is_delegate:
                is_delegate[name] = meta.indexOfProperty('bodyReady') >= 0 and meta.indexOfProperty('bodyIncubating') >= 0
            if is_delegate[name]:
                instances['chat_row_delegates'] += 1
            if obj.objectName() == 'subagentPane':
                instances['subagent_panes'] += 1
        pending.extend(obj.children())
    return dict(by_class), {key: instances[key] for key in
                            ('chat_models', 'chat_row_delegates', 'subagent_panes', 'subagent_models')}


def presentation_cache_sizes(cache, name):
    html_bytes = 0
    seen = set()
    with cache.lock:
        for blocks, _ in cache.items.values():
            for block in blocks:
                html = block.get('html')
                if html is not None and id(html) not in seen:
                    seen.add(id(html))
                    html_bytes += sys.getsizeof(html)
        return {f'{name}_bytes': cache.weight, f'{name}_limit_bytes': cache.limit,
                f'{name}_html_bytes': html_bytes}


def disk_cache_files(cache):
    files = {}
    for name, suffix in (('db', ''), ('wal', '-wal'), ('shm', '-shm')):
        try:
            files[name] = Path(str(cache.path) + suffix).stat().st_size
        except FileNotFoundError:
            files[name] = 0
    return files


def cache_sizes(controller):
    views = controller._conversation_views
    agents = controller._subagents
    math = math_render._shared
    child = agents.model
    highlight = syntax_highlight._service
    caches = {
        'transcript_cache_bytes': controller.transcripts.cache.weight,
        **presentation_cache_sizes(views.presentation.cache, 'history_presentation'),
        'chat_prepared_graph_bytes': memory_weight(tuple(view._prepared for view in views.models.values())),
        **presentation_cache_sizes(child._presentation.cache, 'subagent_history_presentation'),
        'subagent_prepared_graph_bytes': memory_weight(child._prepared),
        'subagent_projections_graph_bytes': memory_weight(agents._projection_cache),
        'subagent_history_graph_bytes': memory_weight(agents._history_cache),
        'subagent_history_entries': len(agents._history_cache),
        'session_meta_graph_bytes': memory_weight(controller.store.data['sessionMeta']),
        'syntax_highlight_cache_bytes': highlight.weight if highlight is not None else 0,
        'syntax_highlight_cache_entries': len(highlight.cache) if highlight is not None else 0,
        'native_core_library_cache_entries': native_core._library.cache_info().currsize,
        # Rust produces a temporary HTML buffer. Python retains the decoded HTML
        # in HistoryPresentation and owns the formula caches below.
        'native_core_markdown_cache_bytes': 0,
        'native_core_latex_cache_bytes': 0,
    }
    if math is not None:
        with math.lock:
            caches['math_svg_graph_bytes'] = memory_weight(math.svgs)
            caches['math_source_graph_bytes'] = memory_weight(math.sources)
        with math.cache.lock:
            caches['math_image_bytes'] = math.cache.size
        with math.selected.lock:
            caches['math_selected_image_bytes'] = math.selected.size
        if math.disk_cache is not None:
            caches['math_disk_cache_files'] = disk_cache_files(math.disk_cache)
            caches['math_disk_cache_payload_limit_bytes'] = math.disk_cache.limit_bytes
    return caches


def start_measurements(app, engine, controller, directory, *, light=False):
    if sys.platform == 'win32':
        from . import _measurement_arenas

    previous = None

    def sample():
        nonlocal previous
        request = directory / 'request.txt'
        if not request.is_file():
            return
        data = json.loads(request.read_text(encoding='ascii'))
        request.unlink()
        label = data['label']
        if re.fullmatch(r'[A-Za-z0-9_-]{1,70}', label) is None:
            return
        started = time.perf_counter_ns()
        counts_collected = None
        trace = tracemalloc.is_tracing()
        stderr = directory / 'allocator-stderr.log'
        if data.get('force_gc') is True:
            if label != 'after-forced-gc':
                return
            counts_collected = gc.collect()
            engine.collectGarbage()
        traced = tracemalloc.get_traced_memory()[0] if trace else None
        trace_overhead = tracemalloc.get_tracemalloc_memory() if trace else None
        qv4_log_end = stderr.stat().st_size if stderr.is_file() else None
        pymalloc = _measurement_arenas.measure() if sys.platform == 'win32' else None
        if not light:
            with stderr.open('ab', buffering=0) as handle:
                handle.write(f'\nMEASUREMENT {label}\n'.encode('ascii'))
            sys._debugmallocstats()
        top_diffs, stacks = [], []
        measurement_state_bytes = memory_weight(previous) if previous else 0
        if trace:
            snapshot = tracemalloc.take_snapshot()
            current = allocation_lines(snapshot)
            top_diffs = changes(current, previous)
            if tracemalloc.get_traceback_limit() > 1:
                stacks = tracebacks(snapshot, top_diffs)
            previous = current
            del snapshot
        qobjects, instances = qt_objects(app, engine, controller)
        receipt = {
            'start_qpc_ns': started,
            'tracemalloc_current_bytes': traced,
            'tracemalloc_overhead_bytes': trace_overhead,
            'measurement_state_graph_bytes': measurement_state_bytes,
            'traceback_depth': tracemalloc.get_traceback_limit() if trace else 0,
            'pymalloc': pymalloc,
            'top_diffs': top_diffs,
            'top_growing_line_tracebacks': stacks,
            **python_types(),
            'qobjects_by_class': qobjects,
            'instances': instances,
            'qv4_log_byte_offset': qv4_log_end,
            'python_forced_collection_objects': counts_collected,
            'qml_forced_collection': counts_collected is not None,
            'pool_body_limit_bytes': controller._pool.body_limit,
            'sessions': session_sizes(controller, light=light),
            'caches': cache_sizes(controller),
        }
        receipt['end_qpc_ns'] = time.perf_counter_ns()
        pending = directory / (label + '.tmp')
        pending.write_text(json.dumps(receipt), encoding='utf-8')
        pending.replace(directory / (label + '.json'))

    timer = QTimer(app)
    timer.setInterval(250)
    timer.timeout.connect(sample)
    timer.start()
