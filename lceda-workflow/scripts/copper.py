"""Geometric witnesses on measured PCB coordinates (mil). No autorouting or DFM inference."""
from collections import defaultdict
from functools import lru_cache
import math
import re

from shapely import STRtree
from shapely.affinity import rotate, scale
from shapely.geometry import LineString, Point, Polygon, box

from inputs import require

MM = .0254


def boundary(outlines):
    # Treat an unresolved outline as unknown. Never turn its bounding box into board material.
    if not outlines:
        return None
    rings = []
    for obj in outlines:
        pts = obj["points"]
        if pts[0] == "R" and len(pts) >= 6 and not pts[5]:
            _, x, y, w, h, *_ = pts
            radius = pts[6] if len(pts) > 6 else 0
            if not (0 <= radius < min(w, h) / 2):
                return None
            ring = box(x+radius, y-h+radius, x+w-radius, y-radius)
            if radius:
                ring = ring.buffer(radius, quad_segs=48)
        elif len(pts) >= 9 and pts[2] == "L":
            coords = [v for v in pts if v != "L"]
            if any(isinstance(v, str) for v in coords) or len(coords) % 2 or coords[:2] != coords[-2:]:
                return None
            ring = Polygon(zip(coords[::2], coords[1::2]))
        else:
            return None
        if ring.is_empty or not ring.is_valid or ring.area == 0:
            return None
        rings.append(ring)
    rings.sort(key=lambda q: q.area, reverse=True)
    board = rings[0]
    for hole in rings[1:]:
        if not board.contains(hole):
            return None
        board = board.difference(hole)
    return board


def pad_shape(p):
    pad = p.get("Pad")
    if not pad or len(pad) < 3 or p.get("Rotation") is None:
        return None
    shape, w, h, *rad = pad
    x, y = p["X"], p["Y"]
    if w <= 0 or h <= 0 or p.get("Hole"):
        return None
    if shape == "RECT" and not any(rad):
        result = box(x-w/2, y-h/2, x+w/2, y+h/2)
    elif shape == "ELLIPSE":
        result = scale(Point(x, y).buffer(1, quad_segs=48), w/2, h/2)
    elif shape == "OVAL":
        dx, dy = max(0., w-h)/2, max(0., h-w)/2
        result = LineString([(x-dx,y-dy),(x+dx,y+dy)]).buffer(min(w,h)/2, quad_segs=48)
    else:
        return None
    return rotate(result, p["Rotation"], origin=(x, y))


def measured(g, outlines):
    board = boundary(outlines)
    components = g["components"]
    output = {"outlineResolved": board is not None, "outside": [], "edgeOverlap": [],
              "bboxCandidates": [], "unresolvedPads": 0, "unresolvedBounds": []}
    if board is not None:
        left, bottom, right, top = board.bounds
        output["sizeMm"] = [round((right-left)*MM, 3), round((top-bottom)*MM, 3)]
    bounds, indices, pads, labels = [], [], [], []
    for i, c in enumerate(components):
        label = c.get("Designator") or c["PrimitiveId"]
        labels.append(label)
        limits = c.get("box")
        if limits:
            bounds.append(box(*(limits[k] for k in ("minX","minY","maxX","maxY"))))
            indices.append(i)
        else:
            output["unresolvedBounds"].append(label)
        shapes = []
        for p in c.get("pads") or []:
            q = Point(p["X"], p["Y"])
            geom = pad_shape(p)
            if geom is None:
                output["unresolvedPads"] += 1
            shapes.append((p,geom))
            if board is not None:
                if not board.covers(q):
                    output["outside"].append({"ref":label, "pad":p.get("PadNumber"),
                        "net":p.get("Net"), "distanceMm": round(q.distance(board)*MM, 4)})
                elif geom is not None and not board.covers(geom):
                    output["edgeOverlap"].append([label,p.get("PadNumber")])
        pads.append(shapes)
    if not bounds:
        return output
    tree = STRtree(bounds)
    for ix, b in enumerate(bounds):
        i = indices[ix]
        for jx in sorted(int(v) for v in tree.query(b) if v > ix):
            j = indices[jx]
            hit = b.intersection(bounds[jx])
            if hit.area <= 0:
                continue
            same_side = components[i]["Layer"] == components[j]["Layer"]
            if not same_side and not any(u.get("Hole") or u.get("Layer")==12 for u,_ in pads[i]+pads[j]):
                continue
            distances = []
            complete = True
            for a,ga in pads[i]:
                for z,gz in pads[j]:
                    if a.get("Layer") != z.get("Layer") and 12 not in [a.get("Layer"),z.get("Layer")]:
                        continue
                    if ga is None or gz is None:
                        complete = False
                    else:
                        distances.append(ga.distance(gz))
            output["bboxCandidates"].append({"refs":[labels[i],labels[j]],"sameSide":same_side,
                "allPadsModeled":bool(distances) and complete,
                "minModeledPadMm":round(min(distances)*MM,4) if distances else None})
    return output


def copper(g, drc, rules=None):
    """Witness cross-net contact using native zero-distance pairs and top/bottom line sweeps."""
    rules = rules or {}
    devices = {v["PrimitiveId"]:v for v in g["components"]}
    labels = defaultdict(list)
    for v in devices.values():
        labels[v.get("Designator")].append(v)
    protect = {r: ["1","2"] for r in labels if r and re.fullmatch(r"F\d+",r)}
    protect.update(rules.get("protect",{}))
    paths, unknown = {}, []
    for label, numbers in protect.items():
        require(isinstance(numbers,list) and len(numbers)==2 and all(isinstance(n,str) for n in numbers)
                and numbers[0]!=numbers[1], "protect 应指定两个不同脚号")
        if len(labels[label]) != 1:
            unknown.append(label)
            continue
        lookup = defaultdict(set)
        for pad in labels[label][0].get("pads") or []:
            lookup[str(pad.get("PadNumber"))].add(pad.get("Net"))
        sides = [lookup[n] for n in numbers]
        if any(len(q)!=1 or not next(iter(q)) for q in sides):
            unknown.append(label)
            continue
        paths[label] = [next(iter(q)) for q in sides]

    entries = {v["PrimitiveId"]:v for t in ["Pad","Line","Arc","Via","Pour","Fill"] for v in g[t]}
    pad_ids = {v["PrimitiveId"] for v in g["Pad"]}
    @lru_cache(None)
    def pad_name(pid):
        p = entries[pid]
        hits = [v for k,v in devices.items() if pid.startswith(k) and any(
            q.get("PadNumber")==p.get("PadNumber") and math.hypot(q["X"]-p["X"],q["Y"]-p["Y"])<.16
            for q in v.get("pads") or [])]
        if len(hits) == 1:
            return str(hits[0].get("Designator"))+"."+str(p.get("PadNumber"))
        return pid
    contacts, unresolved = {}, {}
    orphan = []
    pad_nets = {q.get("Net") for v in devices.values() for q in v.get("pads") or []}
    lines = {v["PrimitiveId"] for v in g["Line"]}
    for q in drc["violations"]:
        a,b = q.get("obj1"),q.get("obj2")
        if q["errorType"] == "No Connection" and a in lines:
            net = entries[a].get("Net")
            if net and net not in pad_nets:
                orphan.append({"track":a,"net":net})
        if q["errorType"] != "Safe Spacing" or q.get("minDistance") != 0:
            continue
        if a not in entries or b not in entries:
            unresolved[tuple(sorted((str(a),str(b))))] = {"objects":[a,b],
                "types":[q.get("obj1Type"),q.get("obj2Type")],"xyMil":q.get("position")}
            continue
        if b in lines:
            a,b = b,a
        x,y = entries[a].get("Net"),entries[b].get("Net")
        if not x or not y:
            unresolved[tuple(sorted((str(a),str(b))))] = {"objects":[a,b],"types":["unknown net"],"xyMil":q.get("position")}
        if x and y and x!=y:
            contacts[a,b] = dict(objects=[a,b], nets=[x,y], target=pad_name(b) if b in pad_ids else b,
                                  source="DRC", xyMil=q.get("position"))
    # Independent witness limited to explicit SMD copper. Do not fill holes or assume zones connected.
    pads = []
    for p in g["Pad"]:
        if not p.get("Net") or p["Layer"] not in (1,2):
            continue
        if p.get("Rotation") is None:
            hits = [q for k,v in devices.items() if p["PrimitiveId"].startswith(k)
                    for q in v.get("pads") or [] if q.get("PadNumber")==p.get("PadNumber")
                    and math.hypot(q["X"]-p["X"], q["Y"]-p["Y"]) < .16]
            if len(hits) == 1:
                p = {**p, "Rotation":hits[0].get("Rotation")}
        model = pad_shape(p)
        if model is not None:
            pads.append((p,model))
    tree = STRtree([geom for _,geom in pads])
    for t in g["Line"]:
        if t["Layer"] not in (1,2) or not t.get("Net") or not t.get("LineWidth"):
            continue
        seg = LineString([(t["StartX"],t["StartY"]),(t["EndX"],t["EndY"])])
        rad = t["LineWidth"]/2
        for ix in tree.query(seg, predicate="dwithin", distance=rad):
            p, model = pads[ix]
            if p["Layer"]!=t["Layer"] or p["Net"]==t["Net"] or model.distance(seg) >= rad-.11:
                continue
            a,b = t["PrimitiveId"],p["PrimitiveId"]
            if (a,b) in contacts:
                contacts[a,b]["source"] = "DRC+geometry"
            else:
                contacts[a,b] = dict(objects=[a,b],nets=[t["Net"],p["Net"]],target=pad_name(b),
                                      source="geometry",xyMil={"x":p["X"],"y":p["Y"]})

    bypass = {k:[q for q in contacts.values() if set(q["nets"])==set(pair)] for k,pair in paths.items()}
    watch = []
    named = {q.get("Net") for q in g["Pad"]+g["Line"]+g["Pour"]}
    for pair in rules.get("isolate",[]):
        require(isinstance(pair,list) and len(pair)==2 and all(isinstance(n,str) and n for n in pair)
                and pair[0]!=pair[1], "isolate 应指定两个不同网络")
        if not set(pair).issubset(named):
            unknown.append(pair)
        watch.extend(q for q in contacts.values() if set(q["nets"]) == set(pair))
    return dict(contacts=sorted(contacts.values(),key=lambda q:q["objects"]),
                protected=paths, sameNet=[k for k,v in paths.items() if v[0]==v[1]],
                bypass={k:v for k,v in bypass.items() if v}, cannotMatch=unknown,
                isolationHits=watch, orphanCandidates=orphan, unresolvedZero=list(unresolved.values()))
