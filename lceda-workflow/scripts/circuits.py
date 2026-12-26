"""Compare JLCEDA exports by identity, logical endpoint partitions and catalog values."""
import csv
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
import re

from inputs import require


def ref(c):
    return c["props"]["Designator"]


def normalize(net, *, partial=False):
    require(isinstance(net,dict),"无有效网表对象")
    devices = net.get("components")
    require(isinstance(devices, dict) and (devices or partial), "无器件映射或空网表")
    for uid, c in devices.items():
        require(isinstance(uid,str) and uid.strip() and isinstance(c,dict)
                and isinstance(c.get("props"),dict) and isinstance(c["props"].get("Designator"),str)
                and ref(c).strip(), "器件身份缺失")
        require(c["props"].get("Unique ID", uid) == uid, f"器件 ID 自相矛盾 {uid}")
        pads = c.get("pinInfoMap")
        require(isinstance(pads,dict) and (pads or partial), f"{ref(c)} 引脚表为空或缺失")
        for key,pin in pads.items():
            require(isinstance(pin,dict) and isinstance(key,str) and key.strip() and key==key.strip(),
                    f"{ref(c)} 缺少有效脚号")
            number = pin.get("number",key)
            require(type(number) in (str,int) and str(number)==key, f"引脚编号冲突 {uid} {key} / {number}")
            require("net" in pin and (pin["net"] is None or isinstance(pin["net"],str) and
                    (not pin["net"] or pin["net"].strip())), f"缺少有效网络字段 {uid}.{key}")
            for flag in ("no_connect","netAmbiguous"):
                require(flag not in pin or type(pin[flag]) is bool, f"标记类型不合法 {uid}.{key}")
            require(not (pin.get("no_connect") and pin["net"]), f"已连接引脚被标 NC {uid}.{key}")
    return devices


def coverage(devices):
    flags = {"emptyPins": [], "ambiguous": [], "explicitNC": [], "unmarked": [], "unknownNet":[]}
    for uid,c in devices.items():
        if not c["pinInfoMap"]:
            flags["emptyPins"].append([uid,ref(c)])
        for n,pin in c["pinInfoMap"].items():
            key=[uid,ref(c),n]
            if pin.get("netAmbiguous"):
                flags["ambiguous"].append(key)
            elif pin.get("no_connect"):
                flags["explicitNC"].append(key)
            elif pin["net"] is None:
                flags["unknownNet"].append(key)
            elif pin["net"]=="":
                flags["unmarked"].append(key)
    flags["incomplete"]=not devices or any(flags[k] for k in ("ambiguous","emptyPins","unknownNet"))
    flags["logicalPins"]=sum(len(c["pinInfoMap"]) for c in devices.values())
    return flags


def independent(expected, actual, require_physical=False):
    """Use the pinned upstream checker for intent/physical counts, after UID checks."""
    import importlib.util
    from library import resolve
    path=resolve("design","scripts/compare_netlists.py")
    spec=importlib.util.spec_from_file_location("lceda_expected",path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for payload in [expected,actual]:
        if isinstance(payload,dict) and isinstance(payload.get("components"),dict):
            require(not coverage(normalize(payload))["incomplete"], "存在无法消歧的网络")
    return module.compare(module.normalize(expected),module.normalize(actual),require_physical=require_physical)


def endpoints(group):
    result = defaultdict(list)
    for uid, c in group.items():
        for i, pin in c["pinInfoMap"].items():
            num = str(pin.get("number") or i)
            require("net" in pin, f"缺少网络字段 {ref(c)}.{num}")
            result[uid, num].append(pin.get("net") or "")
    return result


def compare(s, p):
    both = s.keys() & p.keys()
    a, b = endpoints(s), endpoints(p)
    def show(k):
        uid, pin = k
        return ref(s.get(uid, p.get(uid))) + "." + pin

    def groups(m):
        d = defaultdict(set)
        for k, v in m.items():
            if k[0] in both and len(set(v)) == 1 and v[0]:
                d[v[0]].add(k)
        return d

    def net(m, k):
        names = m.get(k, [])
        if not names:
            return None
        return names[0] if len(set(names)) == 1 else "〈多网〉"

    def regroup(g, m):
        changed = {}
        for label, pins in sorted(g.items()):
            bins = defaultdict(list)
            for k in sorted(pins):
                bins[net(m, k) or "∅"].append(show(k))
            if len(pins) > 1 and (len(bins) > 1 or "∅" in bins):
                changed[label] = dict(bins)
        return changed

    def only(x, y):
        return [dict(uid=u, ref=ref(x[u]), type=x[u]["props"].get("DeviceName"),
                     block=x[u]["props"].get("Reuse Block"),
                     pins={k: pin.get("net") for k, pin in x[u]["pinInfoMap"].items()})
                for u in sorted(x.keys() - y.keys())]

    attrs = []
    keys = ("Designator", "Device", "Footprint", "Value", "Supplier Part",
            "Manufacturer Part", "Add into BOM", "Convert to PCB", "Reuse Block")
    for u in sorted(both):
        left, right = s[u]["props"], p[u]["props"]
        delta = {k: [left.get(k), right.get(k)] for k in keys if left.get(k) != right.get(k)}
        if delta:
            attrs.append(dict(uid=u, ref=ref(s[u]), delta=delta))
    g, h = groups(a), groups(b)
    renamed = {}
    for label, pins in sorted(g.items()):
        other = net(b, min(pins))
        if other and other != label and h.get(other) == pins:
            renamed[label] = other
    changes = [{"uid": k[0], "pin": show(k), "sch": net(a, k), "pcb": net(b, k)}
               for k in sorted(a.keys() | b.keys()) if k[0] in both and net(a, k) != net(b, k)]
    nc = []
    for uid in sorted(both):
        pa,pb = s[uid]["pinInfoMap"],p[uid]["pinInfoMap"]
        for n in sorted(pa.keys() & pb.keys()):
            x,y=pa[n].get("no_connect"),pb[n].get("no_connect")
            if x!=y and (x is True or y is True):
                nc.append(dict(uid=uid,pin=ref(s[uid])+"."+n,expected=x,actual=y))
    return dict(ncDifferences=nc, schematic=len(s), pcb=len(p), common=len(both),
                schOnly=only(s, p), pcbOnly=only(p, s), properties=attrs,
                pins=changes, sameMembersRenamed=renamed, split=regroup(g, b), merged=regroup(h, a),
                duplicateRefs={side: sorted(x for x, count in Counter(map(ref, dev.values())).items() if count > 1)
                               for side, dev in [("sch", s), ("pcb", p)]},
                ambiguous=[show(k) for m in (a, b) for k, v in m.items() if len(set(v)) > 1],
                multiplicity=[(show(k), len(a[k]), len(b[k])) for k in sorted(a.keys() & b.keys())
                              if len(a[k]) != len(b[k])])


def physical(g, devices):
    # Never flatten multiple instances of a pad number into a single assignment.
    by_ref = defaultdict(list)
    for uid, c in devices.items():
        by_ref[ref(c)].append(uid)
    out = {"unknown": [], "multi": [], "wrong": [], "missing": [], "extra": [], "duplicates": []}
    taken = set()
    seen = Counter(c.get("Designator") for c in g["components"])
    for label in by_ref:
        if seen[label] != len(by_ref[label]):
            out["unknown"].append(label)
    for c in g["components"]:
        label = c.get("Designator")
        uid = c.get("UniqueId")
        ids = by_ref[label]
        if len(ids) > 1:
            out["duplicates"].append({"ref":label,"id":c["PrimitiveId"],"uid":uid,"candidates":ids})
        if not uid and len(ids) == seen[label] == 1:
            uid = ids[0]
        if uid not in ids or uid in taken or not isinstance(c.get("pads"), list):
            out["unknown"].append([label, c["PrimitiveId"], uid])
            continue
        taken.add(uid)
        pins = endpoints({"d": devices[uid]})
        if len(ids)>1:
            label = f"{label}@{uid}"
        pads = defaultdict(list)
        for pad in c["pads"]:
            if pad.get("PadNumber") not in (None, ""):
                pads[str(pad["PadNumber"])].append(pad.get("Net") or "")
        for num, nets in pads.items():
            pin = f"{label}.{num}"
            expected = pins.get(("d", num))
            if len(nets) > 1:
                out["multi"].append([pin, nets])
            if expected is None and any(nets):
                out["extra"].append([pin, nets])
            if expected is not None and set(nets) != set(expected):
                out["wrong"].append([pin, expected, nets])
        for (_, num), nets in pins.items():
            if num not in pads and any(nets):
                out["missing"].append([f"{label}.{num}", nets])
    return out


SCALE = {"": 0, "p": -12, "n": -9, "u": -6, "m": -3, "k": 3, "K": 3, "M": 6, "G": 9}


def quantity(value, kind, description=False):
    """Only unambiguous R/C/L values. Unknown syntax stays unverified."""
    if not isinstance(value, str):
        return None
    s = value.strip().replace("μ", "u").replace("µ", "u").replace("Ω", "Ω")
    unit = {"R": "(?:Ω|[Rr]|[Oo]hms?)", "C": "[Ff]", "L": "[Hh]"}[kind]
    tail = r"(?=$|\s|±|,|，)" if description else "$"
    suffix = unit if description or kind != "R" else unit + "?"
    m = re.match(r"^(\d+(?:\.\d+)?)\s*([pnumkKMG]?)" + suffix + tail, s)
    if m:
        return Decimal(m[1]).scaleb(SCALE[m[2]])
    if kind == "R" and not description:
        mixed = re.fullmatch(r"(\d+)([RkKM])(\d+)", s)
        if mixed:
            return Decimal(mixed[1] + "." + mixed[3]).scaleb(SCALE.get(mixed[2], 0))
    return None


def passive(c):
    m = re.match(r"^([RCL])\d+(?:[$_].*)?$", ref(c))
    return m[1] if m else None


def parts(devices):
    conflicts, unverified, total = [], [], 0
    for uid, c in devices.items():
        p, kind = c["props"], passive(c)
        if not kind:
            continue
        total += 1
        v, desc = p.get("Value"), p.get("LCSC Part Name")
        x, y = quantity(v, kind), quantity(desc, kind, True)
        if x is None or y is None:
            unverified.append(ref(c))
        elif x != y:
            conflicts.append(dict(uid=uid, ref=ref(c), value=v, desc=desc,
                                  supplier=p.get("Supplier Part"), mpn=p.get("Manufacturer Part"),
                                  module=p.get("Reuse Block"), inBom=p.get("Add into BOM")))
    return {"conflicts": conflicts, "unparsed": unverified, "passives": total, "compared": total-len(unverified)}


def read_bom(path):
    rows = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            label = (row.get("Designator") or "").strip()
            require(label and label not in rows and None not in row, "BOM 必须逐件列出唯一 Designator")
            require(any(str(row.get(k) or "").strip() for k in
                        ("Value", "Supplier Part", "Manufacturer Part", "FootprintName", "Add into BOM")),
                    f"BOM 行缺少可比字段 {label}")
            rows[label] = row
    require(rows, "空 BOM")
    return rows


def compare_bom(devices, rows):
    found, findings = set(), []
    for c in devices.values():
        name, p = ref(c), c["props"]
        if name in found:
            findings.append([name, "位号不唯一"])
        found.add(name)
        row = rows.get(name)
        if not row:
            if p.get("Add into BOM") != "no":
                findings.append([name, "清单缺件"])
            continue
        if p.get("Add into BOM") == "no" and row.get("Add into BOM") != "no":
            findings.append([name, "不计入 BOM 的器件出现在清单"])
        for k in ("Value", "Supplier Part", "Manufacturer Part", "FootprintName", "Add into BOM"):
            a, b = p.get(k), (row.get(k) or "").strip()
            if not b or a == b:
                continue
            kind = passive(c)
            if k == "Value" and kind and quantity(b, kind) is not None and quantity(a, kind) == quantity(b, kind):
                continue
            findings.append([name, k, a, b])
    return findings + [[name, "清单多件"] for name in sorted(rows.keys() - found)]
