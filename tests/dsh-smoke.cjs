'use strict';
// Use the installed Desktop runtime. Only the scratch profile is changed.
// Usage: node tests/dsh-smoke.cjs "<Desktop install dir>" "<tarball or directory>" [--live]
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const fs = require('node:fs');
const {createRequire} = require('node:module');
const os = require('node:os');
const path = require('node:path');
const {pathToFileURL} = require('node:url');

async function run() {
  const [, , install, bundle, option] = process.argv;
  assert.ok(install && bundle && (!option || option === '--live'), 'Pass the Desktop directory and plugin path');
  const app = path.resolve(install, 'DeepSeek Harness.exe');
  const pkg = path.resolve(bundle);
  const live = option === '--live';
  if (path.resolve(process.execPath).toLowerCase() !== app.toLowerCase()) {
    const args = ['--expose-internals', __filename, path.resolve(install), pkg];
    if (live) args.push('--live');
    execFileSync(app, args, {windowsHide: true, stdio: 'inherit',
      env: {...process.env, ELECTRON_RUN_AS_NODE: '1', DSH_TELEMETRY_DISABLED: '1'}});
    return;
  }

  const anchor = path.join(path.dirname(app), 'resources/app.asar/dsh/package.json');
  const cli = path.join(path.dirname(anchor), 'node_modules/@deepseek-ai/dsh-desktop-host/lib/cli.js');
  const home = fs.mkdtempSync(path.join(fs.realpathSync.native(os.tmpdir()), 'dsh-lceda-'));
  const dir = path.join(home, 'profiles/desktop');
  const root = path.join(dir, 'cordis.yml');
  Object.assign(process.env, {
    DSH_HOME: home, DSH_AGENTS_HOME: path.join(home, 'agents'),
    DSH_PROFILE: 'desktop', DSH_PROFILE_DIR: dir
  });
  function plugin(...args) {
    execFileSync(app, ['--expose-internals', cli, 'plugin', '--profile', 'desktop', ...args,
      ...(args[0] === 'add' ? ['--offline', '--ignore-scripts'] : []), '--store-dir', path.join(home, 'store')],
    {cwd: home, windowsHide: true, stdio: 'inherit', timeout: 120000});
  }

  try {
    fs.mkdirSync(dir, {recursive: true});
    fs.writeFileSync(path.join(dir, 'package.json'), JSON.stringify({
      name: 'dsh-profile-desktop', private: true, dsh: {profile: {bundles: []}}
    }));
    fs.writeFileSync(root, '[]');
    fs.writeFileSync(path.join(dir, 'pnpm-workspace.yaml'), 'packages: ["."]\nnodeLinker: hoisted\nautoInstallPeers: false\n');
    fs.writeFileSync(path.join(dir, 'cordis.patch.yml'), '[]');
    plugin('add', pkg);
    const boot = createRequire(anchor)('@deepseek-ai/dsh-app-boot');
    const profile = boot.loadProfileDirectory('dsh', dir, anchor);
    assert.deepEqual(profile.skippedBundles, []);
    assert.deepEqual(profile.layers.map(layer => layer.packageName), ['dsh-lceda']);
    const meta = boot.readPluginMeta('dsh-lceda', pathToFileURL(root).href);
    assert.equal(meta.title.zh, '嘉立创 EDA MCP');
    assert.equal(meta.title.en, 'EasyEDA Pro MCP');
    assert.ok(meta.description.en && meta.description.zh && !meta.error);
    assert.match(meta.icon, /^data:image\/svg\+xml;base64,/);

    const context = {name: 'desktop', dir, home, installAnchor: anchor,
      patchPath: profile.patchPath, startedBundles: ['dsh-lceda'], overlayPaths: []};
    const services = ['session-data-persisted', 'session-projection', 'system-prompt', 'tools',
      'tool-registry-native', 'skill', 'skill-filesystem'];
    const layers = boot.readProfilePatches('dsh', context, profile);
    const rows = layers.flatMap(layer => layer.insert || []);
    const clients = rows.filter(row => row.name === '@deepseek-ai/dsh-mcp-client');
    assert.deepEqual(clients.map(row => row.config.serverName), ['lceda', 'easyeda_gateway']);
    assert.ok(clients.every(row => row.config.transport === 'stdio' && row.config.failOnStartupError === false));
    if (!live) {
      // Do not start either editor bridge during the offline skill check.
      for (const layer of layers) {
        if (layer.insert) layer.insert = layer.insert.filter(row => !clients.includes(row));
      }
    }
    const patches = [{insert: services.map(id => ({id, name: '@deepseek-ai/dsh-' + id}))}, ...layers];
    const resolution = await boot.createRuntimeResolution({installAnchor: anchor, profile, home});
    const ctx = await boot.boot('dsh', root, patches, async host => {
      host.provide('profileContext', context);
      await host.plugin(boot.PluginPackages, {resolution});
    });
    try {
      for (const name of ['lceda-workflow', 'lceda-schematic', 'lceda-layout']) {
        const skill = await ctx.skills.get(name, {cwd: dir});
        assert.equal(skill?.name, name);
        assert.match(skill.content ?? skill.body, /嘉立创/);
      }
      console.log('DSH skills: 3/3, localized metadata and icon loaded');
      if (live) {
        const tools = ctx.tools.getAll().map(x => x.name);
        const official = tools.filter(n => n.startsWith('mcp__lceda__'));
        const gateway = tools.filter(n => n.startsWith('mcp__easyeda_gateway__'));
        console.log('Official tools:', official.join(', '), 'Gateway tools:', gateway.length);
        assert.equal(official.length, 3);
        assert.equal(gateway.length, 13);
        async function call(name) {
          const tool = ctx.tools.get(name);
          assert.ok(tool, name);
          const result = await tool.execute({}, {signal: AbortSignal.timeout(30000)});
          assert.ok(!result.isError && result.content[0]?.text, name);
          return result.content[0].text;
        }
        await call(official.find(name => name.includes('help')));
        const info = JSON.parse(await call('mcp__easyeda_gateway__eda_context'));
        assert.equal(info.runtime, 'desktop');
        assert.ok(info.eda?.version && info.eda?.isClient === true);
        console.log('Read-only context verified:', info.eda.version);
      }
    } finally {
      await ctx.fiber.dispose();
    }
    plugin('remove', 'dsh-lceda');
    const after = boot.loadProfileDirectory('dsh', dir, anchor);
    assert.deepEqual(after.layers, []);
    assert.deepEqual(after.skippedBundles, []);
    console.log('Isolated DSH install and removal passed');
  } finally {
    const tmp = fs.realpathSync.native(os.tmpdir());
    const target = fs.realpathSync.native(home);
    assert.equal(path.dirname(target), tmp);
    assert.ok(path.basename(target).startsWith('dsh-lceda-'));
    await fs.promises.rm(target, {recursive: true, force: true, maxRetries: 10, retryDelay: 200});
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
