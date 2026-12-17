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

import {createUmekoControl} from '../runtime/umeko-control.mjs';

test('a direct or batched data download needs an interactive, non-plugin confirmation',async()=>{
  for (const id of ['data-qa','data-qa-engine','data-qa-bge-base-zh']) {
    const request={operation:'localCapabilities.download',arguments:{id}};
    for (const call of [request,{operation:'batch',arguments:{operations:[request]}}]) {
      for(const [pluginSession,hasUI,allow] of [[true,true,true],[false,false,true],[false,true,false],[false,true,true]]) {
        let buttons=0,sent=0,tool;
        const ctl=createUmekoControl({emit:event=>{
          sent++;
          queueMicrotask(()=>ctl.response({id:event.id,result:{ok:true}}));
        }});
        ctl.extension({registerTool:t=>{if(t.name==='umeko_desktop')tool=t;},registerCommand(){},getActiveTools:()=>[]},{pluginSession});
        const result=await tool.execute('id',call,new AbortController().signal,undefined,
          {hasUI,ui:{confirm:async()=>{buttons++;return allow;}}});
        assert.equal(buttons,Number(!pluginSession && hasUI));
        assert.equal(sent,Number(!pluginSession && hasUI && allow));
        assert.equal(!!result.isError,pluginSession || !hasUI || !allow);
      }
    }
  }
});

test('dataQa.enable cannot serialize private host fields', async()=>{
  const ctl=createUmekoControl({emit:()=>assert.fail('generic channel')});
  let tool;
  ctl.extension({registerTool:t=>{if(t.name==='umeko_desktop')tool=t;},registerCommand(){},getActiveTools:()=>[]},
    {enableDataQa:async()=>({ok:true,status:'ready',tools:[],descriptor:{RUBIK_CHAT_KEY:'canary'},RUBIK_HOME:'private'})});
  const result=await tool.execute('test',{operation:'dataQa.enable'},new AbortController().signal,undefined,{});
  assert.deepEqual(JSON.parse(result.content[0].text),{ok:true,status:'ready',tools:[]});
});

test('session-owned registration survives refresh, fails closed on mismatch and rolls back a cancelled handshake',async()=>{
  const code=readFileSync(new URL('../runtime/bridge.mjs',import.meta.url),'utf8');
  const source=code.slice(code.indexOf('const dataRegistrations ='),code.indexOf('function preparedMcpServer('));
  const expose=code.slice(code.indexOf('function exposeNativeTools('),code.indexOf('function outputContinuationExtension('));
  const events=[];
  const session={sessionManager:{getSessionId:()=> 'a'},extensionRunner:{getCommand:()=>true},
    getAllTools:()=>[{name:'read'},...state.dataNames.map(name=>({name}))],
    setActiveToolsByName:names=>{active=names;}};
  let active=['read'],marker;
  const pi={getActiveTools:()=>active,setActiveTools:names=>{active=names;},
    registerMcpServer:(name,config)=>{marker={name,scope:'extension',source:'<inline:data-qa>',config};},
    unregisterMcpServer:()=>{active=['read'];}};
  const state=Function('createMcpToolName','runtime','dataQaEntry','emit',`
    const config={cowork:{}},sideWorker=false,desktopBlockedTools=()=>[],blockedToolNames=()=>[],
    inactiveCoworkDelegation=()=>[],coworkToolNames=()=>['read'],ANALYZE_IMAGE='image',
    mcpEntries=[],mcpTools=new Map(),toolSelection=()=>true;
    ${code.slice(code.indexOf('const dataSecrets ='),code.indexOf('let mcpEntries ='))}
    ${code.slice(code.indexOf('function dataProgressTool('),code.indexOf('async function prepareCoworkCommand('))}
    ${source}
    ${expose}
    return {trackMcpTools,dataOwners,dataRequests,enableDataQa,dataRegistrations,resolveDesktopEntry,exposeNativeTools,resetDataRegistration,dataNames};
  `)(createMcpToolName,{session},dataQaEntry,e=>events.push(e));
  state.dataOwners.set('a',pi);
  const start=signal=>{
    const pending=state.enableDataQa(session,signal);
    const id=events.at(-1).id;
    state.dataRequests.get(id)({descriptor:{launcher:'launcher',engine:'engine',env:{RUBIK_CHAT_KEY:'fixture'}}});
    return pending;
  };
  const aborter=new AbortController();
  const first=start(aborter.signal);
  assert.equal(marker.config.command,'');
  assert.equal(JSON.stringify(marker).includes('fixture'),false);
  for(const field of ['scope','source','name'])assert.throws(()=>state.resolveDesktopEntry({...marker,[field]:'other'},'a'));
  assert.throws(()=>state.resolveDesktopEntry(marker,'b'));
  assert.equal(state.resolveDesktopEntry(structuredClone(marker),'a').config.command,'launcher');
  aborter.abort();
  assert.equal((await first).ok,false);
  assert.equal(events.at(-1).type,'data_qa_rollback');
  assert.throws(()=>state.resolveDesktopEntry(marker,'a'));
  const next=start(new AbortController().signal);
  const row=Array.from(state.dataRegistrations.values())[0];
  const registered=[];
  pi.getAllTools=()=>registered;
  pi.registerTool=tool=>registered.push(tool);
  const register=state.trackMcpTools(api=>api)(pi);
  for(const name of state.dataNames){
    assert.equal(row.ready,false);
    register.registerTool({name,exposure:'direct',namespace:{aliases:['data-qa']}});
  }
  assert.equal((await next).ok,true);
  state.exposeNativeTools(session);
  assert.deepEqual(active,['read',...state.dataNames]);
  state.resetDataRegistration(row.id);
  const failed=start(new AbortController().signal);
  state.resolveDesktopEntry(marker,'a').onUnavailable();
  assert.equal((await failed).reason,'unavailable');
  assert.equal(state.dataRegistrations.size,0);
  state.exposeNativeTools(session);
  assert.deepEqual(active,['read']);
});

test('the Cowork execution guard follows only the calling session’s enabled group',async()=>{
  const {coworkTools}=await import('../runtime/cowork-tools.mjs');
  let gate;
  const toolName='mcp__data_qa__list_data';
  const scope={};
  const api={on:(type,fn)=>{if(type==='tool_call')gate=fn;}, registerTool(){}};
  coworkTools(api,['read'],{sessionTools:ctx=>ctx===scope?[toolName]:[]});
  assert.equal(gate({toolName},{}).block,true);
  assert.equal(gate({toolName},scope),undefined);
  assert.equal(gate({toolName:'bash'},scope).block,true);
  assert.equal(gate({toolName:'read'},scope),undefined);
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

test('download confirmation uses a flag and never asks a child',async()=>{
  const code=readFileSync(new URL('../runtime/bridge.mjs',import.meta.url),'utf8');
  const events=[],dialogs=new Map();
  const actions=Function('emit','dialogs',
    code.slice(code.indexOf('function ask(subagent'),code.indexOf('function clearDialogs('))+
    code.slice(code.indexOf('const dialogActions ='),code.indexOf('const ui = {'))+'return dialogActions;'
  )(e=>events.push(e),dialogs);
  const opts={dataQaDownload:true};
  const answer=actions(true).confirm('any','details',opts);
  assert.equal(events.length,0);
  assert.equal(await answer,false);
  const confirmed=actions(false).confirm('any','details',opts);
  assert.equal(events[0].dataQaDownload,true);
  dialogs.get(events[0].id).resolve(true);
  assert.equal(await confirmed,true);
});

test('an over-budget home prevents direct and batched download prompts',async()=>{
  const ctl=createUmekoControl({emit:()=>assert.fail('unexpected operation')});
  let tool;
  ctl.extension({registerTool:t=>{if(t.name==='umeko_desktop')tool=t;},registerCommand(){},getActiveTools:()=>[]},
    {checkDataDownload:async()=> 'path_too_long'});
  const child={operation:'localCapabilities.download',arguments:{id:'data-qa'}};
  for (const call of [child,{operation:'batch',arguments:{operations:[child]}}]) {
    const result=await tool.execute('id',call,new AbortController().signal,undefined,
      {hasUI:true,ui:{confirm:async()=>assert.fail('unexpected confirmation')}});
    assert.equal(JSON.parse(result.content[0].text).reason,'path_too_long');
  }
});
