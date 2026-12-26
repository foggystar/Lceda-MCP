'use strict';
// Read-only adapter for Run API Gateway. Never sends a design mutation.
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {spawnSync} = require('node:child_process');
const {runtime, official, python} = require('./official.cjs');

const required = ['eda_context', 'eda_api', 'eda_project', 'eda_library', 'eda_call',
  'eda_script', 'eda_pcb', 'eda_schematic', 'eda_check', 'eda_export', 'eda_task',
  'eda_view', 'eda_order'];

function ensure(ok, message) {
  if (!ok) throw new Error(message);
}

function decode(response) {
  ensure(!response?.isError, 'Gateway tool failed. Check the bridge panel and the selected tab.');
  let value;
  try { value = JSON.parse(response.content[0].text); } catch {
    throw new Error('Invalid Gateway response');
  }
  ensure(value && typeof value === 'object' && !Array.isArray(value)
    && value.ok !== false && !value.error, 'Gateway returned an error or no result');
  return value;
}

async function connect(work) {
  const dir = path.join(os.homedir(), '.easyeda-gateway');
  const bridge = path.join(dir, 'bridge.mjs');
  ensure(fs.existsSync(bridge), 'Provision the exported package with scripts/setup_gateway.py first');
  const cfg = JSON.parse(fs.readFileSync(path.join(dir, 'config.json'), 'utf8'));
  ensure(cfg.host === '127.0.0.1' && cfg.allowRemote === false, 'Require a loopback-only service');
  const {Client, Transport} = runtime();
  const client = new Client({name: 'lceda-workflow', version: '3.1.0'});
  const transport = new Transport({command: process.execPath,
    args: [bridge, '--mcp-stdio'], cwd: dir, stderr: 'ignore'});
  try {
    await client.connect(transport, {timeout: 20000});
    const server = client.getServerVersion();
    ensure(server?.name === 'easyeda-gateway', 'Unexpected MCP server');
    const tools = (await client.listTools()).tools;
    ensure(required.every(name => tools.some(t => t.name === name)), 'Incomplete Gateway tool set');
    const call = async (name, args = {}) => decode(await client.callTool(
      {name, arguments: args}, undefined, {timeout: 20000}));
    return await work(call, {gateway: server.version, tools: tools.length});
  } finally {
    await client.close();
  }
}

function active(status) {
  const docs = status.documents?.filter(d => d.active === true);
  ensure(status.ok === true && status.project?.uuid && docs?.length === 1,
    'Select one active document in an open project');
  const d = docs[0];
  ensure(d.uuid && d.tabId && ['pcb', 'sch'].includes(d.type), 'Select a schematic page or PCB');
  const b = status.board;
  ensure(b?.parentProjectUuid === status.project.uuid
    && (d.type === 'pcb' ? b.pcbUuid === d.uuid : b.pageUuid === d.uuid && b.schematicUuid),
    'Active document is not bound to the reported board');
  return {project: status.project.uuid, uuid: d.uuid, tab: d.tabId, type: d.type};
}

// Resolve the path from the official desktop session. Gateway titles are not file identities.
async function desktop(session, file) {
  if (file !== undefined) ensure(path.isAbsolute(file) && /\.eprj[23]$/i.test(file), 'Expected absolute project index');
  return official(async call => {
    const matches = (await call('session.list')).filter(s =>
      s.sessionId === session && s.status === 'alive');
    ensure(matches.length === 1 && (file === undefined ||
      (matches[0].path && fs.realpathSync(matches[0].path) === fs.realpathSync(file))),
      'Official session/path mismatch');
    const identity = await call('invoke', {session, code:
      'const p=await eda.dmt_Project.getCurrentProjectInfo();' +
      'const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();' +
      'return {project:p?.uuid,parent:d?.parentProjectUuid,uuid:d?.uuid,tab:d?.tabId};'});
    return {...identity, pathAvailable: Boolean(matches[0].path)};
  });
}

function sameTab(a, b) {
  ensure(a?.project && a.uuid && a.tab && a.project === b?.project && a.project === b.parent
    && a.uuid === b.uuid && a.tab === b.tab, 'Editor project, document or tab changed');
}

async function readApi(call, className, method) {
  const index = await call('eda_api', {query: method});
  ensure(index.results?.some(item => item.callPath === className &&
    item.methods?.some(m => m.name === method)), 'Required API not available in this editor');
  return call('eda_call', {className, method, args: [], intent: 'Read active document identity only'});
}

async function current(call) {
  const d = await readApi(call, 'dmt_SelectControl', 'getCurrentDocumentInfo');
  return {project: d.parentProjectUuid, parent: d.parentProjectUuid, uuid: d.uuid, tab: d.tabId};
}

function binding(doc, parent, target, stage) {
  ensure(doc.project && doc.project === target.project && doc.tab && (!target.tab || target.tab === doc.tab),
    'Gateway project or tab mismatch');
  if (stage === 'schematic') {
    ensure(target.page && target.schematic && doc.uuid === target.page && parent.uuid === target.page
      && parent.parentSchematicUuid === target.schematic && parent.parentProjectUuid === doc.project,
      'Schematic page or parent mismatch');
  } else {
    ensure(['layout', 'routing'].includes(stage) && target.board && target.pcb && doc.uuid === target.pcb
      && parent.uuid === target.board && parent.pcb?.uuid === target.pcb
      && parent.parentProjectUuid === doc.project, 'Board or PCB mismatch');
  }
}

function policy(task, event) {
  const result = spawnSync(python(), ['-B', '-X', 'utf8', path.join(__dirname, 'task.py'),
    'gateway', task, event], {encoding: 'utf8', windowsHide: true, timeout: 10000});
  ensure(result.status === 0, 'Gateway event rejected. Inspect task.py check and LCEDA_PYTHON.');
  const plan = JSON.parse(result.stdout);
  ensure(plan.writer === 'gateway' && plan.allowed && plan.target, 'Invalid event');
  return plan;
}

async function probe(call, info, options = {}) {
  const ctx = await call('eda_context');
  ensure(ctx.runtime === 'desktop' && ctx.eda?.isClient === true && ctx.eda.version,
    'Desktop EDA unavailable. Check Run API Gateway panel.');
  const summary = {...info, runtime: ctx.runtime, editor: ctx.eda.version};
  if (options.project) {
    const doc = active(await call('eda_project', {action: 'get_status'}));
    sameTab(doc, await current(call));
    summary.active = doc.type;
    summary.boardBound = true;
  }
  if (options.session && !options.plan) {
    const doc = await current(call);
    const native = await desktop(options.session);
    sameTab(doc, native);
    sameTab(doc, await current(call));
    Object.assign(summary, {sameSession: true, pathAvailable: native.pathAvailable});
  }
  if (options.plan) {
    const {target, stage, action} = options.plan;
    const doc = await current(call);
    sameTab(doc, await desktop(options.session, target.path));
    const parent = stage === 'schematic'
      ? await readApi(call, 'dmt_Schematic', 'getCurrentSchematicPageInfo')
      : await readApi(call, 'dmt_Board', 'getCurrentBoardInfo');
    binding(doc, parent, target, stage);
    if (action === 'import_sch') {
      ensure(parent.schematic?.uuid && parent.schematic.uuid === options.plan.schematic,
        'Schematic import source mismatch');
    }
    sameTab(doc, await current(call));
    Object.assign(summary, {stage, action, targetMatched: true});
  }
  return {...summary, readOnly: true};
}

async function main(args) {
  const options = {};
  if (args.length === 1 && args[0] === '--project') options.project = true;
  else if (args.length === 2 && args[0] === '--session' && args[1]) options.session = args[1];
  else if (args.length === 4 && args[0] === '--check') {
    options.plan = policy(args[1], args[2]);
    options.session = args[3];
  } else ensure(!args.length, 'Usage: gateway.cjs [--project | --session SESSION_ID | --check TASK EVENT SESSION_ID]');
  console.log(JSON.stringify(await connect((call, info) => probe(call, info, options))));
}

module.exports = {active, binding, sameTab, probe, decode, policy, connect, desktop, current};
if (require.main === module) main(process.argv.slice(2)).catch(e => {
  console.error(e.message);
  process.exitCode = 2;
});
