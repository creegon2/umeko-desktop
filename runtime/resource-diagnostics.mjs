import { appendFileSync, existsSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { runInNewContext } from "node:vm";
import { getHeapStatistics, queryObjects, setFlagsFromString, writeHeapSnapshot } from "node:v8";

export const resourceDiagnostics = Symbol.for("umeko:resource-diagnostics");

export function startResourceDiagnostics(ModelRuntime, getParentId) {
  const destination = process.env.UMEKO_HEAP_RECEIPT;
  if (!destination) return;
  const output = `${destination}.${process.pid}`;
  const forceCollection = typeof queryObjects !== "function";
  if (forceCollection) setFlagsFromString("--expose_gc");
  const gc = forceCollection ? runInNewContext("gc") : undefined;
  const children = new Map(), managers = new Set(), captures = new Map(), observed = new Map();
  const diagnostic = {
    created({ sessionId, parentSessionId }) {
      if (parentSessionId === getParentId()) children.set(sessionId, { parentSessionId });
    },
    disposed({ sessionId }) { children.delete(sessionId); },
    observe(sessionId, session) { observed.set(sessionId, new WeakRef(session)); },
    restoring(sessionId) {
      appendFileSync(output, JSON.stringify({ at: Date.now(), event: "restore", sessionId }) + "\n");
    },
    managerCreated(directory) { managers.add(directory); },
    managerDisposed(directory) { managers.delete(directory); },
    jobDisposal(directory, details) {
      try {
        appendFileSync(`${output}.disposal.jsonl`, JSON.stringify({
          at: Date.now(), parentId: getParentId(), directory, ...details,
        }) + "\n");
      } catch { /* 继续执行作业清理。 */ }
    },
    capture(id) { captures.set(id, (captures.get(id) || 0) + 1); },
  };
  globalThis[resourceDiagnostics] = diagnostic;
  setInterval(() => {
    try {
      const parentId = getParentId();
      if (!parentId) return;
      const modelRuntimes = queryObjects?.(ModelRuntime, { format: "count" });
      gc?.();
      const reachableSessions = Object.fromEntries([...observed].map(([id, ref]) => [id, !!ref.deref()]));
      const directories = readdirSync(tmpdir(), { withFileTypes: true })
        .filter(entry => entry.isDirectory() && entry.name.startsWith("umeko-background-jobs-"))
        .map(entry => entry.name);
      appendFileSync(output, JSON.stringify({
        at: Date.now(), pid: process.pid, parentId, children: Object.fromEntries(children),
        jobManagers: managers.size, directories, captures: Object.fromEntries(captures),
        reachableSessions, modelRuntimes, heap: getHeapStatistics(),
      }) + "\n");
      const request = `${output}.request`;
      if (existsSync(request)) {
        rmSync(request);
        writeHeapSnapshot(`${output}.${Date.now()}.heapsnapshot`);
      }
    } catch (error) {
      appendFileSync(output, JSON.stringify({ at: Date.now(), error: error.message }) + "\n");
    }
  }, 10_000).unref();
}
