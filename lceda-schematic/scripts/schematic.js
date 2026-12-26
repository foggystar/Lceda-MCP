(async function schematic(eda,input) {
  "use strict";
  const {mode,target,spec}=input;
  const must=(cond,msg)=>{if(!cond)throw new Error(msg)};
  const num=Number.isFinite, own=(x,k)=>Object.prototype.hasOwnProperty.call(x,k);
  const valid=s=>typeof s==="string" && s.trim()===s && !!s && !/[\r\n\0]/.test(s);
  const angles=[0,90,180,270];
  const norm=a=>((a%360)+360)%360;
  const eq=(a,b)=>num(a)&&num(b)&&Math.abs(a-b)<1e-6;
  const mods=new Map(),refs=new Map();
  const contains=([x,y,w,h],a,b)=>a>x && a<x+w && b<y-30 && b>y-h;
  must(["preflight","resolve","place","preview","connect","verify"].includes(mode),"invalid mode");
  must(Array.isArray(spec.modules)&&spec.modules.length&&Array.isArray(spec.parts)&&spec.parts.length,"empty design");
  for(const m of spec.modules) {
    must(valid(m.id)&&valid(m.title)&&!mods.has(m.id)&&/^#[0-9a-f]{6}$/i.test(m.color),"module id/title/color");
    const [x,y,w,h]=m.box;
    must(m.box.length===4&&m.box.every(num)&&w>0&&h>30,"invalid box");
    for(const z of mods.values()){
      const [a,b,u,v]=z.box;
      must(a>=x+w||x>=a+u||y<=b-v||b<=y-h,"module overlap "+m.id);
    }
    mods.set(m.id,m);
  }
  const length=spec.stub??10;
  must(num(length)&&length>0,"invalid stub");
  const used=new Set(),points=new Set();
  for(const p of spec.parts) {
    must(/^[A-Za-z][A-Za-z0-9_-]*\d+[A-Za-z]?$/.test(p.ref)&&!refs.has(p.ref)&&/^C\d+$/.test(p.lcsc),"ref or LCSC "+p.ref);
    must(mods.has(p.module)&&p.at.length===3&&p.at.every(num)&&angles.includes(p.at[2])&&contains(mods.get(p.module).box,...p.at),"position "+p.ref);
    const pos=p.at.slice(0,2).join(",");
    must(!points.has(pos),"duplicate origin "+pos);
    points.add(pos);
    must(p.pins&&!Array.isArray(p.pins)&&Object.keys(p.pins).length,"no pin map");
    for(const [n,net] of Object.entries(p.pins)){
      must(valid(n),"blank pin number");
      if(net===null)continue;
      must(valid(net)&&own(spec.classes,net)&&["BI","Power","Ground"].includes(spec.classes[net]),"undefined net "+net);
      used.add(net);
    }
    refs.set(p.ref,p);
  }
  must(Object.keys(spec.classes).every(k=>used.has(k)),"unused net declaration");
  const summary={modules:mods.size,parts:refs.size,nets:used.size};
  if(mode==="preflight")return summary;
  const C=eda.sch_PrimitiveComponent, W=eda.sch_PrimitiveWire, R=eda.sch_PrimitiveRectangle, T=eda.sch_PrimitiveText;
  async function guard(){
    must(target&&["project","schematic","page","tab"].every(k=>valid(target[k])),"incomplete target");
    const project=await eda.dmt_Project.getCurrentProjectInfo();
    const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();
    must(project?.uuid===target.project&&d?.uuid===target.page&&d.tabId===target.tab&&d.parentProjectUuid===target.project,"wrong document");
    const pages=await eda.dmt_Schematic.getAllSchematicPagesInfo();
    must(pages.some(a=>a.uuid===target.page&&a.parentSchematicUuid===target.schematic),"wrong schematic");
  }
  await guard();
  const all=async()=> (await C.getAll()).filter(c=>c.getState_ComponentType?.()!=="sheet");
  const id=c=>c.getState_PrimitiveId();
  async function resolve(){
    const ids=[...new Set(spec.parts.map(p=>p.lcsc))];
    const devices=await eda.lib_Device.getByLcscIds(ids,undefined,true);
    return devices.flat().filter(Boolean).map(d=>({lcsc:d.otherProperty?.["Supplier Part"],name:d.name,
        uuid:d.uuid,libraryUuid:d.libraryUuid,symbolUuid:d.symbolUuid,footprintUuid:d.footprintUuid}));
  }
  if(mode==="resolve")return await resolve();
  if(mode==="place"){
    const devices=await resolve();
    const picked=new Map();
    for(const p of refs.values()){
      const matches=devices.filter(d=>d.lcsc===p.lcsc&&(!p.device||(d.uuid===p.device.uuid&&d.libraryUuid===p.device.libraryUuid)));
      must(matches.length===1&&matches[0].uuid&&matches[0].libraryUuid,"check library matches for "+p.ref);
      picked.set(p.ref,matches[0]);
    }
    await guard();
    must(!(await all()).length&&!(await W.getAll()).length&&!(await R.getAll()).length&&!(await T.getAll()).length,"requires empty sheet");
    for(const m of mods.values()){
      const [x,y,w,h]=m.box;
      must(await R.create(x,y,w,h,10,0,m.color,"none",2,null,null),"box "+m.id);
      must(await T.create(x+w/2,y-15,m.title,0,m.color,null,16,true,false,false,4),"title "+m.id);
    }
    for(const p of refs.values()){
      await guard();
      const {uuid,libraryUuid}=picked.get(p.ref);
      const [x,y,rot]=p.at;
      const c=await C.create({uuid,libraryUuid},x,y,"",rot,false,true,true);
      must(c,"cannot place "+p.ref);
      const a=c.toAsync(); a.setState_Designator(p.ref); await a.done();
    }
  }
  const comps=await all();
  const real=comps.filter(c=>c.getState_Designator()!=null);
  const labels=comps.filter(c=>c.getState_Designator()==null);
  const wires=await W.getAll();
  must(real.length===refs.size&&new Set(real.map(c=>c.getState_Designator())).size===refs.size,"component set differs");
  const rows=[];
  for(const c of real){
    const ref=c.getState_Designator(),p=refs.get(ref);
    must(p&&eq(c.getState_X(),p.at[0])&&eq(c.getState_Y(),p.at[1])&&norm(c.getState_Rotation())===p.at[2],"pose "+ref);
    must(c.getState_SupplierId()===p.lcsc&&!c.getState_Mirror(),"device or mirror "+ref);
    const pins=await C.getAllPinsByPrimitiveId(id(c));
    const seen=new Set();
    for(const pin of pins){
      const n=String(pin.getState_PinNumber()??"");
      must(own(p.pins,n)&&!seen.has(n),"unknown or stacked pin "+ref+"."+n);
      seen.add(n);
      rows.push({ref,n,x:pin.getState_X(),y:pin.getState_Y(),rot:pin.getState_Rotation(),net:p.pins[n]});
    }
    must(seen.size===Object.keys(p.pins).length,"missing pins "+ref);
  }
  if(mode==="place")return {summary,rows};
  const boxes=await R.getAll(),titles=await T.getAll();
  must(boxes.length===mods.size&&titles.length===mods.size,"module counts");
  for(const m of mods.values()){
    const [x,y,w,h]=m.box;
    must(boxes.some(r=>eq(r.getState_TopLeftX?.()??r.topLeftX,x)&&eq(r.getState_TopLeftY?.()??r.topLeftY,y)&&eq(r.getState_Width(),w)&&eq(r.getState_Height(),h)),"box mismatch "+m.id);
    must(titles.some(t=>t.getState_Content()===m.title&&eq(t.getState_X(),x+w/2)&&eq(t.getState_Y(),y-15)),"title mismatch "+m.id);
  }
  const jobs=[];
  for(const row of rows){
    const {ref,n,x,y,rot,net}=row;
    const p=refs.get(ref),box=mods.get(p.module).box;
    must(num(x)&&num(y)&&num(rot)&&angles.includes(norm(rot))&&contains(box,x,y),"pin geometry "+ref+"."+n);
    if(net===null)continue;
    const a=norm(rot);
    const [dx,dy]=[[length,0],[0,length],[-length,0],[0,-length]][a/90];
    const u=x+dx,v=y+dy;
    must(contains(box,u,v),"outside box "+ref+"."+n);
    const line=[x,y,u,v];
    const bounds=[Math.min(x,u),Math.min(y,v),Math.max(x,u),Math.max(y,v)];
    const [l,b,r,t]=bounds;
    for(const z of rows){
      if(z!==row)must(z.x<l||z.x>r||z.y<b||z.y>t,"stub touches another pin "+ref+"."+n);
    }
    for(const j of jobs){
      const [L,B,U,V]=j.bounds;
      must(l>U||b>V||r<L||t<B,"stubs intersect "+ref+"."+n);
    }
    const kind=spec.classes[net];
    const angle=norm((kind==="BI"?0:kind==="Power"?90:270)-a);
    jobs.push({ref,n,net,kind,angle,line,bounds});
  }
  jobs.sort((a,b)=>a.ref.localeCompare(b.ref)||a.n.localeCompare(b.n));
  const A=eda.sch_PrimitiveAttribute;
  const getName=async c=>{
    const attrs=await A.getAll(id(c));
    return attrs.find(t=>t.getState_Key()==="Name"&&t.getState_Value()===c.getState_Net());
  };
  const count={...summary,pins:rows.length,stubs:jobs.length,unmarked:rows.length-jobs.length};
  if(mode==="preview"||mode==="connect"){
    must(!labels.length&&!wires.length,"existing labels or wires: do not repeat");
    if(mode==="preview")return {count,jobs};
    must(Array.isArray(input.reviewed)&&input.reviewed.length===jobs.length,"preview required");
    for(let i=0;i<jobs.length;i++){
      const a=jobs[i],b=input.reviewed[i];
      must(["ref","n","net","kind","angle"].every(k=>a[k]===b[k])&&a.line.every((n,j)=>eq(n,b.line[j])),"stale preview");
    }
    for(const j of jobs){
      await guard();
      const {kind,net,angle,line}=j;
      const label=kind==="BI"?await C.createNetPort(kind,net,line[2],line[3],angle,false):
                             await C.createNetFlag(kind,net,line[2],line[3],angle,false);
      must(label,"label creation failed "+j.ref+"."+j.n);
      must(await W.create(line),"wire creation failed "+j.ref+"."+j.n);
      const name=await getName(label);
      must(name,"missing Name "+j.ref+"."+j.n);
      const shown=await A.modify(id(name),{keyVisible:false,valueVisible:true});
      must(shown?.getState_ValueVisible()===true,"name hidden "+net);
    }
    await guard();
    const saved=await eda.sch_Document.save();
    must(saved===true,"check save result");
    return {count,saved};
  }
  must(labels.length===jobs.length&&wires.length===jobs.length,"unexpected flag/port/wire count");
  for(const j of jobs){
    const [x,y,u,v]=j.line;
    const found=labels.filter(t=>t.getState_Net()===j.net&&eq(t.getState_X(),u)&&eq(t.getState_Y(),v)
      && t.getState_ComponentType()===(j.kind==="BI"?"netport":"netflag"));
    must(found.length===1,"missing or duplicate label "+j.ref+"."+j.n);
    const name=await getName(found[0]);
    must(name?.getState_ValueVisible()===true,"hidden name "+j.net);
    const match=wires.filter(w=>{
      const line=w.getState_Line();
      if(!Array.isArray(line)||line.length!==4)return false;
      return [j.line,[u,v,x,y]].some(d=>d.every((a,i)=>eq(a,line[i])));
    });
    must(match.length===1,"wire geometry "+j.ref+"."+j.n);
  }
  await guard();
  if(eda.sch_Document.waitForAllDocsConsistent)
    must(await eda.sch_Document.waitForAllDocsConsistent()!==false,"wait for consistent document");
  const f=await eda.sch_ManufactureData.getNetlistFile("verify","JLCEDA");
  const exported=JSON.parse(await f.text());
  const devices=Object.values(exported.components);
  const pinMap=[],mismatch=[];
  for(const [ref,p] of refs){
    const hits=devices.filter(c=>c.props?.Designator===ref);
    must(hits.length===1&&hits[0].pinInfoMap,"netlist reference "+ref);
    const pins=hits[0].pinInfoMap;
    must(Object.keys(pins).length===Object.keys(p.pins).length,"unexpected pin count "+ref);
    for(const [n,net] of Object.entries(p.pins)){
      must(own(pins,n)&&own(pins[n],"net"),"missing exported pin "+ref+"."+n);
      must(String(pins[n].number??n)===n&&pins[n].netAmbiguous!==true,"ambiguous pin or number "+ref+"."+n);
      const value=pins[n].net;
      must(!pins[n].no_connect||!value,"wired NC "+ref+"."+n);
      const row=[ref,n,net,value];
      pinMap.push(row);
      if(net===null?value!==""&&value!==null:value!==net)mismatch.push(row);
    }
  }
  const drc=await eda.sch_Drc.check(true,false,true);
  await guard();
  return {count,labels:labels.length,wires:wires.length,pinMap,mismatch,
    netlistMatches:mismatch.length===0,otherRefs:devices.map(d=>d.props?.Designator).filter(r=>r&&!refs.has(r)),
    drc,clean:Array.isArray(drc)&&drc.length===0};
})
