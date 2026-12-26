"""Read-only checks for the local lceda-pcb-automation fit.py JSON contract."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import sys

def object_map(seq):
    value={}
    for name,item in seq:
        if name in value:
            raise ValueError(f"duplicate property {name!r}")
        value[name]=item
    return value

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=object_map)

def number(x):
    return type(x) in (int,float) and math.isfinite(x)

def require(cond,message):
    if not cond:
        raise ValueError(message)

def refs_from(obj):
    if isinstance(obj,dict) and isinstance(obj.get("parts"),dict):
        obj=list(obj["parts"])
    require(isinstance(obj,list) and all(isinstance(s,str) and s.strip() for s in obj),
            "--expected takes a JSON array of reference names or an object with a parts map")
    require(len(set(obj))==len(obj),"duplicate expected reference")
    return set(obj)

def inspect_fit(spec,placed,expected=None):
    require(isinstance(spec,dict) and isinstance(placed,dict),"expected two JSON objects")
    fixed=spec.get("fixed",{})
    moves=spec.get("parts")
    require(isinstance(fixed,dict) and isinstance(moves,list),"expected fixed map and parts array")
    request={}
    for row in moves:
        require(isinstance(row,dict) and isinstance(row.get("d"),str) and row["d"].strip(),"bad designator")
        r=row["d"]
        require(r not in request and r not in fixed,"duplicate reference "+r)
        target=row.get("t")
        require(isinstance(target,list) and len(target)==2 and all(map(number,target)), "bad target for "+r)
        rot=row.get("rots",[0,90,180,270])
        require(isinstance(rot,list) and rot and all(map(number,rot)),"bad rotations for "+r)
        radius=row.get("r",3.0)
        require(number(radius) and radius>=0,"bad radius for "+r)
        side=row.get("side",2)
        require(number(side) and side in (1,2),"bad side for "+r)
        request[r]=(target,rot,radius,side)
    wanted=set(fixed)|set(request)
    require(wanted,"empty request")
    def pose(x):
        return isinstance(x,list) and len(x)==4 and all(map(number,x)) and x[3]in (1,2)
    for k,v in fixed.items():
        require(k.strip() and pose(v),"bad fixed pose for "+k)
    bad={}
    for r in sorted(wanted&set(placed)):
        q=placed[r]
        if not pose(q):
            bad[r]=["malformed pose"]
        elif r in fixed:
            if q!=fixed[r]:
                bad[r]=["fixed pose changed"]
        else:
            t,angles,radius,side=request[r]
            findings=[]
            # fit.py rounds XY to 0.001 mm after the radius test.
            if math.dist(q[:2],t)>radius+math.sqrt(2)*0.0005+1e-8:
                findings.append("outside search radius")
            if q[2] not in angles:
                findings.append("unrequested rotation")
            if q[3]!=side:
                findings.append("side changed")
            if findings:
                bad[r]=findings
    result={"requested":len(wanted),"placed":len(placed),"fixed":len(fixed),
        "missing":sorted(wanted-set(placed)),"unexpected":sorted(set(placed)-wanted),
        "badPoses":bad,"omittedFromSpec":[],"extraInSpec":[]}
    if expected is not None:
        refs=refs_from(expected)
        result.update(omittedFromSpec=sorted(refs-wanted),extraInSpec=sorted(wanted-refs))
    result["ok"]=not any(result[n] for n in ("missing","unexpected","badPoses","omittedFromSpec","extraInSpec"))
    return result

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("spec",type=Path)
    ap.add_argument("placed",type=Path)
    ap.add_argument("--expected",type=Path,help="whole-board check with JSON reference array or {parts:{ref:{...}}}")
    args=ap.parse_args(argv)
    try:
        check=inspect_fit(load(args.spec),load(args.placed),load(args.expected)if args.expected else None)
    except (OSError,ValueError,TypeError,OverflowError)as exc:
        print(json.dumps({"ok":False,"inputError":str(exc)},ensure_ascii=False))
        return 2
    print(json.dumps(check,ensure_ascii=False,sort_keys=True))
    return 0 if check["ok"] else 1

if __name__=="__main__":
    sys.exit(main())
