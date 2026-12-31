"""U-05-A: BOX cross section in Rail 0 lateral/up coordinates (metres)."""
import math
import json
import argparse
from dataclasses import dataclass
from pathlib import Path
from .generator import center_offset


def positive(cfg, key):
    v = cfg[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
        raise ValueError(f'{key} must be finite and positive')
    return float(v)


@dataclass(frozen=True)
class BoxSection:
    # Both loops counterclockwise; inner is a hole, not a solid polygon.
    outer: tuple
    inner: tuple

    @property
    def concrete_area(self):
        def area(loop):
            return abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(loop,loop[1:]+loop[:1])))/2
        return area(self.outer)-area(self.inner)


def make_box_section(cfg):
    w = positive(cfg, 'inner_width')
    h = positive(cfg, 'inner_height')
    t = positive(cfg, 'wall_thickness')
    b = positive(cfg, 'slab_thickness')
    r = positive(cfg, 'roof_thickness')
    offset = cfg['track_offset']
    if isinstance(offset,bool) or not isinstance(offset,(int,float)) or not math.isfinite(offset) or offset < 0:
        raise ValueError('track_offset must be finite and nonnegative')
    c = center_offset(cfg)
    x0,x1 = c-w/2,c+w/2
    y0,y1 = -offset,-offset+h
    def rect(l,d,r,u):
        if not all(map(math.isfinite,(l,d,r,u))) or not (l<r and d<u):
            raise ValueError('Invalid rectangle bounds')
        return ((l,d),(r,d),(r,u),(l,u))
    return BoxSection(rect(x0-t,y0-b,x1+t,y1+r),rect(x0,y0,x1,y1))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('config',type=Path)
    p.add_argument('-o','--output',type=Path,required=True)
    args=p.parse_args()
    s=make_box_section(json.loads(args.config.read_text(encoding='utf-8')))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({'axes':'right, up; Rail 0 origin; metres','outer':s.outer,'inner_hole':s.inner,'concrete_area_m2':s.concrete_area},indent=2),encoding='utf-8')
    print(f'BOX section: 8 vertices, concrete area {s.concrete_area:.3f} m2')

if __name__=='__main__': main()
