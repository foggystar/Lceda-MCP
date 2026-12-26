'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {active, binding, sameTab, probe, decode, policy} =
  require('../lceda-workflow/scripts/gateway.cjs');

const pcb = {type: 'pcb', active: true, tabId: 'secret-tab', uuid: 'pcb-id'};
const status = {ok: true, project: {uuid: 'proj-id'}, documents: [pcb],
  board: {parentProjectUuid: 'proj-id', pcbUuid: 'pcb-id'}};
const doc = {project: 'proj-id', uuid: 'pcb-id', tab: 'secret-tab', parent: 'proj-id'};
const target = {project: doc.project, pcb: pcb.uuid, board: 'board-id'};
const board = {uuid: target.board, pcb, parentProjectUuid: doc.project};
const context = {runtime: 'desktop', eda: {version: '4.1.128', isClient: true},
  selection: ['sensitive-selection']};

test('default only reads context and does not report selection', async () => {
  const info = await probe(async name => {
    assert.equal(name, 'eda_context');
    return context;
  }, {tools: 13});
  assert.deepEqual(info, {tools: 13, runtime: 'desktop', editor: '4.1.128', readOnly: true});
});
test('project probe checks semantic result and indexed API before reading current tab', async () => {
  const calls = [];
  const response = [context, status, {results: [{callPath: 'dmt_SelectControl',
    methods: [{name: 'getCurrentDocumentInfo'}]}]}, {...pcb, parentProjectUuid: 'proj-id'}];
  const report = await probe(async (name, args) => {
    calls.push([name, args?.action || args?.method || args?.query]);
    return response.shift();
  }, {}, {project: true});
  assert.deepEqual(calls, [['eda_context', undefined], ['eda_project', 'get_status'],
    ['eda_api', 'getCurrentDocumentInfo'], ['eda_call', 'getCurrentDocumentInfo']]);
  assert.equal(report.boardBound, true);
  assert.doesNotMatch(JSON.stringify(report), /secret|proj-id|pcb-id|sensitive/);
});
test('ambiguous documents, unbound boards and changed tabs fail closed', () => {
  for (const documents of [[], [pcb, pcb], [{...pcb, active: false}], [{...pcb, uuid: 'wrong'}]]) {
    assert.throws(() => active({...status, documents}));
  }
  assert.throws(() => active({...status, board: {...status.board, parentProjectUuid: 'wrong'}}));
  sameTab(doc, doc);
  for (const key of ['project', 'parent', 'uuid', 'tab']) {
    assert.throws(() => sameTab(doc, {...doc, [key]: 'wrong'}));
  }
});
test('board and schematic parent are part of the event binding', () => {
  binding(doc, board, target, 'layout');
  assert.throws(() => binding(doc, board, {...target, board: 'other'}, 'routing'));
  const page = {uuid: 'page', parentSchematicUuid: 'sheet', parentProjectUuid: doc.project};
  const sch = {project: doc.project, page: 'page', schematic: 'sheet'};
  const pageDoc = {...doc, uuid: page.uuid};
  binding(pageDoc, page, sch, 'schematic');
  assert.throws(() => binding(pageDoc, page, {...sch, schematic: 'other'}, 'schematic'));
  assert.throws(() => binding(pageDoc, {...page, parentProjectUuid: 'other'}, sch, 'schematic'));
});
test('malformed or failed responses cannot masquerade as successful calls', async () => {
  for (const text of ['bad', 'null', '{"ok":false}', '{"error":"secret"}']) {
    assert.throws(() => decode({content: [{text}]}));
  }
  assert.throws(() => decode({isError: true, content: [{text: '{}'}]}));
  await assert.rejects(probe(async () => ({...context, runtime: 'browser'}), {}));
});
test('event passes through the Python contract before any editor connection', t => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'lceda-check-'));
  t.after(() => fs.rmSync(tmp, {recursive: true, force: true}));
  const taskFile = path.join(tmp, 'task.json'), eventFile = path.join(tmp, 'event.json');
  const plan = require('../lceda-workflow/assets/layout-task.json');
  const here = {...target, path: path.join(tmp, 'copy', 'project.eprj3')};
  const task = {...plan, target: here, source: path.join(tmp, 'original', 'src.eprj3'), writer: 'gateway'};
  const event = {action: 'move', refs: ['R1'], target: here, writer: 'gateway'};
  fs.writeFileSync(taskFile, JSON.stringify(task));
  fs.writeFileSync(eventFile, JSON.stringify(event));
  assert.deepEqual(policy(taskFile, eventFile).target, here);
  for (const change of [{writer: 'official_mcp'}, {refs: ['J1']}, {action: 'via'}, {force: true}]) {
    fs.writeFileSync(eventFile, JSON.stringify({...event, ...change}));
    assert.throws(() => policy(taskFile, eventFile));
  }
});
