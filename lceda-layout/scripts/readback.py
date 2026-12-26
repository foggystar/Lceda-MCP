"""Compare normalized native poses to an offline candidate before continuing a batch."""
from pathlib import Path
import argparse
import math
import sys
import json
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"lceda-workflow"/"scripts"))
from task import same_target
from geometry import convert
from verify_fit import load, require, number


def poses(obj):
    require(isinstance(obj,dict),"expected JSON object")
    p=obj["place"]
    require(isinstance(p,dict) and p,"empty place")
    for r,v in p.items():
        require(r.strip() and isinstance(v,list) and len(v)==4 and all(map(number,v))
                and v[3] in (1,2), "expected [x_mm,y_mm,angle_deg,layer] for "+r)
    return p


def compare(candidate,native,mm,deg,geometry_only=False):
    require(isinstance(candidate,dict) and candidate.get("status")=="candidate", "expected layout.py candidate")
    bound=bool(candidate.get("target") and native.get("target"))
    if bound:
        same_target(candidate["target"],native["target"],"pcb")
    else:
        require(geometry_only and not any(k in o for k in ("project","pcb_uuid","board_uuid","pcb","target") for o in (candidate,native)),
                "supply matching target identities or two anonymous files with --geometry-only")
    for field in ("pcb_uuid","project","board_uuid"):
        require(candidate.get(field)==native.get(field),"conflicting "+field)
    a,b=poses(candidate),poses(native)
    if "conversion" in native:
        b={r:convert(pose,**native["conversion"]) for r,pose in b.items()}
    require(number(mm) and mm>=0 and number(deg) and 0<=deg<180,"invalid tolerances")
    missing=sorted(set(a)-set(b))
    extra=sorted(set(b)-set(a))
    changed={}
    for r in sorted(a.keys() & b.keys()):
        x,y=a[r],b[r]
        distance=math.dist(x[:2],y[:2])
        angle=abs(math.remainder(x[2]-y[2],360))
        if distance>mm+1e-9 or angle>deg+1e-9 or x[3]!=y[3]:
            changed[r]=dict(expected=x,actual=y,mm=distance,deg=angle)
    return dict(identityVerified=bound,ok=not(missing or extra or changed),expected=len(a),actual=len(b),
                missing=missing,extra=extra,changed=changed)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("candidate",type=Path)
    ap.add_argument("native",type=Path)
    ap.add_argument("--mm",type=float,default=.002)
    ap.add_argument("--deg",type=float,default=.001)
    ap.add_argument("--geometry-only",action="store_true",help="explicit unbound comparison for anonymous fixtures")
    args=ap.parse_args()
    try:
        require(not args.candidate.samefile(args.native),"use a separate native readback")
        result=compare(load(args.candidate),load(args.native),args.mm,args.deg,args.geometry_only)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
        sys.exit(0 if result["ok"] else 1)
    except (ValueError,TypeError,KeyError,ArithmeticError,OSError) as e:
        print(repr(e),file=sys.stderr)
        sys.exit(2)
