#define Py_BUILD_CORE_MODULE
#include <Python.h>
#include "internal/pycore_interp.h"

/* Read the same arena and pool fields as CPython 3.12 obmalloc.c.
 * Its _debugmallocstats() skips this scan when tracemalloc wraps the allocator.
 * Hold the GIL and build the result only after reading the allocator state. */
static PyObject *measure(PyObject *module, PyObject *unused)
{
    PyInterpreterState *interp = PyInterpreterState_Get();
    if (PyInterpreterState_GetID(interp) != 0) {
        PyErr_SetString(PyExc_RuntimeError, "Arena measurements require the main interpreter");
        return NULL;
    }
    const struct _obmalloc_mgmt *state = &interp->obmalloc.mgmt;
    size_t arenas = 0, unused_pools = 0, used = 0, available = 0;
    for (size_t index = 0; index < state->maxarenas; ++index) {
        const struct arena_object *arena = &state->arenas[index];
        if (arena->address == 0) {
            continue;
        }
        ++arenas;
        unused_pools += arena->nfreepools;
        uintptr_t aligned = (arena->address + POOL_SIZE_MASK) & ~(uintptr_t)POOL_SIZE_MASK;
        for (uintptr_t address = aligned; address < (uintptr_t)arena->pool_address;
             address += POOL_SIZE) {
            const struct pool_header *pool = (const struct pool_header *)address;
            if (pool->ref.count == 0) {
                continue;
            }
            size_t block_size = INDEX2SIZE(pool->szidx);
            size_t blocks_per_pool = (POOL_SIZE - POOL_OVERHEAD) / block_size;
            used += pool->ref.count * block_size;
            available += (blocks_per_pool - pool->ref.count) * block_size;
        }
    }
    const size_t arena_bytes = arenas * ARENA_SIZE;
    const size_t unused_pool_bytes = unused_pools * POOL_SIZE;
    return Py_BuildValue("{s:K,s:K,s:K,s:K,s:K,s:K}",
                         "arenas", (unsigned long long)arenas,
                         "arena_bytes", (unsigned long long)arena_bytes,
                         "used_blocks", (unsigned long long)used,
                         "available_blocks", (unsigned long long)available,
                         "unused_pool_bytes", (unsigned long long)unused_pool_bytes,
                         "arena_bytes_outside_allocated_blocks", (unsigned long long)(arena_bytes - used));
}

static PyMethodDef methods[] = {
    {"measure", measure, METH_NOARGS, "Read live pymalloc arena and pool counters."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "_measurement_arenas", NULL, -1, methods
};

PyMODINIT_FUNC PyInit__measurement_arenas(void)
{
    return PyModule_Create(&module);
}
