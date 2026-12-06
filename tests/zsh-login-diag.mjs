import assert from "node:assert/strict";
import { remoteLoginEnvironment, runRemoteProcess } from "../runtime/remote-process.mjs";
import { RemoteConnection } from "../runtime/remote-transport.mjs";

const connection = new RemoteConnection({ host: "ci-zsh", platform: "linux" }, { assetsDir: process.argv[2] });
const cwd = "/home/umekozsh/work";
try {
  const info = await connection.waitForReady(AbortSignal.timeout(30_000));
  const rpc = connection.rpc.bind(connection);
  connection.rpc = async (method, params, options) => {
    if (method === "process/start") {
      const fns = Object.entries(params.env).filter(([name]) => name.startsWith("UMEKO_LOGIN_FUNCTIONS_"));
      console.log(JSON.stringify({ shell: params.argv[0], flags: params.argv[1], hasSetup: !!options?.shellSetup,
        passedFunctionBytes: fns.reduce((n, [, value]) => n + Buffer.byteLength(value), 0) }));
      if (options?.shellSetup) options = { ...options, shellSetup: options.shellSetup.replace(" >/dev/null 2>&1 || :", "") };
    }
    return rpc(method, params, options);
  };
  const captured = await remoteLoginEnvironment(connection, info);
  const raw = await runRemoteProcess(connection, "linux", {
    argv: ["/usr/bin/zsh", "-lic", "whence -w conda; builtin functions | wc -c; command -p getconf ARG_MAX; command -p head -c 300 /dev/null"],
    cwd, timeoutMs: 10_000,
  });
  console.log(JSON.stringify({ raw: raw.stdout, rawErrors: raw.stderr, captured: !!captured,
    functionBytes: Buffer.byteLength(captured?.functions ?? ""),
    condaInCapture: /(?:^|\n)conda\s*\(\)/.test(captured?.functions ?? ""),
    envKeys: Object.keys(captured?.env ?? {}).filter(name => name.startsWith("CONDA")) }));
  const result = await runRemoteProcess(connection, "linux", {
    argv: ["/bin/sh", "-c", '[[ -o aliases ]] && printf "aliases on\\n"; whence -w conda; conda activate ~/test-env && printf "%s\\n" "$CONDA_PREFIX"'],
    login: "shell", cwd, timeoutMs: 10_000,
  });
  console.log(JSON.stringify(result));
  assert.equal(result.stdout, "aliases on\nconda: function\n/home/umekozsh/test-env\n");
  assert.equal(result.stderr, "");
} finally {
  connection.close();
}
