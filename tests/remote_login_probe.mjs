import assert from "node:assert/strict";
import { createRemoteCommands } from "../runtime/remote-command.mjs";
import { RemoteConnection } from "../runtime/remote-transport.mjs";
import { remoteLoginEnvironment, runRemoteProcess } from "../runtime/remote-process.mjs";

const hang = process.argv[3] === "hang";
const nodeVersion = /^v\d+\.\d+\.\d+$/.test(process.argv[3] ?? "") ? process.argv[3] : null;
const host = hang ? "ci-noise" : "ci-bash";
const connection = new RemoteConnection({ host, platform: "linux" }, { assetsDir: process.argv[2] });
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
  assert.equal(captures, 1);
  assert.ok(snapshots.every(value => value === login));
  if (hang) {
    console.log({ host, elapsedMs: Date.now() - start, snapshotsEmpty: !login });
    assert.equal(login, null);
  } else {
    assert.ok(login);
    console.log({ host, elapsedMs: Date.now() - start, captures, same: true,
      size: login.functions.length, conda: /^conda \(\)/m.test(login.functions), module: /^module \(\)/m.test(login.functions) });
  }
  const cwd = hang ? "/home/umekonoise/work" : "/home/umekobash/work";
  let command = hang ? 'pwd; printf "clean_stdout\\n"; exit 7' :
    'set -e; conda activate ~/test-env; printf "%s\\n" "$CONDA_PREFIX"; module load probe; printf "%s\\n" "$UMEKO_MODULE_PROBE"';
  let expected = hang ? `${cwd}\nclean_stdout\n` : "/home/umekobash/test-env\nmodule_loaded\n";
  if (nodeVersion) {
    command += `; nvm use --silent ${nodeVersion}; printf "%s\\n" "$NVM_BIN"; node --version`;
    expected += `/home/umekobash/.nvm/versions/node/${nodeVersion}/bin\n${nodeVersion}\n`;
  }
  const exitCode = hang ? 7 : 0;
  const foreground = await runRemoteProcess(connection, "linux", { argv: ["/bin/bash", "-c", command],
    login: "shell", cwd, timeoutMs: 15_000, drain: true });
  console.log({ mode: "foreground", stdout: foreground.stdout, stderr: foreground.stderr, exitCode: foreground.exitCode });
  assert.equal(foreground.stdout, expected);
  assert.equal(foreground.exitCode, exitCode);
  const remote = createRemoteCommands(connection);
  let result = await remote.execute({ command, cwd, yieldMs: 1000 });
  let output = result.output;
  while (result.status === "running") {
    result = await remote.execute({ action: "read", sessionId: result.sessionId, yieldMs: 1000 });
    output += result.output;
  }
  console.log({ mode: "background", output, exitCode: result.exitCode });
  assert.equal(output, expected);
  assert.equal(result.exitCode, exitCode);
} finally {
  connection.close();
}
