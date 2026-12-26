"""Independent native, connectivity, material and geometry findings, with evidence gaps."""
from collections import Counter, defaultdict
from pathlib import Path

import circuits
from task import sch_level
from copper import copper, measured
from inputs import Invalid, load, require
from records import Capture, check_board, digest

DATA_ERRORS = (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError)


def summarize(item, stage):
    blockers, review, unknown = item["blockers"], item["review"], item["unknown"]
    n = item.get("native", {})
    for k in ("baseline","repeat","after","confirm","reopened"):
        if k in n and n[k].get("n") and k in ("baseline","repeat") and n.get("final",{}).get("n")==0:
            review.append("初检报错在重铺后消失，保留原始证据")
    last = n.get("final") or n.get("baseline")
    if last is not None:
        if last["n"]:
            if stage == "layout" and set(last["rules"])=={"No Connection"}:
                review.append("布局阶段待布线，仍有原生未连接项")
            else:
                blockers.append("原生 DRC 有未解决项")
        if last["rat"]:
            (review if stage=="layout" else blockers).append("存在未连接飞线")
    else:
        unknown.append("无有效原生 DRC")
    if n.get("planeRatlines"):
        blockers.append("目标铺铜网络仍有飞线，单独复核回流与孤岛")
    if n.get("unmatched"):
        review.append("有铜区未匹配到有效填充，需结合模块和母板核实")
    if not item.get("binding"):
        unknown.append("未绑定 PCB 版本，不自动配对")
    if item.get("parts")==0:
        unknown.append("PCB 无器件，不能作为成品验收")
    d = item.get("diff")
    if d:
        if d["schOnly"] or d["pcbOnly"]:
            blockers.append("原理图与 PCB 器件身份集合不同")
        if d["properties"]:
            blockers.append("同一器件的属性存在差异")
        if d["split"] or d["merged"] or d["ambiguous"]:
            blockers.append("端点分组异常或同脚多网")
        if d.get("ncDifferences"):
            review.append("明确 NC 标记有变化或缺失")
        if d["pins"]:
            review.append("引脚网络或空脚有差异，按端点分组复核网名")
        if d["multiplicity"] or any(d["duplicateRefs"].values()):
            review.append("核对重复位号和多重物理脚")
    sch = item.get("sch",{})
    if sch.get("checks"):
        (blockers if sch_level(sch["checks"])=="block" else review).append("原理图 DRC 有提示")
    if any(v["conflicts"] for v in item.get("materials",{}).values()):
        blockers.append("器件值与物料描述不一致")
    if any(v["unparsed"] for v in item.get("materials",{}).values()):
        review.append("部分阻容感数值或物料描述未能比较")
    if item.get("bom"):
        blockers.append("清单与工程物料字段不同")
    if any(m.get("delta") or m.get("unresolved") for m in item.get("modules",[])):
        review.append("复用块与实例需核对")
    p = item.get("physical",{})
    if p.get("duplicates"):
        review.append("有重复位号，仅按唯一器件 ID 配对")
    if p.get("unknown"):
        unknown.append("实脚读取或位号映射不完整")
    if any(p.get(k) for k in ("extra","missing","wrong")):
        blockers.append("实脚网络与 PCB 网表不一致")
    geo = item.get("geometry",{})
    if geo.get("outside"):
        blockers.append("存在板框外的焊盘中心")
    if geo.get("edgeOverlap"):
        review.append("部分焊盘外形越过板边")
    if not geo.get("outlineResolved"):
        review.append("无可解析板框，检查复用关系或复杂轮廓")
    if geo.get("bboxCandidates"):
        review.append("包络交叠，核对实物外形和装配")
    cu = item.get("copper",{})
    if cu.get("contacts"):
        if any("DRC" in c["source"] for c in cu["contacts"]):
            blockers.append("异网零间距接触")
        else:
            review.append("存在几何跨网候选，需回查原生铜")
    if cu.get("sameNet") or cu.get("bypass") or cu.get("isolationHits"):
        blockers.append("保护两侧或应隔离网络存在接触风险")
    if cu.get("unresolvedZero"):
        review.append("零间距对象未完全解析，保留原生条目")
    if cu.get("cannotMatch"):
        unknown.append("保护器件或隔离网络无法唯一定位")
    if cu.get("orphanCandidates"):
        review.append("未连接走线缺少同网器件焊盘")
    for key in ("unknown","blockers","review"):
        item[key] = list(dict.fromkeys(item[key]))
    item["status"] = status(item)


def status(item):
    if item["unknown"]:
        return "证据不全"
    if item["blockers"]:
        return "需处理"
    if item["review"]:
        return "需复核"
    return "已测项未见异常"


def modules(devices, library):
    groups = defaultdict(list)
    for uid, c in devices.items():
        p = c["props"]
        if p.get("Reuse Block"):
            groups[p["Reuse Block"],p.get("Group ID")].append((uid,c))
    result = []
    for (name,gid), comps in groups.items():
        record = dict(name=name, group=gid, size=len(comps), unresolved=[], delta=[])
        result.append(record)
        if len(library.get(name, [])) != 1 or not gid:
            record["unresolved"].append("缺少唯一模块定义或实例标识")
            continue
        base = library[name][0]
        record["sourceSize"] = len(base)
        # Expanded blocks can regenerate IDs. Require one-to-one identity evidence.
        used = set()
        for uid,c in comps:
            props = c["props"]
            device = props.get("Device")
            matches = [i for i,x in base.items() if device and x["props"].get("Device") == device]
            if uid in matches:
                matches = [uid]
            if len(matches)!=1 or matches[0] in used:
                record["unresolved"].append(circuits.ref(c))
                continue
            src = matches[0]
            used.add(src)
            for key in ("Value","Footprint","Manufacturer Part","Supplier Part","Add into BOM"):
                a,b = base[src]["props"].get(key), props.get(key)
                if a != b:
                    record["delta"].append([src,uid,circuits.ref(c),key,a,b])
        if len(used)!=len(base):
            record["unresolved"].append("定义与实例尚未逐件匹配")
    return result


def read_project(root, key, name, source_hash, persist, stage, intent, bom):
    first = Capture(root/"native"/"R1"/key,source_hash)
    project = dict(key=key, name=name, version=first.ver, initialCopyChanged=first.changed,
                   projectId=first.project, sourceHash=source_hash, boards=[], unknown=[],
                   unpairedSchematics=[], unpairedBoards=[])
    second, reopened = None, None
    candidates = [root/"native"/run/key for run in ("C2","C1")]
    try:
        second = Capture(next((p for p in candidates if (p/"tree.json").exists()),candidates[-1]),source_hash)
        first.match(second)
    except DATA_ERRORS as e:
        second = None
        project["unknown"].append(f"重铺副本未验证 {e}")
    if persist:
        try:
            reopened = Capture(root/"native"/"S1"/key,source_hash)
            first.match(reopened)
        except DATA_ERRORS as e:
            reopened = None
            project["unknown"].append(f"重开副本未验证 {e}")
    library, sheets = defaultdict(list), {}
    for sid, doc in first.by_type["sch"].items():
        try:
            devices, sch = first.schematic(sid)
            sheets[sid] = (sid, devices, sch)
            library[doc["name"]].append(devices)
            if not any(v.get("sch")==sid for v in first.bindings.values()):
                project["unpairedSchematics"].append(dict(name=doc["name"],parts=len(devices),sch=sch))
        except DATA_ERRORS as e:
            project["unknown"].append(f"原理图读取失败 {sid} {e}")
    project["unpairedBoards"] = [v for v in first.tree["b"] if not v.get("pcb")]
    if not first.by_type["pcbs"]:
        project["unknown"].append("工程没有 PCB 文档")
    if project["unpairedSchematics"] or project["unpairedBoards"]:
        project["unknown"].append("含未配板的原理图或无 PCB 的板，需确认用途")
    for uid,doc in first.by_type["pcbs"].items():
        binding = first.bindings.get(uid)
        sch = sheets.get(binding.get("sch")) if binding else None
        item = dict(pcb=doc["name"], uuid=uid, binding=binding, sourceStem=first.keys["pcb",uid],
                    unknown=list(project["unknown"]), blockers=[], review=[], native={}, materials={})
        project["boards"].append(item)
        if second:
            item["probeStem"] = second.keys["pcb",uid]
        if reopened:
            item["reopenedStem"] = reopened.keys["pcb",uid]
        try:
            g = first.get("pcb",uid,"geo")
            item.update(parts=len(g["components"]), tracks=len(g["Line"])+len(g["Arc"]),
                        vias=len(g["Via"]), pours=len(g["Pour"]))
            if g["errors"]:
                item["unknown"].append(f"PCB 几何读取异常 {g['errors']}")
            p = first.devices("pcb",uid)
            item["pinEvidence"]={"pcb":circuits.coverage(p)}
            item["materials"]["pcb"] = circuits.parts(p)
            item["physical"] = circuits.physical(g,p)
            if bom is not None and uid==intent.get("pcb"):
                item["bom"] = circuits.compare_bom(p,bom)
            if sch:
                _,s,item["sch"] = sch
                item["pinEvidence"]["sch"]=circuits.coverage(s)
                item["diff"] = circuits.compare(s,p)
                item["materials"]["sch"] = circuits.parts(s)
                item["modules"] = modules(s,library)
            elif binding:
                item["unknown"].append("板缺少可验证的原理图")
            for side,ev in item["pinEvidence"].items():
                if ev["incomplete"]:
                    item["unknown"].append(side+" 引脚或网络证据不完整，见 pinEvidence")
            rules = intent if uid==intent.get("pcb") else {}
            drc,outline = check_board(first,second,reopened,uid,g,item["native"],p,sch,item["unknown"])
            require_planes = rules.get("requireConnected", [])
            require(isinstance(require_planes,list) and all(isinstance(v,str) and v for v in require_planes),
                    "requireConnected 应为网名列表")
            ground = {q["Net"] for q in g["Pour"] if (q.get("Net") or "").upper() in {"GND","AGND","DGND","PGND"}}
            names = {p.get("Net") for p in g["Pad"]+g["Line"]+g["Pour"]}
            if set(require_planes)-names:
                item["unknown"].append("无法定位要求连通的网络 "+str(sorted(set(require_planes)-names)))
            final = item["native"].get("final") or item["native"]["baseline"]
            item["native"]["planeRatlines"] = {k:v for k,v in final["nets"].items() if k in ground.union(require_planes)}
            item["copper"] = copper(g,drc,rules)
            item["geometry"] = measured(g,outline)
        except DATA_ERRORS as e:
            item["unknown"].append(f"采集或解析不完整 {e}")
        summarize(item,stage)
    return project


def verify_snapshot(root,plan):
    folder = root/"source"
    from inputs import hash_file,check_local
    files = {f.relative_to(folder).as_posix():f for f in folder.rglob("*") if f.is_file()}
    require(sorted(files)==sorted(plan["files"]), "冻结副本文件集合不一致")
    for k,f in files.items():
        check_local(f)
        require(hash_file(f)==plan["files"][k], "冻结副本校验失败 "+k)
    import hashlib,json
    require(hashlib.sha256(json.dumps(plan["files"],sort_keys=True).encode()).hexdigest()==plan["digest"],
            "采集清单摘要不一致")


def analyze(root, stage="review", intent=None, bom=None):
    root = Path(root)
    intent = intent or {}
    require(isinstance(intent, dict) and not set(intent)-{"pcb","protect","isolate","requireConnected"}, "未知检查意图字段")
    require(isinstance(intent.get("protect",{}),dict) and isinstance(intent.get("isolate",[]),list),
            "缺少合法 protect / isolate")
    result = {"stage":stage,"unknown":[],"projects":[],"format":[]}
    if (root / "snapshot.json").exists():
        plan = load(root/"snapshot.json")
        if plan.get("scope"):
            from scope import verify_scope
            verify_scope(plan,plan["scope"]["pcb"])
            result["scope"]=plan["scope"]
        verify_snapshot(root,plan)
        jobs = [("project",plan["file"],plan["digest"],plan["persist"])]
        if plan["file"].lower().endswith(".eprj3"):
            format_rows = load(root/"format.json")
            expected = {k for k in plan["files"] if k.lower().endswith((".esch2",".epcb2",".epan2"))}
            require(expected == {q["file"] for q in format_rows} and len(expected)==len(format_rows),
                    "格式检查文档集合不完整")
            for q in format_rows:
                r = q.get("result",{})
                ok = r.get("ok") is True and r.get("summary",{}).get("error")==0
                errors = [a for a in r.get("problems",[]) if a.get("severity")=="error"]
                result["format"].append({"file":q["file"],"ok":ok,"summary":r.get("summary"),
                    "errorTypes":dict(Counter(a.get("code","?") for a in errors)),
                    "signature":digest(sorted(digest([a.get(k) for k in ("code","type","docType","field","fileLine")]) for a in errors))})
                if not ok:
                    result["unknown"].append("格式校验未通过 "+q["file"])
    else:
        catalog = load(root/"catalog.json")
        jobs = [(k,v["file"],None,False) for k,v in catalog.items() if v["file"].lower().endswith(".eprj2")]
        require(all(Path(k).name==k and k not in (".","..") and k for k,_,_,_ in jobs), "非法样本标识")
        result["excluded"] = [v["file"] for v in catalog.values() if not v["file"].lower().endswith(".eprj2")]
        require(not intent and bom is None, "历史多工程不按单个文档 UUID 指派 BOM 或意图")
    require(jobs, "没有可复核的有效工程")
    result["input"] = str(root.resolve())
    for key,name,source_hash,persist in jobs:
        try:
            project = read_project(root,key,name,source_hash,persist,stage,intent,bom)
            result["projects"].append(project)
            result["unknown"].extend(key+" "+s for s in project["unknown"])
        except DATA_ERRORS as e:
            result["unknown"].append(f"{key} 无法完成检查 {e}")
    boards = [b for x in result["projects"] for b in x["boards"]]
    if result.get("scope"):
        require(len(boards)==1 and boards[0]["uuid"]==result["scope"]["pcb"], "采集目标与单板清单不符")
    if intent or bom is not None:
        require(intent.get("pcb") and sum(b["uuid"]==intent["pcb"] for b in boards)==1, "请用 pcb 指定唯一 PCB UUID")
    if not boards:
        result["unknown"].append("没有可核对的板")
    if stage=="release":
        result["unknown"].append("尚需独立验证生产文件、装配版本和实际交付包，板级检查不放行")
    result["counts"] = dict(Counter(b["status"] for b in boards))
    result["boardCount"] = len(boards)
    result["exit"] = (2 if result["unknown"] or any(b["unknown"] for b in boards)
                      else 1 if any(b["blockers"] or b["review"] for b in boards) else 0)
    return result
