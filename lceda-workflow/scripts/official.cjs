'use strict';
// Shared stdio client. Never falls back to a second writer after an invoke error.
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const {createRequire}=require('node:module');
function projectRoot(){
  // Only use this checkout or the installation record for these sibling skills.
  const base=path.resolve(__dirname,'../..');
  const home=process.env.CODEX_HOME||path.join(require('node:os').homedir(),'.codex');
  const record=path.join(home,'lceda-mcp.json');
  if(base===path.resolve(home,'skills')&&fs.existsSync(record)){
    const {root}=JSON.parse(fs.readFileSync(record,'utf8'));
    assert(path.isAbsolute(root),'Invalid LCEDA installation root');
    return root;
  }
  return base;
}
function python(){
  if(process.env.LCEDA_PYTHON)return process.env.LCEDA_PYTHON;
  const root=projectRoot();
  const bin=process.platform==='win32'?'Scripts/python.exe':'bin/python';
  const py=path.join(root,'.venv',bin);
  return fs.existsSync(py)?py:'python';
}
function runtime(){
  const explicit=process.env.LCEDA_MCP_PACKAGE||process.env.LCEDA_AUDIT_SDK;
  const files=explicit?[explicit]:[path.resolve(__dirname,'../../runtime/mcp-1.30.0/package.json'),
    path.join(projectRoot(),'runtime/mcp-1.30.0/package.json'),__filename];
  const root=files.find(p=>path.isAbsolute(p)&&fs.existsSync(p));
  assert(root,'Missing LCEDA_MCP_PACKAGE');
  const sdk=createRequire(root);
  return {Client:sdk('@modelcontextprotocol/sdk/client/index.js').Client,
    Transport:sdk('@modelcontextprotocol/sdk/client/stdio.js').StdioClientTransport};
}
async function official(task){
  const {Client,Transport}=runtime();
  const client=new Client({name:'lceda-workflow',version:'3.1.0'});
  try {
    const command=process.env.LCEDA_PRO_CLI||'lceda-pro';
    await client.connect(new Transport({command,args:['--mcp','stdio'],env:process.env}));
    const tools=(await client.listTools()).tools;
    const key=k=>tools.find(t=>t.name.endsWith('.'+k)||t.name.endsWith('_'+k))?.name;
    const help=key('help'),name=key('call');
    assert(help&&name,'MCP helper unavailable');
    assert(!(await client.callTool({name:help,arguments:{}})).isError,'MCP help failed');
    async function call(route,input={}){
      const res=await client.callTool({name,arguments:{path:route,input}},undefined,{timeout:210000});
      const text=res.content?.[0]?.text||'';
      let value;
      try{value=JSON.parse(text)}catch{throw Error(text.slice(0,800)||'Empty MCP result')}
      assert(!res.isError&&value.ok===true,value.error?.message||('failed '+route+' '+text.slice(0,800)));
      return value.data;
    }
    const doctor=await call('doctor');
    assert(doctor.connected&&doctor.versionMatch&&doctor.resultChannel,'check lceda-pro doctor');
    return await task(call,doctor);
  }finally{await client.close()}
}
module.exports={official,runtime,python};
if(require.main===module) official(async call=>{
  const sessions=await call('session.list');
  console.log(JSON.stringify({connected:true,alive:sessions.filter(s=>s.status==='alive').length}));
}).catch(e=>{console.error(e.message);process.exitCode=2});
