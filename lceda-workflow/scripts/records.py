"""Interpret the local official-MCP exports. Never join documents by display order."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from circuits import normalize
from inputs import Invalid, load, require


def digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def sample(data):
    d, rat = data["drc"], data["rat"]
    n, failed, total = d["totalCount"], d["failedItems"], rat["total"]
    require(all(type(x) is int and x >= 0 for x in (n, failed, total)), "缺少有效计数")
    require(rat["hasMore"] is False and len(rat["items"]) == total, "飞线返回不完整")
    require(d["state"] in ("passed", "failed") and (d["state"] == "passed") == (n == 0)
            and not failed and n == len(d["violations"]), "原生 DRC 状态冲突或检查不完整")
    require(d.get("passed", n == 0) is (n == 0), "DRC passed 与条目冲突")
    errors = sorted(digest([q["errorType"], q.get("ruleName"), q.get("layerIds"),
                            q.get("obj1"), q.get("obj2"), q.get("position"),
                            q.get("minDistance"), q.get("clearance")]) for q in d["violations"])
    edges = sorted((v["net"], sorted([v["startId"], v["endId"]])) for v in rat["items"])
    return dict(state=d["state"], n=n, rat=total, rules=dict(Counter(q["errorType"] for q in d["violations"])),
                nets=dict(Counter(q["net"] for q in rat["items"])), violationHash=digest(errors), edgeHash=digest(edges))


def fills(data):
    rows = []
    for v in data["fills"]:
        require(type(v.get("count")) is int and v["count"] >= 0, "缺少铜填充计数")
        rows.append([v["PourPrimitiveId"], v["Layer"], v["count"]])
    return sorted(rows)


def copper_ids(pours):
    return sorted([q["PrimitiveId"], q["Layer"], q["Net"]] for q in pours)


def placement(g, project):
    # Compare copper-bearing primitives, pad multiplicity and component positions across reopening.
    def fp(c):
        pads = sorted(digest(q) for q in c["pads"] or [])
        footprint = dict(c["Footprint"])
        if footprint.get("libraryUuid") == project:
            footprint["libraryUuid"] = "@this-project"
        return digest([c["Designator"],footprint,c["X"],c["Y"],c["Rotation"],c["Layer"],pads])
    keys = ("Line", "Arc", "Via", "Fill", "Pad", "Region", "Pour")
    return digest([sorted(fp(c) for c in g["components"]),
                   {k:sorted(digest(q) for q in g[k]) for k in keys}])


class Capture:
    def __init__(self, folder, expected_hash=None):
        self.root = Path(folder)
        t = load(self.root / "tree.json")
        self.tree = t
        self.ver = t["version"]
        self.project = t["project"]
        require(t["ready"] is True and self.project and self.ver and (t["pages"] or t["pcbs"]), "工程树未就绪")
        require(not (self.root / "error.json").exists(), f"采集异常 {folder}")
        end = load(self.root / "end.json")
        require(end["version"] == self.ver and end.get("project",self.project) == self.project,
                "会话结束信息不一致")
        if expected_hash:
            require(t.get("sourceHash") == expected_hash, "副本来源不一致")
        self.changed = end["changed"]
        self.by_type = {}
        for k in ("b", "sch", "pages", "pcbs"):
            table = {u["uuid"]:u for u in t[k]}
            require(len(table) == len(t[k]) and all(table), f"文档 UUID 重复或缺失 {k}")
            self.by_type[k] = table
        self.keys, self.pages, self.bindings = {}, defaultdict(list), {}
        for i, v in enumerate(t["pages"], 1):
            require(v["parentSchematicUuid"] in self.by_type["sch"], "页面没有所属原理图")
            self.pages[v["parentSchematicUuid"]].append(v["uuid"])
            self.keys["sch", v["uuid"]] = f"sch{i:02d}"
        for i, v in enumerate(t["pcbs"], len(t["pages"])+1):
            self.keys["pcb", v["uuid"]] = f"pcb{i:02d}"
        for v in t["b"]:
            if v.get("pcb"):
                require(v["pcb"] in self.by_type["pcbs"] and v["pcb"] not in self.bindings,
                        "PCB 绑定缺失或不唯一")
                self.bindings[v["pcb"]] = v
            if v.get("sch"):
                require(v["sch"] in self.by_type["sch"], "板的原理图 UUID 未找到")

    def match(self, other):
        require(self.by_type == other.by_type and self.ver == other.ver, "版本或工程树在副本间漂移")

    def get(self, kind, uid, phase):
        key = self.keys[kind, uid]
        obj = load(self.root / (key+"-"+phase+".json"))
        require(obj.get("id") == uid and obj.get("kind") == kind, f"目标文档不匹配 {key} {phase}")
        require(isinstance(obj.get("errors"), dict), f"返回状态缺失 {key}")
        if phase == "net":
            require(obj["nets"]["projectId"] == self.project, f"网表来自其他工程 {key}")
        return obj

    def devices(self, kind, uid):
        obj = self.get(kind, uid, "net")
        require(not obj["errors"], "网表导出异常")
        return normalize(obj["nets"],partial=True)

    def schematic(self, uid):
        pages = self.pages[uid]
        require(pages, f"原理图缺少页面 {uid}")
        devices = self.devices("sch", pages[0])
        sheet = self.get("sch", pages[0], "drc")
        require(not sheet["errors"] and isinstance(sheet["drc"], list), "原理图检查结果不完整")
        names, wires = [], {}
        for pid in pages:
            g = self.get("sch", pid, "geo")
            require(not g["errors"], f"原理图回读缺失 {pid}")
            wires.update({(pid,w["PrimitiveId"]):w for w in g["wires"]})
            names.append(dict(id=pid, name=self.by_type["pages"][pid]["name"], wires=len(g["wires"]),
                              parts=sum(c.get("ComponentType")=="part" for c in g["components"])))
        messages = []
        for issue in sheet["drc"]:
            items = []
            for p in issue["primitives"]:
                part = {k:p.get(k) for k in ("sheet","primitiveId","designator","name")}
                wire = wires.get((p["sheet"], p["primitiveId"]))
                if wire and wire.get("Net"):
                    part["wireNet"] = wire["Net"]
                items.append(part)
            messages.append(dict(level=issue["type"], rule=issue["rule"], items=items))
        return devices, {"uuid":uid,"pages":names, "checks":messages}


def check_board(first, second, reopened, uid, g, native, devices, sch, reasons):
    raw = first.get("pcb", uid, "drc")
    require(not raw["errors"], "PCB 检查异常")
    native["baseline"] = sample(raw)
    native["status"] = "baseline"
    if second is None:
        reasons.append("没有第二份可信副本")
        return raw["drc"], []
    z = second.get("pcb", uid, "rebuild-copy")
    errors = dict(z["errors"])
    if "canvas" in errors and "not a function" in str(errors["canvas"]):
        native["optionalApi"] = errors.pop("canvas")
    require(not errors, f"重铺检查接口异常 {errors}")
    require(copper_ids(g["Pour"]) == copper_ids(z["pours"]), "副本铜区身份变化")
    native["repeat"] = sample(z["before"])
    if native["baseline"] != native["repeat"] or fills(g) != fills(z["before"]):
        reasons.append("独立副本初始 DRC、飞线或铜填充不同")
    final = z["before"]
    if g["Pour"]:
        require(type(z.get("rebuilt")) is int and z["rebuilt"] >= 0, "缺少重铺回执")
        native["after"] = sample(z["after"])
        native["confirm"] = sample(z["confirm"])
        require(native["after"] == native["confirm"] and fills(z["after"]) == fills(z["confirm"]),
                "重铺后两次结果不稳定")
        final = z["confirm"]
        native["status"] = "rebuilt"
    else:
        native["status"] = "no-pours"
    native["filled"] = fills(final)
    done = {(i, layer) for i,layer,count in native["filled"] if count}
    native["unmatched"] = [v for v in copper_ids(z["pours"]) if tuple(v[:2]) not in done]
    native["final"] = sample(final)
    if reopened:
        if g["Pour"]:
            require(z.get("saved") is True, "保存回执不是布尔 true")
        geo = reopened.get("pcb", uid, "geo")
        rr = reopened.get("pcb", uid, "drc")
        require(not rr["errors"] and not geo["errors"], "重开后的原生回读不完整")
        native["reopened"] = sample(rr)
        same = {"drcAndRats":native["reopened"] == native["final"],
                "filled":fills(geo) == native["filled"], "geometry":placement(geo,reopened.project) == placement(g,first.project),
                "pcbNetlist":reopened.devices("pcb",uid) == devices}
        if sch:
            sch_id, original, meta = sch
            later, info = reopened.schematic(sch_id)
            same["schematicNetlist"] = later == original
            same["schematicDRC"] = sorted(map(digest,meta["checks"])) == sorted(map(digest,info["checks"]))
        native["persistence"] = same
        if not all(same.values()):
            reasons.append("重开后存在差异 " + ", ".join(k for k,v in same.items() if not v))
    return final["drc"], z["outline"]
