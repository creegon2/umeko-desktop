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
