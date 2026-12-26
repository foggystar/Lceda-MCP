"""Validate the active task against a freshly observed operation or saved evidence."""
from pathlib import Path
import argparse
import json
import sys
from inputs import load, loads, require

ACTIONS = {
    "review": set(),
    "schematic": {"place","connect","edit_sch","create_sch"},
    "layout": {"import_sch","outline","move","pour","tidy","create_pcb","add_pcb"},
    "routing": {"route","via","pour","move","silk"},
    "release": set(),
}
OPTIONS = {"add_pcb":"add_pcb","move":"move","tidy":"tidy","pour":"pour","via":"vias","route":"route",
           "silk":"silk","outline":"outline","import_sch":"import_sch"}
KEYS = ("stage","source_access","source","destination","target","writer","allow","locked")
WRITERS = {"official_mcp","official_cli","gateway","agent","eprj3","none"}


def label(x):
    return isinstance(x,str) and x==x.strip() and bool(x)


def identity(target, kind):
    keys = ["path","project"] + (["schematic","page"] if kind=="sch" else ["board","pcb"])
    require(isinstance(target,dict) and all(label(target.get(k)) for k in keys),"工程或文档身份不全")
    p=Path(target["path"])
    require(p.is_absolute() and p.suffix.lower() in (".eprj3",".eprj2"), "请使用工程索引绝对路径")
    return {k:(str(p.resolve()).casefold() if k=="path" else target[k]) for k in keys}


def same_target(expected,actual,kind):
    require(identity(expected,kind)==identity(actual,kind),"路径、工程或文档 UUID 不一致")


def validate(task):
    require(isinstance(task,dict) and set(task)-{"limits"}==set(KEYS),"任务字段应为 "+", ".join(KEYS))
    stage,src,dest=task["stage"],task["source_access"],task["destination"]
    require(stage in ACTIONS and src in ("none","schematic_only","board","project","files"),"未知阶段或读取范围")
    require(dest in ("none","new_project","copy","original") and task["writer"] in WRITERS,"未知写入端或目标")
    require(isinstance(task["locked"],list) and all(map(label,task["locked"])),"锁定对象需为数组")
    flags=task["allow"]
    require(isinstance(flags,dict) and not set(flags)-set(OPTIONS.values())-{"original","sch","create"}
            and all(type(v) is bool for v in flags.values()),"写入许可必须显式使用布尔值")
    granted={k for k,v in flags.items() if v}
    if stage in ("review","release") or dest=="none":
        require(not granted and dest=="none" and task["writer"]=="none","只读阶段不能写入设计")
    if dest!="none":
        require(task["writer"]!="none","未指定唯一写入端")
        require(dest!="original" or flags.get("original"),"没有原件写入许可")
        require(not flags.get("tidy") or flags.get("move"),"整理需要移动许可")
        allowed={OPTIONS[k] for k in ACTIONS[stage] if k in OPTIONS}|{"original","create"}
        if stage=="schematic":allowed.add("sch")
        require(granted<=allowed,"本阶段不支持该写入许可")
        if task["writer"]=="gateway":
            require(not granted.intersection({"create","add_pcb"}),
                    "Gateway 当前文档预检仅适用于已绑定的现有文档")
        if task["writer"]=="eprj3":
            require(dest=="new_project" and granted=={"create"} and stage in ("layout","schematic"),
                    "文件构建仅限新建阶段，禁止重建已有工程")
        target=task["target"]
        if flags.get("add_pcb"):
            require(granted-{"original"}=={"add_pcb"} and not target.get("pcb")
                    and all(label(target.get(k)) for k in ("project","board","path"))
                    and Path(target["path"]).suffix.lower()==".eprj3","新增 PCB 前需绑定空板，单独规划创建")
        elif not flags.get("create") or granted-{"create"}:
            identity(target,"sch" if stage=="schematic" else "pcb")
        require(isinstance(target,dict) and label(target.get("path")) and Path(target["path"]).is_absolute(),
                "目标目录未明确")
        if src=="schematic_only" and stage!="schematic":
            require(dest in ("new_project","copy"),"不能从限读原理图转为读取原板")
        if src!="none":
            require(label(task["source"]) and Path(task["source"]).is_absolute(),"必须绑定来源绝对路径")
            source=Path(task["source"]).resolve()
            dst=Path(target["path"]).resolve()
            if dest=="original":
                require(dst==source,"写入原件的路径不一致")
            else:
                folder=source.parent if source.suffix.lower()==".eprj3" else source
                require(dst!=source and not dst.is_relative_to(folder),"副本必须独立于原工程目录")
        require(dest!="original" or src in ("board","project","schematic_only"),"无原工程授权")
    limits=task.get("limits",{})
    require(isinstance(limits,dict) and set(limits)<={"movable","pours","schematic","nets"},"未知约束字段")
    if flags.get("move"):
        refs=limits.get("movable")
        require(isinstance(refs,list) and refs and all(map(label,refs)) and len(set(refs))==len(refs)
                and not set(refs).intersection(task["locked"]), "必须声明互不冲突的可动件和锁定件")
    if flags.get("pour"):
        pairs=limits.get("pours")
        require(isinstance(pairs,list) and pairs and all(isinstance(q,list) and len(q)==2 and label(q[0])
              and type(q[1]) is int and q[1]>0 for q in pairs),"需根据实测声明可铺铜的网络与层组合")
    if flags.get("import_sch") or flags.get("add_pcb"):
        require(label(limits.get("schematic")),"需要绑定原理图 UUID")
    if flags.get("route") or flags.get("vias"):
        nets=limits.get("nets")
        require(isinstance(nets,list) and nets and all(map(label,nets)),"需声明可改网络")
    return stage


def check(task,event):
    stage=validate(task)
    op=event["action"]
    require(op in ACTIONS[stage],"阶段禁止操作 "+str(op))
    require(task["destination"]!="none" and task["writer"]==event.get("writer")!="none","未授权写入端")
    require(not event.get("uncertain") and not event.get("force"),"状态不明或强制重建，先回读")
    limits=task.get("limits",{})
    if op=="add_pcb":
        require(task["allow"].get("add_pcb") and task["target"]==event["target"]
                and event.get("schematic")==limits["schematic"] and event.get("boardEmpty") is True,
                "只可为已绑定的无 PCB 板添加空 PCB")
    elif op.startswith("create_"):
        require(task["destination"]=="new_project" and task["allow"].get("create"),"未授权创建")
        dest=Path(task["target"]["path"])
        require(dest.resolve()==Path(event["target"]["path"]).resolve() and not dest.exists(),
                "新工程目录必须不存在")
    else:
        require(task["writer"]!="eprj3","文件构建只允许新建")
        same_target(task["target"],event["target"],"sch" if stage=="schematic" else "pcb")
        require(task["allow"].get(OPTIONS.get(op,"sch")) is True,"缺少许可 "+op)
    if op in ("move","tidy"):
        refs=event.get("refs")
        require(isinstance(refs,list) and refs and all(map(label,refs)) and len(set(refs))==len(refs),
                "移动前需提供完整的变更对象")
        require(not set(refs).intersection(task["locked"]),"变更会移动锁定件")
        require(set(refs)<=set(limits["movable"]), "包含未获准移动的器件")
    if op=="import_sch":
        require(event.get("schematic")==limits["schematic"],"导入原理图 UUID 不匹配")
    if op in ("route","via"):
        require(event.get("net") in limits["nets"],"未获准布线的网络")
    if op=="pour":
        require(label(event.get("net")) and type(event.get("layer")) is int and event["layer"]>0,
                "需指定铺铜网络与层")
        require([event["net"],event["layer"]] in limits["pours"],"不在指定的铺铜网络与层内")
    return {"allowed":True,"stage":stage,"action":op,"writer":task["writer"]}


def sch_level(issues):
    require(isinstance(issues,list),"未取得原理图 DRC")
    return "block" if any(str(i.get("level",i.get("type",""))).lower() not in ("info","warn","warning") for i in issues) else ("review" if issues else "clean")


def verify(task,evidence):
    stage=validate(task)
    require(stage not in ("review","release") and task["destination"]!="none","仅用于设计写后复验")
    require(not task["allow"].get("create") and not task["allow"].get("add_pcb"),
            "新建阶段只运行 plan/check。先核对创建回执与新 UUID，再将完整身份写入下一阶段任务并 verify")
    kind="sch" if stage=="schematic" else "pcb"
    require(evidence.get("saved") is True and evidence.get("reopened") is True, "未保存或未重开")
    require(evidence.get("writer")==task["writer"], "写入端不相符")
    same_target(task["target"],evidence["target"],kind)
    required=["netlist","geometry","drc"]
    if task["allow"].get("pour"):required+=["fills","planeConnectivity"]
    if stage=="routing":required+=["routedConnectivity"]
    for k in required:
        if k=="drc" and stage=="layout" and evidence.get("drc")=="unrouted_only":
            continue
        require(evidence.get(k) is True,"写后复验缺失或未通过 "+k)
    return {"stage":stage,"savedAndVerified":True,"deferredRouting":stage=="layout","manufacturingVerified":False}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("plan","check","verify","sch-drc","gateway"))
    ap.add_argument("task",nargs="?")
    ap.add_argument("event",nargs="?")
    a=ap.parse_args()
    try:
        if a.mode=="sch-drc":
            result={"level":sch_level(loads(sys.stdin.read()))}
        else:
            t=load(a.task)
            if a.mode=="plan":
                result={"stage":validate(t),"writer":t["writer"],"validated":True}
            else:
                data=load(a.event) if a.event and a.event!="-" else loads(sys.stdin.read())
                result=(verify if a.mode=="verify" else check)(t,data)
                if a.mode=="gateway":
                    require(result["writer"]=="gateway","必须选择 gateway")
                    result["target"]=t["target"]
                    if data["action"]=="import_sch":
                        result["schematic"]=data["schematic"]
        print(json.dumps(result,ensure_ascii=False))
    except Exception as e:
        print("拒绝或未验证　"+str(e),file=sys.stderr)
        sys.exit(2)
