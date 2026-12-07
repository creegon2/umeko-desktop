import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { chmod, copyFile, mkdtemp, mkdir, readdir, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { delimiter, dirname, join, win32 } from "node:path";
import { test } from "node:test";
import { cleanupSessionResources, registerSessionResourceCleanup } from "../runtime/node_modules/@earendil-works/pi-ai/dist/index.js";
import * as shellSnapshot from "../runtime/shell-snapshot.mjs";

const { createShellSnapshots, parseCapturedEnvironment, preferRealExecutables } = shellSnapshot;
const windows = process.platform === "win32";
const gitBash = windows && (process.env.UMEKO_TEST_GIT_BASH || join(process.env.ProgramFiles, "Git", "bin", "bash.exe"));
// Git for Windows has bin\bash.exe and usr\bin\bash.exe under the same root.
const gitRoot = gitBash && (/[\\/]usr[\\/]bin[\\/][^\\/]+$/i.test(gitBash)
  ? dirname(dirname(dirname(gitBash)))
  : dirname(dirname(gitBash)));
const execute = (file, args, options) => execFileSync(file, args, {
  encoding: "utf8", windowsHide: true, timeout: 10_000, ...options,
});

test("a shell snapshot reads exported values and does not retain secrets or mutable shell state", () => {
  const output = "profile banner\n\0UMEKO_SHELL_ENV\0PATH=a\0VALUE=one=two\nthree\0TEST_API_KEY=secret\0PWD=old\0PI_SESSION_ID=other\0";
  assert.deepEqual({ ...parseCapturedEnvironment(output) }, { PATH: "a", VALUE: "one=two\nthree" });
  assert.throws(() => parseCapturedEnvironment("failure"), /Missing shell environment/);
});

test("a Windows Git Bash capture keeps the uppercase temp values in either export order", () => {
  const capture = items => parseCapturedEnvironment("\0UMEKO_SHELL_ENV\0" + items.map(item => item + "\0").join(""), true);
  for (const items of [
    ["tmp=C:\\lower", "TMP=C:\\upper", "temp=C:\\lower", "TEMP=C:\\upper"],
    ["TMP=C:\\upper", "tmp=C:\\lower", "TEMP=C:\\upper", "temp=C:\\lower"],
  ]) {
    const captured = capture(items);
    assert.equal(captured.TMP, "C:\\upper");
    assert.equal(captured.TEMP, "C:\\upper");
    assert.deepEqual(Object.keys(captured).filter(key => /^(TMP|TEMP)$/i.test(key)).sort(), ["TEMP", "TMP"]);
  }
});

test("the Windows Bash capture quotes paths, prefers uppercase temp keys, and preserves other values", async t => {
  const cwd = await mkdtemp(join(tmpdir(), "umeko-shell-capture-"));
  t.after(() => rm(cwd, { recursive: true, force: true }));
  const fake = join(cwd, "cygpath");
  await writeFile(fake, [
    "#!/bin/bash",
    '[[ "$#" == 3 && "$2" == "--" ]] || exit 2',
    'case "$3" in',
    '  /unchanged/failure) printf "discarded"; exit 1 ;;',
    '  /unchanged/empty) exit 0 ;;',
    'esac',
    'printf "%s:%s" "$1" "$3"',
  ].join("\n"));
  await chmod(fake, 0o755);
  const profile = [
    'export TMP="/kept path/中文" tmp="/other temp" TEMP="/kept temp" temp="/other value"',
    'export HOME="/home with spaces" SHELL="/usr/bin/bash" LD_LIBRARY_PATH="/first:/second path" ORIGINAL_PATH="/original path:/usr/bin"',
    'export SERVICE_ROUTE="/v1" TZ="Asia/Shanghai"',
    'unset TMPDIR',
  ].join("\n") + "\n";
  const script = shellSnapshot.bashCaptureScript(true).replaceAll("/usr/bin/cygpath", "./cygpath");
  const env = { ...process.env };
  delete env.BASH_ENV;
  const capture = prefix => parseCapturedEnvironment(execute(gitBash || "/bin/bash",
    ["--noprofile", "--norc", "-c", profile + prefix + script], { cwd, env }), true);
  const captured = capture("");
  assert.equal(captured.TMP, "-w:/kept path/中文");
  assert.equal(captured.TEMP, "-w:/kept temp");
  assert.deepEqual(Object.keys(captured).filter(key => /^(TMP|TEMP)$/i.test(key)).sort(), ["TEMP", "TMP"]);
  assert.equal(captured.TMPDIR, undefined);
  assert.equal(captured.HOME, "-w:/home with spaces");
  assert.equal(captured.SHELL, "-w:/usr/bin/bash");
  assert.equal(captured.LD_LIBRARY_PATH, "-wp:/first:/second path");
  assert.equal(captured.ORIGINAL_PATH, "-wp:/original path:/usr/bin");
  assert.match(captured.PATH, /^-wp:/);
  assert.equal(captured.SERVICE_ROUTE, "/v1");
  assert.equal(captured.TZ, "Asia/Shanghai");
  assert.equal(capture("export -n PATH\n").PATH, captured.PATH);
  assert.equal(capture('export TMPDIR="-n dash/temp"\n').TMPDIR, "-w:-n dash/temp");

  const fallback = capture('export TMP="/unchanged/failure" TEMP="/unchanged/empty" TMPDIR=""\n');
  assert.equal(fallback.TMP, "/unchanged/failure");
  assert.equal(fallback.TEMP, "/unchanged/empty");
  assert.equal(fallback.TMPDIR, "");
  await rm(fake);
  const missing = capture("");
  assert.equal(missing.TMP, "/kept path/中文");
  assert.equal(missing.TEMP, "/kept temp");
  assert.equal(missing.TMPDIR, undefined);
});

test("Windows Git Bash can use /tmp after replaying its login snapshot", { skip: !windows }, async t => {
  const cwd = await mkdtemp(join(tmpdir(), "umeko-shell-git-bash-"));
  t.after(() => rm(cwd, { recursive: true, force: true }));
  const dir = join(cwd, "临时 folder");
  await mkdir(dir);
  // The MSYS mount table is shared by processes using the same runtime installation.
  const source = join(gitRoot, "usr", "bin");
  const bin = join(cwd, "git", "usr", "bin");
  const etc = join(cwd, "git", "etc");
  await mkdir(bin, { recursive: true });
  await mkdir(etc);
  const runtimeFiles = (await readdir(source)).filter(name => /^msys-.*\.dll$/i.test(name));
  await Promise.all([...runtimeFiles, "bash.exe", "env.exe", "cygpath.exe", "ls.exe"]
    .map(name => copyFile(join(source, name), join(bin, name))));
  await copyFile(join(gitRoot, "etc", "fstab"), join(etc, "fstab"));
  await writeFile(join(etc, "profile"), 'export HOME="$(/usr/bin/cygpath -u "$UMEKO_TEST_HOME")" PATH="/usr/bin:$PATH"\n');
  const bash = join(bin, "bash.exe");
  const inherited = /^(HOME|USERPROFILE|BASH_ENV|ENV|TMP|TEMP|TMPDIR)$/i;
  const withoutInherited = values => Object.fromEntries(Object.entries(values).filter(([key]) => !inherited.test(key)));
  const env = withoutInherited(process.env);
  // MSYS mounts /tmp at the Windows temporary directory named by TMP and TEMP.
  Object.assign(env, { HOME: cwd, USERPROFILE: cwd, UMEKO_TEST_HOME: cwd, TMP: dir, TEMP: dir });
  // As in the Git for Windows profile, the Windows paths move to lowercase names and TMP and TEMP become /tmp.
  await writeFile(join(cwd, ".bash_profile"), [
    'export tmp="$(cygpath -w "$TMP")" temp="$(cygpath -w "$TEMP")"',
    'export TMP="/tmp" TEMP="/tmp"',
    'export UMEKO_SNAPSHOT_PROBE=ok',
    'unset TMPDIR',
  ].join("\n") + "\n");
  const snapshots = createShellSnapshots({
    getShellConfig: () => ({ shell: bash }),
    getPowerShellConfig: () => null,
    prepareCapture: command => ({ ...command, env: { ...withoutInherited(command.env), ...env } }),
    cwd,
  });
  assert.equal((await snapshots.refresh("git-bash")).bash, "captured");
  const replay = await snapshots.environment("bash", "git-bash");
  assert.equal(replay.UMEKO_SNAPSHOT_PROBE, "ok");
  const output = execute(bash, ["--noprofile", "--norc", "-c", "ls -ld /tmp >/dev/null && cygpath -w /tmp"],
    { cwd, env: replay, stdio: ["ignore", "pipe", "pipe"] });
  assert.equal(win32.normalize(output.trim()), win32.normalize(dir));
});

test("a session falls back to its own inherited environment, refreshes, and retains bundled tools", async () => {
  const snapshots = createShellSnapshots({ getShellConfig: () => null, getPowerShellConfig: () => null, bundledBin: "bundled-tools" });
  const key = "UMEKO_SNAPSHOT_TEST_VALUE";
  try {
    process.env[key] = "first";
    const original = await snapshots.environment("bash", "first", { PI_SESSION_ID: "first" });
    assert.equal(original[key], "first");
    assert.equal(original.PI_SESSION_ID, "first");
    assert.equal(Object.entries(original).find(([name]) => name.toUpperCase() === "PATH")[1].split(delimiter)[0], "bundled-tools");
    process.env[key] = "second";
    assert.equal((await snapshots.environment("bash", "first"))[key], "first");
    assert.equal((await snapshots.environment("bash", "second"))[key], "second");
    assert.equal((await snapshots.refresh("first")).bash, "inherited");
    assert.equal((await snapshots.environment("bash", "first"))[key], "second");
  } finally {
    delete process.env[key];
  }
});

test("Windows PATH puts a real executable before a conflicting Store alias", { skip: process.platform !== "win32" }, async () => {
  const root = await mkdtemp(join(tmpdir(), "umeko-shell-path-"));
  const aliases = join(root, "Microsoft", "WindowsApps");
  const real = join(root, "Python");
  try {
    await mkdir(aliases, { recursive: true });
    await mkdir(real);
    await writeFile(join(aliases, "python.exe"), "");
    assert.deepEqual(preferRealExecutables([aliases, real]), [aliases, real]);
    await writeFile(join(real, "python.exe"), "installed");
    assert.deepEqual(preferRealExecutables([aliases, real]), [real, aliases]);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test("child commands reuse the parent capture across refresh and invalidation", async t => {
  const paths = [];
  const snapshots = createShellSnapshots({
    getShellConfig: path => { paths.push(path); return null; },
    getPowerShellConfig: () => null,
    registerCleanup: cleanup => t.after(registerSessionResourceCleanup(cleanup)),
  });
  const key = "UMEKO_CHILD_SNAPSHOT_TEST_VALUE";
  try {
    process.env[key] = "original";
    snapshots.begin("parent", "parent-shell");
    for (const id of ["first", "second"]) snapshots.linkChild(id, "parent");
    process.env[key] = "new";
    const childEnv = await snapshots.environment("bash", "first", { PI_SESSION_ID: "first" }, "child-shell");
    assert.equal(childEnv[key], "original");
    assert.equal(childEnv.PI_SESSION_ID, "first");
    assert.deepEqual(paths, ["parent-shell"]);
    await snapshots.refresh("parent");
    assert.equal((await snapshots.environment("bash", "second"))[key], "new");
    snapshots.invalidate();
    process.env[key] = "changed";
    await Promise.all([
      snapshots.environment("bash", "first", null, "child-shell"),
      snapshots.environment("bash", "second", null, "another-shell"),
    ]);
    assert.deepEqual(paths, ["parent-shell", "parent-shell", "parent-shell"]);
    cleanupSessionResources("first");
    assert.equal(snapshots.shellPath("first"), undefined);
    assert.equal(snapshots.shellPath("second"), "parent-shell");
    assert.equal((await snapshots.environment("bash", "parent"))[key], "changed");
  } finally {
    delete process.env[key];
  }
});

test("the runtime's bundled Node directory is only a shell fallback", async () => {
  const pathKey = Object.keys(process.env).find(key => key.toUpperCase() === "PATH") || "PATH";
  const original = process.env[pathKey];
  const nodeDir = join(tmpdir(), "bundled-node");
  const real = join(tmpdir(), "user-node");
  const snapshots = createShellSnapshots({ getShellConfig: () => null, getPowerShellConfig: () => null, bundledNodeDir: nodeDir });
  try {
    process.env[pathKey] = [nodeDir, real].join(delimiter);
    const environment = await snapshots.environment("bash", "session");
    assert.equal(environment[pathKey], [real, nodeDir].join(delimiter));
  } finally {
    process.env[pathKey] = original;
  }
});
