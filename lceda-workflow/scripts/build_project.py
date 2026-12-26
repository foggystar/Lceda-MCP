"""Plan, or build a new explicitly authored folder. No pass-through arguments."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from inputs import load, hash_file, require
from task import check
from library import resolve


def main():
    ap=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    ap.add_argument("task",type=Path)
    ap.add_argument("design",type=Path)
    ap.add_argument("--apply",action="store_true")
    args=ap.parse_args()
    t=load(args.task)
    require(t["writer"]=="eprj3" and t["destination"]=="new_project","仅允许离线新建")
    op="create_sch" if t["stage"]=="schematic" else "create_pcb"
    check(t,dict(action=op,writer="eprj3",target=t["target"]))
    work=Path(t["target"]["path"])
    require(work.parent.is_dir() and not work.is_symlink() and work.suffix.lower()!=".eprj3","需指定新目录，不是索引")
    require(args.design.is_file() and args.design.suffix.lower()==".json","仅接受已审核的显式 JSON")
    stamp=hash_file(args.design)
    design=load(args.design)
    name=design.get("name")
    require(isinstance(name,str) and name.strip() and name==Path(name).name and name not in (".","..")
            and not any(x in name for x in '<>:"/\\|?*'),"非法工程名")
    require(design.get("sch",{}).get("place"),"缺少明确原理图坐标")
    pcb=design.get("pcb") or {}
    if t["stage"]=="layout":
        require(pcb.get("place") and not design.get("skipPcb"),"布局需要显式坐标")
        require(not any(pcb.get(k) for k in ("tracks","vias","pours","regions")) and
                not any(design.get(k) for k in ("tracks","vias","pours","regions")),
                "布局建板不能附带走线、过孔或铜区")
    script=resolve("eprj3","scripts/build.js")
    cmd=["node",str(script),"--dir",str(work),"--design",str(args.design.resolve())]
    if op=="create_sch":
        cmd.append("--schematic-only")
    for flag in ["--geometry","--plan"]+([None] if args.apply else []):
        require(stamp==hash_file(args.design) and not work.exists(),"设计已变化或目标已存在")
        subprocess.run(cmd+([flag] if flag else []),check=True)
    if args.apply:
        indexes=list(work.glob("*.eprj3"))
        require(len(indexes)==1,"构建结果没有唯一索引")
        profile=load(indexes[0])["profile"]
        require(bool(profile.get("pcbs"))==(op=="create_pcb"),"交付文档集合不符")
        print(json.dumps({"project":str(indexes[0]),"verifiedNative":False},ensure_ascii=False))


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("构建停止　"+str(exc),file=sys.stderr)
        sys.exit(2)
