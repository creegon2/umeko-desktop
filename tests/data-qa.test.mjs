import assert from 'node:assert/strict';
import test from 'node:test';
import {createWindowsSandboxMcp, dataQaEntry} from '../runtime/windows-sandbox-mcp.mjs';
import {sandboxCommand} from '../runtime/windows-sandbox.mjs';
import {createMcpToolName} from '../runtime/node_modules/@earendil-works/pi-mcp/dist/index.js';
import {mkdtempSync, mkdirSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

test('only the host-created definition is exempt', () => {
  const entry=dataQaEntry({launcher:'launcher',engine:'rubik.exe',workspace:'work',env:{RUBIK_CHAT_MODEL:'fake'}});
  const host={};
  const adapter=createWindowsSandboxMcp({platform:'win32',createTransport:()=>host});
  assert.equal(entry.config.timeout,300);
  assert.equal(createMcpToolName(entry.name,'ask'),'mcp__data_qa__ask');
  assert.equal(adapter.createTransport(entry),host);
  assert.notEqual(adapter.createTransport(structuredClone(entry)),host);
});

test('private state is a denied root, exports are outside it', () => {
  const root=mkdtempSync(join(tmpdir(),'qa-'));
  try {
    const workspace=join(root,'work');
    mkdirSync(workspace);
    const policy={enabled:true, elevated:true, launcher:process.execPath, home:join(root,'sandbox'),
      temp:join(root,'temp'), denyRead:join(root,'private')};
    const call=sandboxCommand({file:'cmd.exe',args:[],cwd:workspace,workspace,policy},{platform:'win32'});
    const flag=call.args.indexOf('--deny-read');
    assert.ok(flag>0);
    assert.equal(call.args[flag+1],policy.denyRead);
    assert.ok(call.args.includes('block'));
  } finally {rmSync(root,{recursive:true,force:true});}
});
import {readFileSync} from 'node:fs';
import {homedir} from 'node:os';
import {privateDataBlock, childPermissionPolicy, createToolPermissionExtension} from '../runtime/tool-permissions.mjs';

test('bridge beforeToolCall and shared subagent hook enforce identical private-root permissions', async()=>{
  const cwd=tmpdir();
  const policy={mode:'auto',language:'en',windowsSandbox:{enabled:true,denyRead:join(homedir(),'qa-private-fixture')}};
  const session={agent:{},sessionManager:{getCwd:()=>cwd}};
  // Exercise the actual wrapper without starting the desktop or the Pi CLI.
  const code=readFileSync(new URL('../runtime/bridge.mjs',import.meta.url),'utf8');
  const body=code.slice(code.indexOf('const originalBeforeToolCall ='),code.indexOf('const originalPrepareRequest ='));
  Function('session','privateDataBlock','currentToolPolicy','blockedSessions',body)(session,privateDataBlock,()=>policy,new Set());
  let hook;
  createToolPermissionExtension({getPolicy:()=>childPermissionPolicy(policy)})({on:(event,fn)=>{if(event==='tool_call')hook=fn;}});
  const file='@~/qa-private-fixture/nonexistent/data.db';
  const calls=[
    ['read',{path:file}],['read',{file_path:'~/qa-private-fixture/x'}],
    ['ls',{directory:file}],['background_job',{action:'start',cwd:file}],
    ['batch',{paths:['allowed',file]}],
    ['apply_patch',{patch:'*** Begin Patch\n*** Add File: '+file+'\n+ok\n*** End Patch'}],
    ['apply_patch',{patch:'*** Begin Patch\n*** Update File: visible\n*** Move to: '+file+'\n@@\n-old\n+new\n*** End Patch'}],
  ];
  for(const [name,args] of calls){
    assert.equal((await session.agent.beforeToolCall({toolCall:{name},args}))?.block,true,name);
    assert.equal((await hook({toolName:name,input:args},{cwd}))?.block,true,name);
  }
  for(const file of ['~/qa-private-fixture-neighbor/a','exports/file.csv']){
    assert.equal(await hook({toolName:'read',input:{path:file}},{cwd}),undefined);
  }
  policy.windowsSandbox.enabled=false;
  assert.equal(await hook({toolName:'read',input:{path:file}},{cwd}),undefined);
});
test('the Pi stdio child preserves local gateway bypass entries in both spellings', {timeout: 15000}, async t => {
  const {StdioTransport} = await import('../runtime/node_modules/@earendil-works/pi-mcp/dist/transports/stdio.js');
  const code = readFileSync(new URL('../runtime/bridge.mjs', import.meta.url), 'utf8');
  const setup = code.split('\n').filter(line => /^process\.env\.(NO_PROXY|no_proxy) =/.test(line)).join('\n');
  const env = {NO_PROXY: 'fixture.invalid'};
  Function('process', setup)({env});
  const child = new StdioTransport({
    command: process.execPath,
    args: ['-e', 'console.log(JSON.stringify({jsonrpc:"2.0",method:"ready",params:[process.env.NO_PROXY,process.env.no_proxy]}));process.stdin.resume()'],
    env,
  });
  t.after(() => child.close());
  const result = await new Promise((resolve, reject) => {
    child.onMessage(message => resolve(message.params));
    child.onError(reject);
    child.start().catch(reject);
  });
  for (const value of result) {
    for (const host of ['fixture.invalid', '127.0.0.1', 'localhost', '::1']) {
      assert.ok(value.split(',').includes(host), host);
    }
  }
});
test('a paused pair labels the partial component as paused and leaves untouched members alone', () => {
  const code = readFileSync(new URL('../app/qml/LocalCapabilitiesDialog.qml', import.meta.url), 'utf8');
  const body = code.slice(code.indexOf('function componentTransfer('), code.indexOf('function packageStatus('));
  const downloads = {progress:{}, queued:[], failed:{}, paused:['data-qa']};
  const transfer = Function('manager','ready',body + '\nreturn componentTransfer;')({downloads}, () => false);
  const engine = {id:'data-qa-engine', capability:'data-qa', partialBytes:12, source:{bytes:50}};
  assert.equal(transfer(engine).state, 'paused');
  assert.equal(transfer({...engine,id:'data-qa-bge-base-zh', partialBytes:0}), null);
  downloads.paused = [];
  assert.equal(transfer(engine).state, 'interrupted');
});
