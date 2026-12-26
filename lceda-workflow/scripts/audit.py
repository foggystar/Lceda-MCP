"""LCEDA Pro audit. Only a verified independent working copy can be saved by this tool."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

import archive
import circuits
from scope import selected, verify_scope
from diagnose import analyze
from inputs import capture, inventory, load, prepare_output, project_path, require, snapshot, write


def safe(s):
    return str(s).replace("|", "∣").replace("\n", " ").replace("\r", "").replace("<", "＜").replace(">", "＞").replace("\x60","ˋ")


def headline(row):
    return (row["binding"] or {}).get("name","未绑定")+" / "+row["pcb"]


def material_lines(origin, fields):
    notes = [f"- {origin}阻容感　已比较 {fields['compared']} / {fields['passives']} 件，发现 {len(fields['conflicts'])} 件字段冲突。"]
    if fields["unparsed"]:
        notes.append("- 缺少可比数值或描述　"+safe("、".join(fields["unparsed"])))
    for m in fields["conflicts"]:
        notes.append(f"- {origin} {safe(m['ref'])}　设计值 {safe(m['value'])}，物料描述 {safe(m['desc'])}。核对实际选型和 BOM。")
    return notes


def bom_lines(findings):
    lines = [f"- 外部 BOM　{len(findings)} 项差异"]
    for diff in findings:
        lines.append("  - "+safe(" / ".join(str(v) for v in diff)))
    return lines


def delta_lines(d):
    lines = [f"- 共享器件 ID {d['common']}，引脚差异 {len(d['pins'])}，同成员异名 {len(d['sameMembersRenamed'])} 组，拆分或合并 {len(d['split'])+len(d['merged'])} 组。"]
    for x in d.get("ncDifferences",[]):
        lines.append(f"- NC 标记差异　{safe(x['uid'])} {safe(x['pin'])}　{safe(x['expected'])} → {safe(x['actual'])}")
    for v in d["properties"]:
        for k,(old,new) in v["delta"].items():
            lines.append(f"- {safe(v['ref'])} ({safe(v['uid'])})　{safe(k)}　{safe(old)} → {safe(new)}")
    for k,label in (("schOnly","仅第一份"),("pcbOnly","仅第二份")):
        if d[k]:
            lines.append("- "+label+"　"+safe("、".join(x["ref"]+" ("+x["uid"]+")" for x in d[k])))
    return lines


def describe(r):
    lines = ["# 嘉立创工程复核", "", "本次检查覆盖已有文档。未核验完整制造资料、实物装配、电气额定值或全部铜岛通断。", ""]
    if "structure" in r:
        v = r["structure"]
        lines += ["**仅结构检查**　未升级工程，未取得原生 DRC、飞线或实际铜连通结论。", ""]
        if "documents" in v:
            for q in v["documents"]:
                lines.append(f"- {safe(q['name'])}　图侧位号 {q['schRefs']}，PCB 器件 {q['parts']}，共享 ID {q['commonIds']}，外层 LINE/ARC {q['outerLines']}，外层 POLY {q['copperPoly']}")
                for block in q["blocks"]:
                    lines.append(f"  - {safe(block['ref'])} 关联 {len(block['members'])} 个 PCB 成员。")
                if not q["board"]:
                    lines.append("  - 未绑定文档，不能按名称选择原理图。")
        else:
            lines.append(f"归档中识别到 {v['uniquePcb']} 个 PCB 文档标识。未合并原子日志或删除记录。")
        return lines
    if "net" in r:
        lines.append("只比较给定的网表和属性。没有打开工程、访问其他板或检查铜几何。")
        for side in ("pinEvidence","otherPinEvidence"):
            q=r["net"].get(side)
            if q:
                lines.append(f"- {side}　逻辑脚 {q['logicalPins']}，明确 NC {len(q['explicitNC'])}，空网络未标 NC {len(q['unmarked'])}，歧义 {len(q['ambiguous'])}，未知网络 {len(q['unknownNet'])}。")
        check=r["net"].get("intent")
        lines.append("独立设计意图　"+(check["status"] if check else "未提供，无法证明预期引脚齐全。"))
        if check:
            if check.get("reason"):
                lines.append("- "+safe(check["reason"]))
            for key,title in (("wrongNet","网络不符"),("ncDifferences","NC 标记差异"),("missing","缺失引脚"),
                              ("extra","额外引脚"),("physicalPadAssignmentFindings","焊盘网络"),
                              ("physicalPadInventoryDifferences","物理焊盘数量")):
                for row in check.get(key,[]):
                    lines.append("- "+title+"　"+safe(row.get("ref",""))+"."+safe(row.get("pin",""))+
                                 "　"+safe(json.dumps(row,ensure_ascii=False)))
        lines.extend(material_lines("第一份网表",r["net"]["materials"]))
        if r["net"].get("duplicateRefs"):
            lines.append("- 重复位号　"+safe("、".join(r["net"]["duplicateRefs"])))
        if r["net"].get("diff"):
            lines.extend(material_lines("第二份网表",r["net"]["otherMaterials"]))
            lines.extend(delta_lines(r["net"]["diff"]))
        if "bom" in r["net"]:
            lines.extend(bom_lines(r["net"]["bom"]))
        lines.append("完整差异与未覆盖项见 report.json。")
        return lines
    lines += [f"检查阶段 {r['stage']}，覆盖 {r['boardCount']} 份 PCB 文档。", "",
              "数字依次表示官方 DRC 条目和飞线。复测为第二套副本的结果，空缺项用破折号表示。", ""]
    if r.get("scope"):
        lines.append("仅核查 PCB "+safe(r["scope"]["pcb"])+" 与其绑定原理图。使用筛选后的索引，不代表原工程全局设置、其余板或全工程验证通过。")
    if r.get("excluded"):
        lines.append(f"只回放 {len(r['projects'])} 个原生工程。清单中另有 {len(r['excluded'])} 个旧版、归档或历史样本，仅列明文件名，未做原生复测。")
        lines.append(safe("、".join(r["excluded"])))
    if r["unknown"]:
        lines.extend("- "+safe(s) for s in r["unknown"])
    if r["format"]:
        lines.append(f"原生格式检查 {len(r['format'])} 份文档，其中 {sum(not a['ok'] for a in r['format'])} 份未通过。")
        groups = Counter(q["signature"] for q in r["format"] if not q["ok"])
        for sig,count in groups.items():
            sample = next(q for q in r["format"] if q["signature"]==sig and not q["ok"])
            lines.append(f"- {count} 份文档有相同的格式报错特征。样本 {safe(sample['file'])}　"+safe(sample["errorTypes"])+"。分开核对源文档基线和本轮增量。")
    def pair(d):
        return f"{d['n']} / {d['rat']}" if d else "—"
    for project in r["projects"]:
        lines.extend(["", "## "+safe(project["name"]), "",
                      "|板 / PCB|器件|初检|副本复测|重开|结论|",
                      "|---|---:|---:|---:|---:|---|"])
        for b in project["boards"]:
            n = b["native"]
            lines.append(f"|{safe(headline(b))}|{b.get('parts','—')}|{pair(n.get('baseline'))}|{pair(n.get('final'))}|{pair(n.get('reopened'))}|{b['status']}|")
        for b in project["boards"]:
            lines += ["","### "+safe(headline(b)), "", "PCB UUID　"+safe(b["uuid"]),""]
            for tag,k in [("证据不全","unknown"),("待处理","blockers"),("复核","review")]:
                if b[k]:
                    lines.append("- "+tag+"　"+safe("、".join(b[k])))
            n = b["native"]
            if n.get("final",{}).get("rules"):
                lines.append("- DRC　"+"、".join(safe(k)+" × "+str(v) for k,v in n["final"]["rules"].items()))
            if n.get("planeRatlines"):
                lines.append("- 目标连通网络仍有飞线　"+safe(n["planeRatlines"]))
            if n.get("unmatched"):
                lines.append("- 填充待核　"+safe(n["unmatched"]))
            if n.get("persistence"):
                lines.append("- 重开复验　"+("已比对数据一致" if all(n["persistence"].values()) else safe(n["persistence"])))
            d = b.get("diff",{})
            if d:
                lines.append(delta_lines(d)[0])
                for k,title in [("schOnly","仅原理图"),("pcbOnly","仅 PCB")]:
                    if d[k]:
                        lines.append("- "+title+"　"+"、".join(safe(v["ref"])+" ("+safe(v["uid"])+")" for v in d[k]))
                for delta in d["properties"][:15]:
                    for name,(a,z) in delta["delta"].items():
                        lines.append(f"- 属性　{safe(delta['ref'])} ({safe(delta['uid'])})　{safe(name)}　{safe(a)} → {safe(z)}")
            for source, v in b["materials"].items():
                if v["passives"]:
                    lines.extend(material_lines("原理图" if source=="sch" else "PCB",v))
            if "bom" in b:
                lines.extend(bom_lines(b["bom"]))
            for v in b.get("physical",{}).get("duplicates",[]):
                lines.append(f"- 重复位号 {safe(v['ref'])}　图元 {safe(v['id'])}，器件 ID {safe(v['uid'] or '未读到，无法消歧')}。")
            if b.get("physical",{}).get("wrong"):
                lines.append("- 实脚网名差异　"+safe(b["physical"]["wrong"][:10]))
            sch = b.get("sch",{})
            if sch.get("checks"):
                issues = Counter(q["rule"] for q in sch["checks"])
                lines.append("- 原理图检查　"+safe(dict(issues)))
            geom = b.get("geometry",{})
            for ref in sorted({q["ref"] for q in geom.get("outside",[])}):
                pads = [q for q in geom["outside"] if q["ref"]==ref]
                lines.append(f"- 越界　{safe(ref)} 有 {len(pads)} 个焊盘中心在板外，最近 {min(v['distanceMm'] for v in pads):.3f} mm。先确认结构位置和板框。")
            if geom.get("bboxCandidates"):
                lines.append(f"- 包络候选 {len(geom['bboxCandidates'])} 对。结合层面、焊盘距离及真实本体复核，不能据此判短路。")
            cu = b.get("copper",{})
            for label, contacts in cu.get("bypass",{}).items():
                lines.append("- 保护路径　"+safe(label)+" 两侧存在跨网接触候选，先核实保护前后的铜。涉及 "+
                             safe("、".join(sorted({q["objects"][0]+" / "+q["target"] for q in contacts}))))
            for q in sorted(cu.get("contacts",[]),key=lambda x:(not x["target"].startswith("F"),x["objects"]))[:8]:
                lines.append("- 异网接触　"+safe(q["objects"][0])+" ↔ "+safe(q["target"])+"　"+safe(" / ".join(q["nets"]))+"　"+safe(q["source"]))
            if cu.get("unresolvedZero"):
                lines.append(f"- 原生零间距仍有 {len(cu['unresolvedZero'])} 对对象未解析，按图元 ID 回查。")
            if cu.get("orphanCandidates"):
                lines.append("- 未连接且无同网器件焊盘的走线　"+safe(sorted({v["net"] for v in cu["orphanCandidates"]})))
    lines += ["", "完整数据见 report.json。位置以 PCB mil 记录，带 Mm 的距离为毫米。原生记录保留在采集目录。"]
    return lines


def net_mode(args):
    def native(f):
        obj = load(f)
        require(isinstance(obj,dict) and obj.get("ok",True) is True and not obj.get("error")
                and not obj.get("errors"),"网表包含导出异常，不能据此判定")
        if "nets" in obj:
            require(obj.get("kind") in ("sch","pcb") and obj.get("id") and obj.get("errors")=={},
                    "包装网表缺少可信文档身份或回执")
        return obj.get("nets",obj)
    raw=native(args.netlist)
    s=circuits.normalize(raw)
    data = {"materials":circuits.parts(s), "parts":len(s)}
    data["pinEvidence"]=circuits.coverage(s)
    incomplete=data["pinEvidence"]["incomplete"]
    data["independentPinsVerified"]=False
    data["duplicateRefs"] = [label for label,count in Counter(map(circuits.ref,s.values())).items() if count>1]
    findings = bool(data["duplicateRefs"] or data["materials"]["conflicts"] or data["materials"]["unparsed"])
    if args.compare:
        second=native(args.compare)
        p = circuits.normalize(second)
        data["otherPinEvidence"]=circuits.coverage(p)
        incomplete |= data["otherPinEvidence"]["incomplete"]
        require(p, "对照网表为空")
        d = circuits.compare(s,p)
        data["diff"] = d
        data["otherMaterials"] = circuits.parts(p)
        findings |= bool(any(d[k] for k in ("schOnly","pcbOnly","pins","properties","multiplicity","ambiguous","ncDifferences","split","merged"))
                         or any(d["duplicateRefs"].values()) or data["otherMaterials"]["conflicts"] or data["otherMaterials"]["unparsed"])
    if getattr(args,"expected",None):
        expected = Path(args.expected).resolve(strict=True)
        require(not expected.samefile(args.netlist),"独立预期不可来自待检文件自身")
        expected_obj = load(expected)
        require(isinstance(expected_obj,dict) and not expected_obj.get("error") and
                not expected_obj.get("errors") and expected_obj.get("ok",True) is True,"预期清单无效")
        if data["pinEvidence"]["incomplete"] or data["duplicateRefs"]:
            incomplete=True
            data["intent"]={"status":"UNVERIFIED","passed":False,"reason":"实际网络未知或位号歧义，不能用位号验收"}
        else:
            data["intent"]=circuits.independent(expected_obj,raw,getattr(args,"require_physical",False))
        data["independentPinsVerified"]=data["intent"]["passed"]
        findings |= not data["intent"]["passed"]
    elif getattr(args,"require_physical",False):
        raise ValueError("物理焊盘检查需要 --expected")
    if args.bom:
        data["bom"] = circuits.compare_bom(s,circuits.read_bom(args.bom))
        findings |= bool(data["bom"])
    return {"net":data, "stage":"schematic", "exit":2 if incomplete else int(findings)}


def options(args):
    intent = load(args.intent) if args.intent else {}
    uid = args.pcb or args.intent_pcb
    if uid:
        require(intent.get("pcb",uid)==uid, "指定的 PCB UUID 冲突")
        intent["pcb"] = uid
    require(not args.bom and not intent or intent.get("pcb"), "BOM 或路径意图需指定目标 pcb UUID")
    return dict(stage=args.stage,intent=intent,bom=circuits.read_bom(args.bom) if args.bom else None)


def run(args):
    if args.action == "net":
        obj = net_mode(args)
        out = Path(args.out).resolve()
        out.mkdir(parents=True,exist_ok=False)
    elif args.action == "replay":
        root = Path(args.capture).resolve(strict=True)
        if args.pcb:
            verify_scope(load(root/"snapshot.json"),args.pcb)
        out = prepare_output(args.out, root)
        obj = analyze(root, **options(args))
    else:
        if args.task:
            from task import validate
            contract=load(args.task)
            validate(contract)
            access=contract["source_access"]
            if contract["destination"] in ("copy","new_project"):
                require(contract["target"].get("pcb")==args.pcb and args.pcb,"只采集获准的新板")
                expected=contract["target"]["path"]
            else:
                require(access in ("board","project"),"源范围不允许整板采集")
                expected=contract["source"]
                if access=="board":
                    require(args.pcb and args.pcb==contract["target"].get("pcb"),"目标 PCB 与任务不符")
            require(Path(expected).resolve()==Path(args.project).resolve(),"工程路径与任务不符")
        require(args.pcb or args.all or args.intent_pcb, "请指定 --pcb UUID 限读或 --all 全工程采集")
        p = project_path(args.project)
        opts = options(args)
        native = p.suffix.lower() in (".eprj3",".eprj2")
        require(native or not (args.persist_copy or opts["intent"] or args.bom),
                "旧版和归档只提供结构检查")
        subset = selected(p,args.pcb) if args.pcb else None
        original = subset[0] if subset else inventory(p)
        out = prepare_output(args.out, p)
        unchanged = False
        try:
            snapshot(p,out,original,args.persist_copy,subset)
            if native:
                capture(out)
                obj = analyze(out,**opts)
            else:
                src = out/"source"/p.name
                reader = archive.v2 if p.suffix.lower()==".eprj" else archive.epro2
                obj = {"structure":reader(src),"exit":2}
        finally:
            unchanged = (selected(p,args.pcb)[0] if subset else inventory(p))==original
            write(out/"integrity.json",dict(unchanged=unchanged,files=len(original)))
            require(unchanged,"源文件在采集期间发生变化，结果不可作为稳定基线")
        obj["unchanged"] = unchanged
    obj["manufacturingVerified"] = False
    write(out/"report.json",obj)
    with (out/"report.md").open("x",encoding="utf-8") as dest:
        dest.write("\n".join(describe(obj))+"\n")
    print(json.dumps({"report":str(out/"report.md"),"status":obj.get("counts"),"exit":obj["exit"]},ensure_ascii=False))
    return obj["exit"]


def main():
    ap = argparse.ArgumentParser(description="嘉立创专业版副本审查与离线复核。0 已测项无发现，1 有发现，2 结构检查、证据不全或执行失败。")
    modes = ap.add_subparsers(dest="action",required=True)
    for mode,title in (("scan","审查单个工程的新副本"),("replay","只读已有 MCP 采集数据"),("net","仅比较指定网表文件")):
        sub = modes.add_parser(mode,help=title)
        sub.add_argument("--out",required=True,help="新的独立输出目录")
        sub.add_argument("--bom",help="UTF-8 CSV，按 Designator 唯一匹配")
        if mode=="net":
            sub.add_argument("netlist")
            sub.add_argument("--compare",help="相同身份的第二份原生网表")
            sub.add_argument("--expected",help="针对第一份网表的独立设计预期，位号须唯一")
            sub.add_argument("--require-physical",action="store_true",help="核查 physicalPads 清单")
            continue
        sub.add_argument("--stage",choices=["review","layout","routing","release"],default="review")
        sub.add_argument("--intent",help="包含 pcb、protect、isolate 的本地 JSON")
        scope = sub.add_mutually_exclusive_group()
        scope.add_argument("--pcb",help="只读索引、指定 PCB 及绑定原理图组，限 .eprj3 或其单板快照")
        scope.add_argument("--intent-pcb",help="全工程读取，只有 BOM 和保护意图按此 PCB UUID 应用")
        if mode=="scan":
            sub.add_argument("project")
            sub.add_argument("--task",help="依据任务校验访问范围与精确路径")
            scope.add_argument("--all",action="store_true",help="允许采集整工程、所有板和原理图")
            sub.add_argument("--persist-copy",action="store_true",help="只保存重铺副本，关闭重开后再复核")
        else:
            sub.add_argument("capture")
    args = ap.parse_args()
    if any(v is not None and not v.strip() for v in (getattr(args,"pcb",None),getattr(args,"intent_pcb",None))):
        ap.error("缺少有效 PCB UUID")
    try:
        return run(args)
    except Exception as e:
        print("检查未完成　"+str(e),file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
