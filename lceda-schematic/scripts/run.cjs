'use strict';
// Only the bundled code runs in the editor. Design data travel in the MCP args field.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {createHash}=require('node:crypto');
const source=fs.readFileSync(path.join(__dirname,'schematic.js'),'utf8').trim();
const digest=value=>createHash('sha256').update(JSON.stringify(value)).digest('hex');
const assert=(b,m)=>{if(!b) throw new Error(m)};
function load(file){
  const text=fs.readFileSync(file,'utf8').replace(/^\uFEFF/,'');
  const value=JSON.parse(text);
  const stack=[];
  for(const token of text.matchAll(/"(?:\\.|[^"\\])*"\s*:?|[{}]/g)){
    const t=token[0];
    if(t==='{')stack.push(new Set());
    else if(t==='}')stack.pop();
    else if(t.endsWith(':')){
      const key=JSON.parse(t.slice(0,-1));
      assert(!stack.at(-1).has(key),'duplicate JSON key '+key);
      stack.at(-1).add(key);
    }
  }
  return value;
}
const print=x=>console.log(JSON.stringify(x,null,2));
const shared=path.resolve(__dirname,'../../lceda-workflow/scripts');
const {official:bridge,python}=require(path.join(shared,'official.cjs'));
function policy(args,body) {
  const py=python();
  const r=require('node:child_process').spawnSync(py,['-B','-X','utf8',path.join(shared,'task.py'),...args],
    {input:JSON.stringify(body),encoding:'utf8',windowsHide:true});
  assert(r.status===0,r.error?.message||r.stderr||'task validation failed');
  return JSON.parse(r.stdout);
}
async function main(){
  const [mode,...args]=process.argv.slice(2);
  if(!mode||mode==='--help'){
    console.log('node run.cjs target <session-id> <absolute-project.eprj3>\nnode run.cjs preflight <spec.json>\nnode run.cjs resolve|preview|verify <spec.json> <target.json>\nnode run.cjs place <spec.json> <target.json> <task.json> --apply\nnode run.cjs connect <spec.json> <target.json> <preview.json> <task.json> --apply');
    return;
  }
  const counts={target:2,preflight:1,resolve:2,place:4,preview:2,connect:5,verify:2};
  assert(Object.hasOwn(counts,mode)&&args.length===counts[mode],'see --help');
  const write=mode==='place'||mode==='connect';
  if(write)assert(args.at(-1)==='--apply','requires --apply');
  const spec=mode==='target'?null:load(args[0]);
  if(spec){
    const pre=await vm.runInNewContext(source)(null,{mode:'preflight',spec});
    if(mode==='preflight')return print(pre);
  }
  const target=mode==='target'?{session:args[0],path:args[1]}:load(args[1]);
  assert(path.isAbsolute(target.path)&&target.path.toLowerCase().endsWith('.eprj3'),'absolute .eprj3 path required');
  if(write)policy(['check',args.at(-2),'-'],{action:mode,writer:'official_mcp',target});
  const fingerprint=digest([target,spec,source]);
  const input={mode,spec,target};
  if(mode==='connect'){
    const preview=load(args[2]);
    assert(preview.fingerprint===fingerprint,'wrong preview, document or specification');
    input.reviewed=preview.jobs;
  }
  await bridge(async call=>{
    const live=(await call('session.list')).filter(x=>x.sessionId===target.session&&x.status==='alive');
    assert(live.length===1&&live[0].path&&fs.realpathSync(live[0].path)===fs.realpathSync(target.path),'session/path mismatch');
    if(mode==='target'){
      const doc=await call('invoke',{session:target.session,code:
        'const p=await eda.dmt_Project.getCurrentProjectInfo(); const d=await eda.dmt_SelectControl.getCurrentDocumentInfo(); const sheets=await eda.dmt_Schematic.getAllSchematicPagesInfo(); const sheet=sheets.find(t=>t.uuid===d?.uuid); if(!p?.uuid||!sheet||d.parentProjectUuid!==p.uuid)throw Error("select a schematic page"); return {project:p.uuid,schematic:sheet.parentSchematicUuid,page:d.uuid,tab:d.tabId,name:sheet.name};'});
      return print({...target,...doc});
    }
    const result=await call('invoke',{session:target.session,args:{input},timeout:180000,code:'return await '+source+'(eda,__CLI__.args.input);'});
    assert(result,'no result: inspect before retry');
    if(mode==='preview')result.fingerprint=fingerprint;
    if(mode==='verify'){
      result.drcLevel=policy(['sch-drc'],result.drc).level;
      result.clean=result.drcLevel==='clean';
      result.reviewRequired=result.drcLevel==='review'||result.otherRefs.length>0||result.count.unmarked>0;
      if(!result.netlistMatches||result.drcLevel==='block'||result.reviewRequired)process.exitCode=1;
    }
    print(result);
  });
}
main().catch(e=>{console.error(e.message);process.exitCode=2});
