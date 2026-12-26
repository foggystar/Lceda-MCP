"""06 window planning -> 04 nearest legal envelopes -> 08 channel analysis. Offline only."""
from pathlib import Path
import argparse
from collections import Counter
import itertools
import json
import math
import os
import subprocess
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"lceda-workflow"/"scripts"))
from geometry import flip
from task import validate, identity
from verify_fit import inspect_fit, load, number, refs_from, require

VENDOR = Path(__file__).resolve().parent / "vendor"
sys.path[:0] = [str(VENDOR / "plan/scripts"), str(VENDOR / "review/scripts/placement")]
import plan
import channels

MIL = 0.0254
RIGHT = (0, 90, 180, 270)


class Blocked(Exception):
    pass


def fields(obj, names):
    require(isinstance(obj, dict), "expected JSON object")
    other = set(obj) - set(names.split())
    require(not other, f"unrecognized fields {sorted(other)}")


def vec(v, n):
    require(isinstance(v, list) and len(v) == n and all(map(number, v)), f"need {n} finite numbers, got {v}")
    return v


def positive(x):
    require(number(x) and x > 0, f"expected positive value, got {x}")
    return x


def bounds(b):
    x, y, u, v = vec(b, 4)
    require(u > x and v > y, f"empty rectangle {b}")
    return b


def rot(x, y, a):
    return [(x, y), (-y, x), (-x, -y), (y, -x)][int(a // 90)]


def rect(env, pose):
    x, y, a = pose[:3]
    i, j = rot(*env[:2], a)
    u, v = rot(*env[2:], a)
    return [round(z, 6) for z in (x+min(i,u), y+min(j,v), x+max(i,u), y+max(j,v))]


def inside(box, window, margin=0):
    return min(box[0]-window[0], box[1]-window[1], window[2]-box[2], window[3]-box[3]) >= margin-1e-6


def nearest(b, c):
    a = max(b[0]-c[2], c[0]-b[2])
    d = max(b[1]-c[3], c[1]-b[3])
    return math.hypot(max(0,a),max(0,d)) if max(a,d) >= 0 else max(a,d)


def check_input(s, expected):
    fields(s, "board parts rules blocks keepouts order")
    w, h = vec(s["board"], 2)
    positive(w)
    positive(h)
    rules = s["rules"]
    fields(rules, "gap edge clearance via_pad track sample radius step search_gap search_edge")
    for key in ("gap","edge","clearance","via_pad","track"):
        positive(rules[key])
    for key,val in rules.items():
        if key=="radius":
            require(number(val) and val>=0,"invalid default search radius")
        else:
            positive(val)
    for k in ("gap","edge"):
        require(rules.get("search_"+k,rules[k])>=rules[k], "search margins must respect board minima")
    require(max(w,h)/rules.get("sample",.25) <= 100000, "channel scan too dense")
    for b in s.get("keepouts", []):
        bounds(b)
    parts = s["parts"]
    require(isinstance(parts,dict) and parts, "parts must be nonempty")
    if expected is not None:
        delta = refs_from(expected) ^ set(parts)
        require(not delta, f"expected reference mismatch {sorted(delta)}")
    assigned = {}
    for b in s.get("blocks", []):
        fields(b, "name refs box edge priority gap scan fill")
        require(isinstance(b["name"],str) and b["name"].strip(), "missing block name")
        require(isinstance(b["refs"],list) and b["refs"], "empty block")
        require(b.get("edge","center") in ("left","right","top","bottom","center"), "bad edge")
        require(type(b.get("priority",5)) is int,"priority must be an integer")
        for k in ("scan","gap","fill"):
            if k in b:
                positive(b[k])
        zone = bounds(b.get("box", [0,0,w,h]))
        require(inside(zone, [0,0,w,h]), "block box beyond board")
        require((zone[2]-zone[0])*(zone[3]-zone[1])/b.get("scan",.5)**2 <= 2000000, "block scan too dense")
        for r in b["refs"]:
            require(r in parts and r not in assigned, f"duplicate or unknown {r}")
            assigned[r] = zone
    for r, p in parts.items():
        require(r.strip() and "." not in r, f"invalid designator {r!r}")
        fields(p,"env fixed target rots side overhang radius step channel_env")
        bounds(p["env"])
        if "channel_env" in p:
            require(inside(bounds(p["channel_env"]),p["env"]),f"channel envelope outside mechanical {r}")
        require(type(p.get("side",1)) is int and p.get("side",1) in (1,2), f"side {r}")
        require(sum(("fixed" in p, "target" in p, r in assigned)) == 1, f"assign {r} exactly once")
        require(type(p.get("overhang",False)) is bool,"overhang must be boolean")
        if "fixed" in p:
            require(vec(p["fixed"],3)[2] in RIGHT and not {"rots","radius","step"} & p.keys(), f"invalid fixed {r}")
        else:
            require(not p.get("overhang"),"only fixed parts may overhang")
            if "target" in p:
                vec(p["target"],2)
            angles = p.get("rots",[0])
            require(isinstance(angles,list) and angles and all(number(a) and a in RIGHT for a in angles), f"rots {r}")
            step = positive(p.get("step",rules.get("step",.1)))
            radius = p.get("radius",rules.get("radius",2))
            require(number(radius) and 0 <= radius <= step*200, f"invalid search radius or too many steps {r}")
    movers = [r for r,p in parts.items() if "fixed" not in p]
    if "order" in s:
        require(isinstance(s["order"],list) and len(s["order"])==len(movers) and set(s["order"])==set(movers),
                "order must list all nonfixed references once")
    return assigned


def plan_blocks(s):
    w,h = s["board"]
    parts, rules = s["parts"],s["rules"]
    obstacles = list(s.get("keepouts",[]))
    targets = {}
    for r,p in parts.items():
        if "fixed" in p:
            obstacles.append(rect(p["env"],p["fixed"]))
        if "target" in p:
            targets[r] = p["target"]
    ordered = []
    reports = []
    for b in sorted(s.get("blocks",[]), key=lambda b:b.get("priority",5)):
        x,y,u,v = b.get("box", [0,0,w,h])
        gap = b.get("gap",rules["gap"]+.04)
        anchors = []
        for i,(l,d,t,f) in enumerate(obstacles):
            margin = max(0, rules["gap"]-gap/2)
            l,d,t,f = max(x,l-margin),max(y,d-margin),min(u,t+margin),min(v,f+margin)
            if min(t-l,f-d) > .005:
                anchors.append(dict(designator=f".obs{i}",x_mm=(l+t)/2-x,y_mm=(d+f)/2-y,w_mm=t-l,h_mm=f-d))
        pieces=[]
        for r in b["refs"]:
            l,d,t,f = parts[r]["env"]
            pieces.append(dict(designator=r,w_mm=t-l,h_mm=f-d,rotation=parts[r].get("rots",[0])[0]))
        spec = dict(board=dict(width_mm=u-x,height_mm=v-y),anchors=anchors,
            options=dict(edge_band_mil=0,grid_mil=.01/MIL,gutter_mil=0,part_gap_mil=gap/MIL,
                         area_fill_factor=b.get("fill",1.1),scan_step_mil=b.get("scan",.5)/MIL),
            blocks=[dict(name=b["name"],edge=b.get("edge","center"),parts=pieces)])
        result=plan.build_plan(spec)
        if result["summary"]["overflow_blocks"]:
            raise Blocked(f"06 overflow {b['name']} {b['refs']}")
        members=[c for c in result["components"] if not c["fixed"]]
        require({c["designator"] for c in members}==set(b["refs"]), "06 incomplete")
        for c in members:
            r,a=c["designator"],c["rotation"]
            l,d,t,f=parts[r]["env"]
            dx,dy=rot((l+t)/2,(d+f)/2,a)
            pt=[round(x+c["x"]*MIL-dx,6),round(y+c["y"]*MIL-dy,6)]
            targets[r]=pt
            obstacles.append(rect(parts[r]["env"],pt+[a]))
        ordered.extend(b["refs"])
        reports.append(dict(name=b["name"],refs=b["refs"],window=[x,y,u,v]))
    ordered.extend(r for r,p in parts.items() if "target" in p)
    return targets,s.get("order",ordered),reports


def fit(s, targets, order, assigned):
    w,h=s["board"]
    rules=s["rules"]
    parts=s["parts"]
    fixed={r:[p["fixed"][0],flip(p["fixed"][1],h),p["fixed"][2],1] for r,p in parts.items() if "fixed" in p}
    requests=[]
    components=[]
    # Project both faces onto one obstacle layer. Never flip the real component.
    mil=39.37
    for r,p in parts.items():
        l,d,t,f=p["env"]
        pad=dict(x=(l+t)/2*mil,y=(d+f)/2*mil,rot=0,n="env",l=1,net="",pad=["RECT",(t-l)*mil,(f-d)*mil])
        components.append(dict(d=r,x=0,y=0,r=0,l=1,pads=[pad]))
    for r in order:
        p=parts[r]
        x,y=targets[r]
        requests.append(dict(d=r,t=[x,flip(y,h)],side=1,rots=p.get("rots",[0]),
            r=p.get("radius",rules.get("radius",2)),step=p.get("step",rules.get("step",.1)),
            clr=rules["gap"],court=rules.get("search_gap",rules["gap"]),edge_mm=rules.get("search_edge",rules["edge"])))
        if r in assigned:
            l,d,u,v=assigned[r]
            requests[-1]["window_mm"]=[l,h-v,u,h-d]
    spec=dict(fixed=fixed,parts=requests,envelope=True,square_margin="search_gap" in rules)
    keep=[[x,h-v,u,h-y] for x,y,u,v in s.get("keepouts",[])]
    board=dict(origin_mil=[0,h*mil],size_mm=[w,h],keepouts_mm=keep)
    cfg=dict(board=board,layers=dict(copper=[1,2]),clearance=dict(default_mil=rules["gap"]*mil))
    if requests:
        with tempfile.TemporaryDirectory(prefix="lceda-fit-") as tmp:
            for name,obj in (("geom",dict(result=dict(comps=components,tracks=[],vias=[]))),("project",cfg),("spec",spec)):
                Path(tmp,name+".json").write_text(json.dumps(obj,allow_nan=False),encoding="ascii")
            p=subprocess.run([sys.executable,"-B","-X","utf8",str(VENDOR/"fit/tools/fit.py"),"spec.json"],
                cwd=tmp,env=dict(os.environ,LCEDA_WORK=tmp),capture_output=True,encoding="utf8",timeout=240)
            require(p.returncode==0, "04 execution error "+p.stderr[-1000:])
            placed=load(Path(tmp,"placed.json"))
    else:
        placed=fixed
    report=inspect_fit(spec,placed,list(parts))
    if not report["ok"]:
        raise Blocked("04 "+json.dumps(report,ensure_ascii=False))
    poses={r:(parts[r]["fixed"] if r in fixed else [x,flip(y,h),a])+[parts[r].get("side",1)]
           for r,(x,y,a,_) in placed.items()}
    return poses, report


def inspect(s, poses, assigned):
    parts=s["parts"]
    w,h=s["board"]
    boxes={r:rect(parts[r]["env"],p) for r,p in poses.items()}
    edge=s["rules"]["edge"]
    gap=s["rules"]["gap"]
    failures=[]
    overhang=[]
    closest=None
    for r,b in boxes.items():
        if not inside(b,[0,0,w,h],edge):
            if parts[r].get("overhang") and min(b[2],w)-max(b[0],0)>0 and min(b[3],h)-max(b[1],0)>0:
                overhang.append(r)
            else:
                failures.append("edge "+r)
        if r in assigned and not inside(b,assigned[r]):
            failures.append("window "+r)
        for i,k in enumerate(s.get("keepouts",[])):
            if nearest(b,k)<gap-1e-6:
                failures.append(f"keepout {i} {r}")
    for a,b in itertools.combinations(sorted(boxes),2):
        d=nearest(boxes[a],boxes[b])
        if closest is None or d<closest[0]:
            closest=[round(d,6),a,b]
        if d<gap-1e-6:
            failures.append(f"{a} {b} gap {d:.6f}")
    if failures:
        raise Blocked(f"envelope check ({len(failures)}) "+", ".join(failures[:30]))
    return boxes,overhang,closest


def corridors(s, boxes):
    rules=s["rules"]
    w,h=s["board"]
    r={k:rules[k] for k in ("via_pad","clearance")}
    step=rules.get("sample",.25)
    need=round(channels.via_lane_width(r),12)
    room=SimpleNamespace(parts={},rules=r,outline_bbox=lambda:(0.,0.,w,h))
    for i,b in enumerate(s.get("keepouts",[])):
        boxes[".keepout"+str(i)]=b
    for key,(x,y,u,v) in boxes.items():
        clip=[max(0,x),max(0,y),min(w,u),min(h,v)]
        if clip[2]>clip[0] and clip[3]>clip[1]:
            room.parts[key]=SimpleNamespace(court=clip)
    sides=channels.escape_sides(room,probe=max(3.,need+.001),digits=9)
    sides={k:v for k,v in sides.items() if k in s["parts"]}
    if set(sides)!=set(s["parts"]):
        raise Blocked("channel envelopes outside board "+str(sorted(set(s["parts"])-set(sides))))
    tight=sorted(k for k,v in sides.items() if max(v.values())+1e-9<need)
    result=dict(via_lane_mm=need,track_mm=rules["track"],sample_mm=step,tight=tight,escape_mm=sides)
    for axis in ("x","y"):
        spans=[e[0] for e in channels.scan_axis(room,axis,step)]
        hist=Counter(channels.lanes_in(d+1e-9,rules["track"],r["clearance"]) for d in spans)
        result[axis]=dict(spans=len(spans),via_capable=sum(d+1e-9>=need for d in spans),
                          lanes=dict(sorted(hist.items())))
    return result


def solve(s, expected=None):
    assigned=check_input(s,expected)
    targets,order,blocks=plan_blocks(s)
    poses,report=fit(s,targets,order,assigned)
    boxes,overhang,closest=inspect(s,poses,assigned)
    channel_boxes={r:rect(s["parts"][r].get("channel_env",s["parts"][r]["env"]),p) for r,p in poses.items()}
    scan=corridors(s,channel_boxes.copy())
    scan["separate_mechanical"]=sorted(r for r in boxes if channel_boxes[r]!=boxes[r])
    shifted={k:round(math.dist(poses[k][:2],v),6) for k,v in targets.items()
             if math.dist(poses[k][:2],v)>.00071 or poses[k][2]!=s["parts"][k].get("rots",[0])[0]}
    review=[]
    if overhang:
        review.append("Verify edge exceptions, pads, holes and insertion geometry")
    if scan["tight"]:
        review.append("Check tight parts for layer-specific escape paths")
    if not expected:
        review.append("No external reference list supplied")
    if not scan["x"]["spans"] or not scan["y"]["spans"]:
        review.append("An axis has no sampled free spans")
    return dict(status="candidate",coordinate="mm lower-left +Y up [x,y,CCW,side]",board=s["board"],
                rules=s["rules"],external_refs_checked=expected is not None,blocks=blocks,targets=targets,
                order=order,fit=report,shift_mm=shifted,place=poses,closest_mm=closest,
                edge_exceptions=overhang,channels=scan,review=review)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input",type=Path)
    ap.add_argument("--expected",type=Path,help="independent reference array or {parts:{...}}")
    ap.add_argument("-o","--output",type=Path,help="new candidate JSON file, defaults to stdout")
    ap.add_argument("--task",type=Path,help="bind a candidate to a reviewed target and permissions")
    args=ap.parse_args()
    try:
        if args.output and args.output.exists():
            raise ValueError("choose a new output path")
        spec=load(args.input)
        task=load(args.task) if args.task else None
        expected=load(args.expected) if args.expected else None
        if args.expected:
            require(expected is not None and not args.expected.samefile(args.input) and expected!=spec,
                    "supply independent references, not the input or null")
        if args.task:
            stage=validate(task)
            require(stage in ("review","layout","routing"),"stage does not support PCB placement")
            require(args.expected is not None,"need independently exported refs")
            identity(task["target"],"pcb")
            moving={r for r,p in spec["parts"].items() if "fixed" not in p}
            require(not moving or task["allow"].get("move") is True,"moving not permitted")
            require(moving<=set(task.get("limits",{}).get("movable",[])),"unapproved movable parts")
            require(not moving.intersection(task["locked"]),"locked component is movable")
            require(set(task["locked"])<=set(spec["parts"]),"missing locked items")
        report=solve(spec,expected)
        if task is not None:
            report["target"]=task["target"]
        else:
            report["review"].append("Unbound offline candidate only")
        data=json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)
        if args.output:
            with args.output.open("x",encoding="utf8") as f:
                f.write(data+"\n")
            print(json.dumps(dict(status="candidate",file=str(args.output),parts=len(report["place"]),
                  blocks=len(report["blocks"]),searched=len(report["order"]),shifted=len(report["shift_mm"]),
                  tight=report["channels"]["tight"],review=report["review"]),ensure_ascii=False))
        else:
            print(data)
        return 0
    except Blocked as e:
        print("BLOCKED",str(e),file=sys.stderr)
        return 1
    except (KeyError,TypeError,ValueError,AttributeError,ArithmeticError,OSError,subprocess.TimeoutExpired) as e:
        print("INPUT/ENGINE ERROR",repr(e),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
