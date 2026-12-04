"""Collect opt-in allocation counts and sizes without recording application data."""
from collections import Counter
import gc
import json
from pathlib import Path
import re
import sys
import time
import tracemalloc

from PySide6.QtCore import QObject, QTimer

from .transcript_index import memory_weight


def allocation_location(frame):
    parts = Path(frame.filename).parts
    if 'app' in parts:
        return '/'.join(parts[parts.index('app'):]), frame.lineno
    return parts[-1] if parts else '<unknown>', frame.lineno


def allocation_lines(snapshot):
    current = {}
    for stat in snapshot.statistics('lineno'):
        key = allocation_location(stat.traceback[0])
        count, size = current.get(key, (0, 0))
        current[key] = (count + stat.count, size + stat.size)
    return current


def sessions(controller):
    pool = controller._pool
    projections = controller._subagents._projection_cache
    session_meta = controller.store.data['sessionMeta']
    rows = []
    for index, record in enumerate(pool.records.values(), start=1):
        current = record is pool.current
        rows.append({
            'ordinal': index,
            'current': current,
            'loaded': record.loaded,
            'indexed_rows': record.transcript.count if record.transcript is not None else 0,
            'cached_body_bytes': record.body_bytes,
            'cached_body_dirty': record.body_dirty,
            'body_bytes_at_sample': memory_weight((record.messages, record.history, record.tree, record.resources)),
            'messages': len(record.messages),
            'messages_bytes': memory_weight(record.messages),
            'history_bytes': memory_weight(record.history),
            'tree_bytes': memory_weight(record.tree),
            'resources_bytes': memory_weight(record.resources),
            'subagents': len(record.subagents),
            'subagent_rows_bytes': memory_weight(record.subagents),
            'subagent_projection_bytes': memory_weight(projections[record.key]) if record.key in projections else 0,
            'session_meta_bytes': memory_weight(session_meta[record.id]) if record.id in session_meta else 0,
            'render_cache_bytes': memory_weight(controller._chat_model._prepared) if record is controller._view else None,
            'render_model_bytes': controller._chat_model.retainedBytes() if record is controller._view else None,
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
        'gc_tracked_object_counts_by_type': dict(counts.most_common(50)),
        'builtin_container_shallow_bytes': dict(sizes),
    }


def start_measurements(app, engine, controller, directory):
    pool = controller._pool
    original_trim = pool.trim_bodies
    trim_calls = 0
    previous = {}

    def count_trim():
        nonlocal trim_calls
        trim_calls += 1
        return original_trim()

    pool.trim_bodies = count_trim

    def sample():
        nonlocal previous
        request = directory / 'request.txt'
        if not request.is_file():
            return
        label = request.read_text(encoding='ascii').strip()
        request.unlink()
        if re.fullmatch(r'[A-Za-z0-9_-]{1,70}', label) is None:
            return
        started = time.perf_counter_ns()
        traced = tracemalloc.get_traced_memory()
        trace_overhead = tracemalloc.get_tracemalloc_memory()
        lines, deltas, stacks = [], [], []
        if tracemalloc.is_tracing():
            snapshot = tracemalloc.take_snapshot()
            now = allocation_lines(snapshot)
            lines = [(key, *value) for key, value in sorted(now.items(), key=lambda row: -row[1][1])[:50]]
            if tracemalloc.get_traceback_limit() > 1:
                stacks = [([allocation_location(frame) for frame in stat.traceback], stat.count, stat.size)
                          for stat in snapshot.statistics('traceback')[:30]]
            if previous:
                for key in now.keys() | previous.keys():
                    count, size = now.get(key, (0, 0))
                    old_count, old_size = previous.get(key, (0, 0))
                    deltas.append((key, count - old_count, size - old_size))
                deltas.sort(key=lambda row: -abs(row[2]))
                deltas = deltas[:50]
            previous = now
        with (directory / 'allocator-stderr.log').open('ab', buffering=0) as handle:
            handle.write(f'\nMEASUREMENT {label}\n'.encode('ascii'))
        sys._debugmallocstats()
        engine.collectGarbage()
        counts = Counter()
        for root in engine.rootObjects():
            counts[root.metaObject().className()] += 1
            counts.update(obj.metaObject().className() for obj in root.findChildren(QObject))
        agents = controller._subagents
        gateway = controller.gateway
        diagnostics = gateway.diagnostics
        with diagnostics.lock:
            latest_bytes = memory_weight(diagnostics.latest)
            providers = len(diagnostics.latest)
        receipt = {
            'start_qpc_ns': started,
            'end_qpc_ns': time.perf_counter_ns(),
            'tracemalloc_current_bytes': traced[0],
            'tracemalloc_overhead_bytes': trace_overhead,
            'top_lines': lines,
            'top_diffs': deltas,
            'top_tracebacks': stacks,
            **python_types(),
            'qobjects_by_class_after_collection': dict(counts),
            'pool_body_limit_bytes': pool.body_limit,
            'pool_trim_calls_since_ready': trim_calls,
            'sessions': sessions(controller),
            'transcript_cache_bytes': controller.transcripts.cache.weight,
            'subagent_projections_bytes': memory_weight(agents._projection_cache),
            'subagent_history_cache_bytes': memory_weight(agents._history_cache),
            'session_meta_bytes': memory_weight(controller.store.data['sessionMeta']),
            'diagnostic_provider_count': providers,
            'diagnostic_latest_bytes': latest_bytes,
        }
        pending = directory / (label + '.tmp')
        pending.write_text(json.dumps(receipt), encoding='utf-8')
        pending.replace(directory / (label + '.json'))

    timer = QTimer(app)
    timer.setInterval(250)
    timer.timeout.connect(sample)
    timer.start()
