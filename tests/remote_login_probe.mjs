import { RemoteConnection } from "../runtime/remote-transport.mjs";
import { remoteLoginEnvironment, cleanShellFlag, restoreShellFunctions, runRemoteProcess } from "../runtime/remote-process.mjs";

const connection = new RemoteConnection({ host: "ci-bash", platform: "linux" }, { assetsDir: process.argv[2] });
try {
  const started = Date.now();
  const info = await connection.waitForReady(AbortSignal.timeout(30_000));
  console.log({ shell: info.shell, home: info.userHomeDir, connectedMs: Date.now() - started });
  const rpc = connection.rpc.bind(connection);
  let captures = 0;
  connection.rpc = (method, params, options) => {
    if (method === "process/start" && params.argv[0] === "/usr/bin/timeout") captures++;
    return rpc(method, params, options);
  };
  const start = Date.now();
  const snapshots = await Promise.all(Array.from({ length: 8 }, () => remoteLoginEnvironment(connection, info)));
  const login = snapshots[0];
  if (!login) throw new Error("Shell capture failed");
  console.log({ elapsedMs: Date.now() - start, captures, same: snapshots.every(value => value === login),
    size: login.functions.length, conda: /^conda \(\)/m.test(login.functions), module: /^module \(\)/m.test(login.functions),
    path: login.env.PATH, home: login.env.HOME, bashEnv: login.env.BASH_ENV });
  const shell = "/bin/bash";
  const env = { ...login.env };
  const setup = restoreShellFunctions(shell, login, env).replace('>/dev/null 2>&1', '');
  const check = 'declare -F conda module; type conda module; conda activate ~/test-env && printf "%s\\n" "$CONDA_PREFIX"; module load probe && printf "%s\\n" "$UMEKO_MODULE_PROBE"';
  for (const [mode, command] of [["actual", setup + check], ["inline", 'set +o privileged\n' + login.functions + check]]) {
    const result = await runRemoteProcess(connection, "linux", { argv: [shell, cleanShellFlag(shell, true), command],
      env, timeoutMs: 15_000, drain: true });
    console.log({ mode, stdout: result.stdout.slice(0, 1600), stderr: result.stderr.slice(0, 1600), exitCode: result.exitCode });
  }
} finally {
  connection.close();
}
