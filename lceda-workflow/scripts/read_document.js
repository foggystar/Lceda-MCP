const {kind,id,project,phase,persist}=__CLI__.args;
const wait=n=>new Promise(r=>setTimeout(r,n));
const c=eda.dmt_EditorControl;
const doc=()=>eda.dmt_SelectControl.getCurrentDocumentInfo();
const guard=async()=>{
 let d=await doc();
 if(d?.tabId!==tab||d?.uuid!==id||d.parentProjectUuid!==project)throw Error("document mismatch");
 return d;
};
if((await eda.dmt_Project.getCurrentProjectInfo())?.uuid!==project)throw Error("wrong project");
const tab=await c.openDocument(id);
if(!tab||!await c.waitForDocumentReady(tab,45000))throw Error('tab not ready');
for(let n=0;n<24;n++){if((await doc())?.tabId===tab)break;await wait(120)}
await guard();
if(kind==='sch'&&eda.sch_Document.waitForAllDocsConsistent&&await eda.sch_Document.waitForAllDocsConsistent()===false)throw Error('sheet not consistent');
await wait(350);
const errors={};
const take=async(k,fn)=>{
 try{return await fn()}catch(e){errors[k]=String(e).slice(0,300);return null}
};
const get=(t,k)=>t['getState_'+k]?.()??t[k[0].toLowerCase()+k.slice(1)];
const pick=(t,keys)=>Object.fromEntries(keys.split(' ').map(k=>[k,get(t,k)]));
const nets=async()=>{
 const f=await eda[kind+'_ManufactureData'].getNetlistFile("audit","JLCEDA");
 const raw=JSON.parse(await f.text());
 if(!raw.components)throw Error("missing components");
 return raw;
};
const out={id,kind,errors};
if(phase==='probe'){
out.outline=await take("outline",async()=>(await eda.pcb_PrimitivePolyline.getAll()).filter(t=>get(t,'Layer')===11).map(t=>({...pick(t,'PrimitiveId Layer LineWidth'),points:t.getState_Polygon().getSource()})));
out.pours=await take('pours',async()=>(await eda.pcb_PrimitivePour.getAll()).map(t=>({...pick(t,'PrimitiveId Net Layer PourPriority PourName'),shape:t.getState_ComplexPolygon()?.getSource()})));
const snap=async()=>({
  fills:(await eda.pcb_PrimitivePoured.getAll()).map(t=>({...pick(t,'PourPrimitiveId Layer PrimitiveId'),count:t.getState_PourFills()?.length})),
  drc:await eda.pcb_Drc.checkDetailed(),
  rat:await eda.pcb_Document.getRatlines({limit:1000}),
  state:await take('status',()=>eda.pcb_Document.getCalculatingRatlineStatus()),
  canvas:typeof eda.pcb_Document.getCanvasUpdateCalculationStatus==='function'?await take('canvas',()=>eda.pcb_Document.getCanvasUpdateCalculationStatus()):null
});
out.before=await snap();
if(out.pours?.length){
 await guard();
 if((await eda.dmt_Project.getCurrentProjectInfo())?.uuid!==project)throw Error("wrong project");
 out.rebuilt=await take("rebuild",async()=>(await eda.pcb_PrimitivePour.rebuildAllCopperRegions())?.length);
 await wait(950);
 await guard();out.after=await snap();
 await wait(850);await guard();out.confirm=await snap();
 if(persist && Number.isInteger(out.rebuilt) && Object.keys(errors).length===0){
  await guard();
  out.saved=await take('save',()=>eda.pcb_Document.save());
  await wait(600);
 }
}

}else if(phase==='drc'){
 out.drc=await take('drc',()=>kind==='pcb'?eda.pcb_Drc.checkDetailed():eda.sch_Drc.check(true,false,true));
 if(kind==='pcb')out.rat=await take('rat',()=>eda.pcb_Document.getRatlines({limit:1000}));
}else if(phase==='net'){
 out.nets=await take("nets",nets);
}else if(kind==='sch'){
 const C=eda.sch_PrimitiveComponent;
 out.components=(await C.getAll()).map(t=>pick(t,'PrimitiveId Designator ComponentType X Y Rotation Mirror AddIntoPcb AddIntoBom SupplierId ManufacturerId Name Net SubPartName'));
 out.wires=await take('wires',async()=>(await eda.sch_PrimitiveWire.getAll()).map(w=>pick(w,'PrimitiveId Net Line')));
 out.rects=await take('rects',async()=>(await eda.sch_PrimitiveRectangle.getAll()).map(w=>pick(w,'TopLeftX TopLeftY Width Height')));
 out.texts=await take('texts',async()=>(await eda.sch_PrimitiveText.getAll()).map(w=>pick(w,'X Y Content Rotation')));
}else{
 const C=eda.pcb_PrimitiveComponent;
 out.components=[];
 for(const t of await C.getAll()){
  const o=pick(t,"PrimitiveId UniqueId Designator Layer X Y Rotation PrimitiveLock Name Footprint SupplierId ManufacturerId");
  const cid=o.PrimitiveId;
  o.box=await take('bbox '+cid,()=>eda.pcb_Primitive.getPrimitivesBBox([cid]));
  o.pads=await take("pads "+cid,async()=>(await C.getAllPinsByPrimitiveId(cid)).map(pin=>pick(pin,'PadNumber Layer X Y Rotation Net Pad Hole')));
  out.components.push(o);
 }
 for(const [t,keys] of Object.entries({
 Line:'PrimitiveId Net Layer StartX StartY EndX EndY LineWidth',Arc:'PrimitiveId Net Layer StartX StartY EndX EndY ArcAngle LineWidth',
 Via:'PrimitiveId X Y Diameter HoleDiameter Net',Pour:'PrimitiveId Layer Net PourName PreserveSilos PourFillMethod',Pad:'PrimitiveId X Y Rotation Layer PadNumber Net Pad Hole',
 String:'PrimitiveId X Y Layer Text FontSize LineWidth',Region:'PrimitiveId Layer RegionType',Fill:'PrimitiveId Layer Net'})){
  out[t]=await take(t,async()=>(await eda['pcb_Primitive'+t].getAll()).map(v=>pick(v,keys)));
 }
 out.fills=await take('filled',async()=>(await eda.pcb_PrimitivePoured.getAll()).map(t=>({...pick(t,'PourPrimitiveId Layer'),count:t.getState_PourFills()?.length})));
 out.tags=await take('labels',async()=>(await eda.pcb_PrimitiveAttribute.getAll()).filter(x=>x.getState_Key()==='Designator').map(t=>pick(t,'ParentPrimitiveId X Y Rotation Value ValueVisible Layer FontSize LineWidth')));
}
await guard();
return out;
