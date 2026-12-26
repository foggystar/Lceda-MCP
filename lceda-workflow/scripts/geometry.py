"""Canonical PCB poses use lower-left mm, CCW and explicit side. No SCH coordinates."""
import math
MIL=0.0254


def flip(y,h):
    if not all(type(v) in (int,float) and math.isfinite(v) for v in (h,y)) or h<=0:
        raise ValueError("invalid board height or Y")
    return round(h-y,9)


def convert(pose,*,unit,origin,y_axis,angle_sign,to_native=False):
    x,y,a,side=pose
    ox,oy=origin
    if not all(type(v) in (int,float) and math.isfinite(v) for v in (x,y,a,ox,oy,side)):
        raise ValueError("non-finite geometry")
    if side not in (1,2) or unit not in ("mil","mm") or y_axis not in ("up","down") or angle_sign not in ("ccw","cw"):
        raise ValueError("verify unit, side and rotation convention")
    f=MIL if unit=="mil" else 1
    sign=1 if y_axis=="up" else -1
    rot=a if angle_sign=="ccw" else -a
    return [ox+x/f,oy+sign*y/f,rot%360,side] if to_native else [(x-ox)*f,sign*(y-oy)*f,rot%360,side]
