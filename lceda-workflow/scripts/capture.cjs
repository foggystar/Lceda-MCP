'use strict';
// Launch only on a freshly staged local snapshot. All native writes are inside work/B.
const {official}=require('./official.cjs');
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const root=process.cwd(),src=path.join(root,'source'),scratch=path.join(root,'work');
const read=f=>JSON.parse(fs.readFileSync(f,'utf8'));
const write=(f,data)=>fs.writeFileSync(f,JSON.stringify(data),{flag:'wx'});
const pause=ms=>new Promise(r=>setTimeout(r,ms));
const plan=read('snapshot.json');
const code=fs.readFileSync(path.join(__dirname,'read_document.js'),'utf8');
const canonical=p=>path.resolve(p).toLowerCase();
const tree=String.raw`const p=await eda.dmt_Project.getCurrentProjectInfo();if(!p?.uuid||!await eda.dmt_Project.waitForReady(p.uuid,25000))return {ready:false};const b=await eda.dmt_Board.getAllBoardsInfo(),sch=await eda.dmt_Schematic.getAllSchematicsInfo(),pages=await eda.dmt_Schematic.getAllSchematicPagesInfo(),pcbs=await eda.dmt_Pcb.getAllPcbsInfo();return {project:p.uuid,ready:true,b:b.map(x=>({name:x.name,uuid:x.uuid,sch:x.schematic?.uuid,pcb:x.pcb?.uuid})),sch:sch.map(({name,uuid,parentBoardUuid})=>({name,uuid,parentBoardUuid})),pages:pages.map(({name,uuid,parentSchematicUuid})=>({name,uuid,parentSchematicUuid})),pcbs:pcbs.map(({name,uuid,parentBoardUuid})=>({name,uuid,parentBoardUuid}))}`;
function verify(dir){
 assert(!fs.lstatSync(dir).isSymbolicLink());
 const hashes={};
 function walk(d){
  for(const name of fs.readdirSync(d)){
   const p=path.join(d,name),st=fs.lstatSync(p);
   if(st.isDirectory()&&!st.isSymbolicLink()){walk(p);continue}
   assert(st.isFile()&&!st.isSymbolicLink());
   hashes[path.relative(dir,p).split(path.sep).join('/')]=crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
  }
 }
 walk(dir);return hashes
}
function ids(items){return items.map(x=>x.uuid).sort()}
function route(t){
 const order=(a,b)=>a.uuid.localeCompare(b.uuid);
 return Object.fromEntries(['b','sch','pages','pcbs'].map(k=>[k,[...t[k]].sort(order)]));
}
async function run(call,doctor){
 const sessions=async()=> (await call('session.list')).filter(s=>s.status!=='closed');
 assert.equal(path.basename(plan.file),plan.file);
 assert(/\.(eprj2|eprj3)$/i.test(plan.file) && Object.hasOwn(plan.files,plan.file));
 assert.deepEqual(verify(src),plan.files);
 fs.mkdirSync(scratch);
 fs.mkdirSync('native');
 const format=[];
 for(const f of Object.keys(plan.files).filter(f=>/\.(esch2|epcb2|epan2)$/i.test(f))){
  try{ format.push({file:f,result:await call('format.validate',{file:path.join(src,f),maxProblems:600})}); }
  catch(e){format.push({file:f,error:String(e).slice(0,500)})}
 }
 write('format.json',format);
 let baseline;
 for(const pass of (plan.persist===true?['R1','C1','S1']:['R1','C1'])){
  const dest=path.join(scratch,pass==='R1'?'A':'B');
  if(pass!=='S1'){
   fs.cpSync(src,dest,{recursive:true,errorOnExist:true,force:false});
   assert.deepEqual(verify(dest),plan.files)
  }else verify(dest);
  const target=path.join(dest,plan.file);
  const folder=path.resolve('native',pass,'project');
  fs.mkdirSync(folder,{recursive:true});
  const emit=(k,obj)=>write(path.join(folder,k+'.json'),obj);
  const before=await sessions();
  const isMine=s=>s.path&&canonical(s.path)===canonical(target)&&s.headless===true&&s.origin==='cli';
  assert(!before.some(s=>s.path&&canonical(s.path)===canonical(target)));
  let session,uid;
  async function owned(){return (await sessions()).some(s=>s.sessionId===session&&isMine(s))}
  try{
   const op=await call('open',{path:target,headless:true});
   assert(op.sessionId && op.headless===true && !before.some(s=>s.sessionId===op.sessionId));
   session=op.sessionId;
   assert(await owned(),'Wrong session or target path');
   const invoke=(code,args={},timeout=145000)=>call('invoke',{session,code,args,timeout});
   await pause(4500);
   let t;
   for(let trial=0;trial<10;trial++){
    t=await invoke(tree,{},96000);
    if(t?.ready&&t.project&&(t.pages.length||t.pcbs.length))break;
    await pause(750)
   }
   assert(t?.ready&&t.project&&(t.pages.length||t.pcbs.length),'Empty or missing project tree');
   uid=t.project;
   emit('tree',{...t,version:doctor.bridgeVersion,sourceHash:plan.digest});
   if(plan.ids){
    for(const [k,v]of Object.entries(plan.ids))assert.deepEqual(ids(t[k]),v.slice().sort(),'Index mismatch '+k);
   }
   if(pass==='R1')baseline=route(t);else assert.deepEqual(route(t),baseline,'Document identity changed');
   const docs=[...t.pages.map(x=>({...x,kind:'sch'})),...t.pcbs.map(x=>({...x,kind:'pcb'}))];
   const seen=new Set();
   for(const [index,doc] of docs.entries()){
    const {uuid:id,kind,parentSchematicUuid:parent}=doc;
    const main=kind==='pcb'||!seen.has(parent);
    if(kind==='sch')seen.add(parent);
    if(pass==='C1' && kind==='sch')continue;
    const stem=kind+String(index+1).padStart(2,'0');
    const phases=pass==='C1'?['probe']:(main?['geo','net','drc']:['geo']);
    for(const phase of phases){
     const fname=stem+'-'+(phase==='probe'?'rebuild-copy':phase);
     if(phase==='probe')assert(await owned(),'Lost isolated project session');
     let r;
     try{
      r=await invoke(code,{kind,id,phase,project:t.project,persist:plan.persist===true && pass==='C1'});
      assert(r.id===id&&r.kind===kind,'Wrong document');
      emit(fname,r);
     }catch(e){
      emit(fname,{error:String(e).slice(0,650)});
      if(/timeout|mismatch|wrong|closed/i.test(String(e)))throw e;
     }
    }
    console.log(pass,stem,doc.name);
   }
   const done=await invoke(tree,{},96000);
   assert.equal(done.project,t.project);
   assert.deepEqual(route(done),baseline,'Document tree changed while capturing');
  }catch(e){
   emit('error',{error:String(e).slice(0,650)});throw e
  }finally{
   if(session && await owned()){
    await call('session.close',{session,destroy:true});
    assert(!(await owned()),'Session did not close');
   }
   const after=verify(dest);
   emit('end',{version:doctor.bridgeVersion,project:uid,changed:!require('node:util').isDeepStrictEqual(after,plan.files),files:after});
  }
 }
 assert.deepEqual(verify(src),plan.files)
}
official(run).catch(e=>{console.error(String(e).slice(0,750));process.exitCode=2});
