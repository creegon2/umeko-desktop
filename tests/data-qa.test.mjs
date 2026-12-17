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

import {pathToFileURL} from 'node:url';

for (const layer of ['cowork', 'ordinary']) {
  for (const spelling of ['path','home','url','whitespace']) {
    test(layer+' refuses private chatbox items: '+spelling,()=>{
      const denyRead=join(homedir(),'private fixture');
      const file=join(denyRead,'elsewhere','fixture.txt');
      const path={path:file,home:'@~/private fixture/elsewhere/fixture.txt',
        url:pathToFileURL(file).href,whitespace:'   '+file+' '}[spelling];
      const policy={windowsSandbox:{enabled:true,denyRead}};
      assert.equal(privateDataBlock(policy,'submit_to_chatbox',{items:[{path:'ok.csv'},{path}]},tmpdir())?.block,true);
    });
  }
}
for(const enabled of [true,false]) test('data import always checks the root, sandbox '+enabled,()=>{
  const denyRead=join(tmpdir(),'data-private');
  const policy={windowsSandbox:{enabled, denyRead}};
  const name='mcp__data_qa__add_data_file';
  assert.equal(privateDataBlock(policy,name,{path:join(denyRead,'other','dataset.csv')},tmpdir())?.block,true);
  assert.equal(privateDataBlock(policy,name,{path:join(tmpdir(),'exports','file.csv')},tmpdir()),undefined);
});
test('preserve both loopback exception lists',()=>{
  const code=readFileSync(new URL('../runtime/bridge.mjs',import.meta.url),'utf8');
  const setup=code.split('\n').filter(line=>/^process\.env\.(NO_PROXY|no_proxy) =/.test(line)).join('\n');
  const env={NO_PROXY:'one.invalid',no_proxy:'two.invalid'};
  Function('process',setup)({env});
  for(const key of ['NO_PROXY','no_proxy'])
    assert.deepEqual(new Set(env[key].split(',')),new Set(['one.invalid','two.invalid','127.0.0.1','localhost','::1']));
});
test('speech transfer queues a distinct data status',()=>{
  const qml=readFileSync(new URL('../app/qml/ConversationPane.qml',import.meta.url),'utf8');
  const expr=qml.match(/readonly property bool dataQueued: (.+)/)?.[1];
  assert.ok(expr);
  const state=Function('transfer','dataIds','return '+expr);
  const ids=['data-qa','data-qa-engine','data-qa-bge-base-zh'];
  for (const id of ids) assert.ok(state({active:'asr-engine',queued:[id]},ids));
  assert.equal(state({active:'asr-engine',queued:[]},ids),false);
});

test('sandbox refresh reconnects only ordinary local servers', async()=>{
  let opts;
  const adapter=createWindowsSandboxMcp({
    platform:'win32', createExtension:config=>()=>{opts=config;},
    loadConfig:()=>({servers:[]})
  });
  adapter.extension({on(){}});
  opts.loadConfig({sessionManager:{getSessionId:()=> 'one'}});
  const trusted=dataQaEntry({launcher:'test',engine:'test',workspace:tmpdir(),env:{}});
  let count=0;
  const connect=entry=>opts.acquireConnection({entry,cwd:tmpdir()},()=>({
    async reconnect(){count++;}, async close(){}
  }));
  const own=connect(trusted);
  await adapter.invalidate();
  assert.equal(count,0);
  await own.close();
  const foreign=connect(structuredClone(trusted));
  await adapter.invalidate();
  assert.equal(count,1);
  await foreign.close();
});

test('data notices remain redacted after unregister',()=>{
  const code=readFileSync(new URL('../runtime/bridge.mjs',import.meta.url),'utf8');
  const api=Function(code.slice(code.indexOf('const dataSecrets ='),code.indexOf('let mcpEntries ='))+
    'return {rememberData,safeNotice}')();
  const row=api.rememberData(dataQaEntry({env:{RUBIK_HOME:'private-dir',RUBIK_CHAT_KEY:'private-key',RUBIK_SESSION_TOKEN:'session-key'}}));
  delete row.config.env;
  assert.equal(api.safeNotice('session-key'),'••••');
  assert.match(code,/onCleanupError: .*safeNotice/);
  assert.equal(api.safeNotice('late private-key private-dir'),'late •••• ••••');
});

test('structured status takes precedence over legacy content',async()=>{
  const code=readFileSync(new URL('../runtime/bridge.mjs',import.meta.url),'utf8');
  const events=[];
  const wrap=Function('emit',code.slice(code.indexOf('function dataProgressTool('),code.indexOf('function trackMcpTools('))+
    'return dataProgressTool;')(e=>events.push(e));
  const result={content:[{type:'text',text:'这份数据已经学好了，可以开始提问。'}]};
  const file={file:'a.csv',state:'resuming',progress:2};
  const tool=wrap({name:'mcp__data_qa__data_status',execute:async()=>result});
  await tool.execute('id',{});
  assert.equal(events.pop().state,'ready');
  result.structuredContent={structuredContent:{file}};
  const reply=await tool.execute('id',{});
  assert.equal(events.pop().state,'resuming');
  assert.match(reply.content[0].text,/resuming/);
  result.structuredContent={structuredContent:{file:null,error_code:'source_not_found'}};
  await tool.execute('id',{});
  assert.equal(events.length,0);
});

import {McpClient} from '../runtime/node_modules/@earendil-works/pi-mcp/dist/client.js';

test('ask progress renews 300s idle limit and abort cancels just that request',async t=>{
  t.mock.timers.enable({apis:['setTimeout']});
  const client=new McpClient({name:'test',version:'1'});
  let receive;
  const sent=[];
  await client.connect({
    start:async()=>{},close:async()=>{},
    onMessage:fn=>{receive=fn;return ()=>{};},onError:()=>()=>{},onClose:()=>()=>{},
    async send(msg){
      sent.push(msg);
      if(msg.method==='initialize')receive({jsonrpc:'2.0',id:msg.id,result:{
        protocolVersion:msg.params.protocolVersion,capabilities:{tools:{}},serverInfo:{name:'test',version:'1'}
      }});
    }
  });
  const controller=new AbortController();
  let updates=0;
  const timeoutMs=dataQaEntry({}).config.timeout*1000;
  const pending=client.callTool('ask',{}, {timeoutMs,onProgress:()=>updates++,signal:controller.signal});
  const call=sent.at(-1);
  for(let n=1;n<=33;n++){
    t.mock.timers.tick(10000);
    receive({jsonrpc:'2.0',method:'notifications/progress',params:{progressToken:call.params._meta.progressToken,progress:n}});
  }
  assert.equal(updates,33);
  controller.abort();
  await assert.rejects(pending);
  assert.equal(sent.at(-1).method,'notifications/cancelled');
  assert.equal(sent.at(-1).params.requestId,call.id);
  const silent=client.callTool('ask',{}, {timeoutMs,onProgress:()=>{}});
  t.mock.timers.tick(timeoutMs);
  await assert.rejects(silent,/timed out/i);
  await client.close();
});
