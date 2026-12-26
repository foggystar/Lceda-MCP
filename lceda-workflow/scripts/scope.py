"""Project only the requested board from an indexed .eprj3, before inventory."""
import json
import re
from pathlib import Path
from inputs import check_local, load, loads, require, hash_file


def local(home, *parts):
    f = home
    check_local(home)
    for part in parts:
        require(isinstance(part, str) and part and part not in (".", "..")
                and not part.endswith((" ", ".")) and not re.search(r'[\x00-\x1f<>:"/\\|?*]', part)
                and not re.fullmatch(r"(?i)(con|nul|prn|aux|com[0-9]|lpt[0-9])(\..*)?", part),
                "索引包含不安全的路径")
        f = f / part
        check_local(f)
    require(f.is_file() and f.stat().st_nlink == 1, "单板文件需为独立常规文件")
    return f


def heads(f):
    for row in f.read_text(encoding="utf-8-sig").splitlines():
        if "||" not in row:
            continue
        tag, data = row.split("||", 1)
        if '"DOCHEAD"' in tag and loads(tag).get("type") == "DOCHEAD":
            yield loads(data.removesuffix("|"))


def selected(index, uid):
    require(index.suffix.lower() == ".eprj3" and uid, "按 PCB 限读仅支持 .eprj3 索引，其他格式请提供已选文档导出")
    home = index.parent
    before = hash_file(index)
    data = load(index)
    profile = data["profile"]
    board_docs = profile["pcbs"]
    require(uid in board_docs, "没有该 PCB UUID，拒绝扩大范围")
    pcb = board_docs[uid]
    bid = pcb["board"]
    require(bid and bid in profile["boards"], "所选 PCB 未绑定板，请用定向导出")
    sch = {k:v for k,v in profile["schematics"].items() if v.get("board")==bid}
    require(len(sch)==1, "所选板需唯一绑定原理图，歧义时请用定向导出")
    sid, sd = next(iter(sch.items()))
    pages = {k:v for k,v in profile["sheets"].items() if v.get("schematic_uuid")==sid}
    require(pages, "所选板无原理图页")
    name, title = sd["name"], pcb["title"]
    for entries, field, key in ((board_docs,"title",title),(profile["schematics"],"name",name)):
        require(sum(x[field].casefold()==key.casefold() for x in entries.values())==1, "同名文档路径不唯一")
    require(len({q["title"].casefold() for q in pages.values()})==len(pages), "同名原理图页")
    chosen = {"boards":{bid:profile["boards"][bid]}, "pcbs":{uid:pcb}, "schematics":sch, "sheets":pages}
    for table in chosen.values():
        require(all(k and v["uuid"]==k for k,v in table.items()), "索引 UUID 冲突")
    # Construct literal paths only. Do not walk sch/, pcb/ or hash siblings.
    docs = [(local(home, "pcb", title+".epcb2"), "PCB", uid),
            (local(home, "sch", name, name+".ecfg"), "SCH", sid)]
    docs += [(local(home,"sch",name,v["title"]+".esch2"), "SCH_PAGE",k) for k,v in pages.items()]
    files = [index]
    block_ids = set()
    for f, kind, expected in docs:
        meta = list(heads(f))
        identities = [(h["docType"],h["uuid"]) for h in meta if h.get("docType") in ("SCH","SCH_PAGE","PCB","PANEL")]
        require(identities == [(kind,expected)], "文档头与目标不一致 "+f.name)
        block_ids.update(q["uuid"] for q in meta if q.get("docType")=="SYMBOL")
        files.append(f)
    if (home/"sch"/name/(name+".evar")).exists():
        files.append(local(home, "sch",name,name+".evar"))
    subset = dict(chosen, panels={}, simSchematics={}, simulations={},
                  owner=profile.get("owner",{}),
                  blockSymbols={k:v for k,v in profile.get("blockSymbols",{}).items() if k in block_ids})
    # No project thumbnails, unrelated profile records, per-document caches or default sheet.
    projected = {k:data[k] for k in ("name","format","owner_uuid","creator_uuid","created_at","updated_at",
                  "modifier_uuid","archive","cbb_project","ticket","g_ticket","branch_uuid") if k in data}
    projected.update(profile=subset, pcb_count=1, default_sheet="", boards=[], content="", thumb="",
                     block_symbol_attrs_groups={}, config={"defaultSheet":"","settings":{}})
    inventory = {f.relative_to(home).as_posix():(hash_file(f),f.stat().st_size,f.stat().st_mtime_ns) for f in files}
    require(before==inventory[index.name][0],"工程索引已变化")
    meta = dict(pcb=uid, board=bid, schematic=sid, pages=sorted(pages), originalIndex=before,
                coverage="selected PCB, bound schematic and pages only", projectedIndex=True)
    return inventory, projected, meta


def verify_scope(plan, uid):
    scope = plan.get("scope",{})
    require(scope.get("pcb")==uid and plan.get("ids",{}).get("pcbs")==[uid]
            and plan["ids"]["sch"]==[scope["schematic"]] and plan["ids"]["b"]==[scope["board"]]
            and plan["ids"]["pages"]==scope["pages"], "回放只接受同 UUID 的单板快照，不读取整工程")
