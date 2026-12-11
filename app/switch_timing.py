"""Optional session-switch timing, used only in the p971 diagnostic package."""

from contextlib import contextmanager
from functools import wraps
import json
import os
from threading import get_native_id
from time import perf_counter_ns


OUTPUT = os.environ.get("UMEKO_SWITCH_TIMING")


@contextmanager
def switch_stage(stage, **values):
    if not OUTPUT:
        yield
        return
    start = perf_counter_ns()
    try:
        yield
    finally:
        end = perf_counter_ns()
        try:
            with open(OUTPUT, "a", encoding="utf-8") as output:
                output.write(json.dumps({"stage": stage, "startNs": start, "endNs": end,
                                         "thread": get_native_id(), **values}) + "\n")
        except OSError:
            pass


def time_switch(stage):
    def decorate(function):
        if not OUTPUT:
            return function

        @wraps(function)
        def wrapped(*args, **kwargs):
            with switch_stage(stage):
                return function(*args, **kwargs)

        return wrapped
    return decorate
