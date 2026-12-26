"""V2 and archive inventory only. Never ask the desktop app to upgrade a project."""
import base64
from collections import Counter, defaultdict
import gzip
import io
import re
import sqlite3
import zipfile

from inputs import loads, require

LIMIT = 256 * 1024 * 1024


def rows(s):
    if s.startswith("base64H4sI"):
        with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(s[6:], validate=True))) as gz:
            b = gz.read(LIMIT+1)
        require(len(b) <= LIMIT, "V2 单文档解压超过 256 MiB")
        s = b.decode("utf-8-sig")
    return [loads(x) for x in s.splitlines() if x.strip()]


def parts(doc, sch):
    props = defaultdict(dict)
    for x in doc:
        if x[0] == "ATTR":
            i,k,v = (x[2],x[3],x[4]) if sch else (x[3],x[7],x[8])
            props[i][k] = v
    result = []
    for x in doc:
        if x[0] != "COMPONENT":
            continue
        p = props[x[1]]
        if not sch and isinstance(x[7], dict):
            p = {**x[7], **p}
        if sch and not p.get("Designator"):
            continue
        result.append(dict(ref=p.get("Designator") or "?", id=x[1], uid=p.get("Unique ID") or "",
                           block=p.get("Reuse Block"), group=p.get("Group ID") or "", device=p.get("Device")))
    return result


def v2(p):
    db = sqlite3.connect(p.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        data = db.execute("SELECT boards FROM projects").fetchall()
        require(len(data)==1, "V2 工程记录不唯一")
        mapping = loads(data[0][0]) or []
        docs = [(uid, name, ty, parent, rows(raw)) for uid,name,ty,parent,raw in db.execute(
            "SELECT uuid,title,docType,schematic_uuid,dataStr FROM documents WHERE docType IN (1,3)")]
    finally:
        db.close()
    out = []
    for uid,name,ty,_,records in docs:
        if ty != 3:
            continue
        matches = [a for a in mapping if a.get("pcb")==uid]
        require(len(matches) <= 1, "旧工程 PCB 绑定不唯一")
        board = matches[0] if matches else None
        pages = [(u,n,d) for u,n,t,parent,d in docs if board and t==1 and parent==board.get("sch")]
        sch = [c for _,_,d in pages for c in parts(d, True)]
        pcb = parts(records, False)
        blocks = []
        for c in sch:
            if not c["ref"].startswith("CBB"):
                continue
            members = [v for v in pcb if v["block"] and re.fullmatch(r"\$\d+"+re.escape(c["id"]),v["group"])]
            blocks.append(dict(ref=c["ref"], id=c["id"], members=sorted(q["ref"] for q in members)))
        sc,pc = [Counter(u["ref"] for u in arr) for arr in (sch,pcb)]
        shared = {u["uid"] for u in sch} & {u["uid"] for u in pcb} - {""}
        types = Counter(x[0] for x in records)
        out.append(dict(name=name,uuid=uid,board=board,pages=[n for _,n,_ in pages],
                        schRefs=len(sch), parts=len(pcb), commonIds=len(shared), blocks=blocks,
                        onlySch=sorted((sc-pc).elements()) if board else None,
                        onlyPcb=sorted((pc-sc).elements()) if board else None,
                        duplicateRefs=sorted({k for c in (sc,pc) for k,v in c.items() if v>1}),
                        copperPoly=sum(x[0]=="POLY" and x[4] in (1,2) for x in records),
                        outerLines=sum(x[0] in ("LINE","ARC") and x[4] in (1,2) for x in records),
                        outlinePrimitives=sum(x[0] in ("POLY","LINE","ARC") and x[4]==11 for x in records),
                        pours=types["POUR"],vias=types["VIA"]))
    return dict(format="eprj", documents=out)


def epro2(p):
    heads = Counter()
    with zipfile.ZipFile(p) as z:
        files = [f for f in z.infolist() if f.filename.lower().endswith((".epru", "project2.json"))]
        require(sum(f.file_size for f in files) < LIMIT, "归档源文件超过 256 MiB")
        meta = [f for f in files if f.filename.endswith("project2.json")]
        require(len(meta)==1, "缺少唯一的 project2.json")
        info = loads(z.read(meta[0]).decode("utf-8-sig"))
        for f in files:
            if f.filename.lower().endswith(".epru"):
                with z.open(f) as src:
                    for raw in src:
                        if not raw.strip():
                            continue
                        left, right = raw.decode("utf-8-sig").strip().split("||",1)
                        if loads(left).get("type") == "DOCHEAD":
                            doc = loads(right.removesuffix("|"))
                            heads[doc["docType"]+"/"+doc["uuid"]] += 1
    return dict(format="epro2", title=info.get("title"), reuse=info.get("cbb_project"),
                documentHeaders=dict(heads), uniquePcb=sum(k.startswith("PCB/") for k in heads))
