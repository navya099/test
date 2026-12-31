import csv, math, bisect
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Point:
    sta: float
    x: float
    y: float
    z: float
    bearing: float
    radius: float
    cant: float
    pitch: float
    height: float

class Alignment:
    def __init__(self, points):
        self.points = points
        self.stas = [p.sta for p in points]
        if len(points) < 2 or any(b <= a for a,b in zip(self.stas,self.stas[1:])):
            raise ValueError('At least two strictly increasing stations required')

    @classmethod
    def load(cls, path):
        with open(path, encoding='utf-8-sig', newline='') as f:
            reader=csv.DictReader(f)
            expected={'측점','X','Y','Z','Bearing','Radius','Cant','Pitch','height'}
            if not expected.issubset(reader.fieldnames or []):
                raise ValueError(f'Missing fields: {sorted(expected-set(reader.fieldnames or []))}')
            pts=[]
            for row in reader:
                if not any(row.values()): continue
                v=[float(row[k]) for k in ('측점','X','Y','Z','Bearing','Radius','Cant','Pitch','height')]
                if not all(map(math.isfinite,v)): raise ValueError('Nonfinite alignment value')
                pts.append(Point(*v))
        return cls(pts)

    def at(self, sta):
        if sta < self.stas[0]-1e-8 or sta > self.stas[-1]+1e-8:
            raise ValueError(f'Station {sta} outside [{self.stas[0]}, {self.stas[-1]}]')
        i=bisect.bisect_left(self.stas,sta)
        if i<len(self.stas) and abs(self.stas[i]-sta)<1e-8: return self.points[i]
        if i==0: return self.points[0]
        if i==len(self.stas): return self.points[-1]
        a,b=self.points[i-1],self.points[i]
        ds=b.sta-a.sta; t=(sta-a.sta)/ds
        # Cubic Hermite interpolation honors both endpoint positions and bearing tangents.
        # XY derivatives are horizontal-length fractions of 3D route station distance.
        def deriv(p):
            c=1/math.sqrt(1+p.pitch*p.pitch)
            return c*math.cos(p.bearing), c*math.sin(p.bearing)
        ax,ay=deriv(a); bx,by=deriv(b)
        h00=2*t**3-3*t*t+1; h10=t**3-2*t*t+t
        h01=-2*t**3+3*t*t; h11=t**3-t*t
        def herm(p0,p1,d0,d1): return h00*p0+h10*ds*d0+h01*p1+h11*ds*d1
        x=herm(a.x,b.x,ax,bx); y=herm(a.y,b.y,ay,by)
        za=a.pitch/math.sqrt(1+a.pitch*a.pitch)
        zb=b.pitch/math.sqrt(1+b.pitch*b.pitch)
        z=herm(a.z,b.z,za,zb)
        # Unwrapped bearing, Hermite derivative preferred for local section orientation.
        dx=(6*t*t-6*t)*(a.x-b.x)/ds+(3*t*t-4*t+1)*ax+(3*t*t-2*t)*bx
        dy=(6*t*t-6*t)*(a.y-b.y)/ds+(3*t*t-4*t+1)*ay+(3*t*t-2*t)*by
        bearing=math.atan2(dy,dx)
        pitch=a.pitch+(b.pitch-a.pitch)*t
        return Point(sta,x,y,z,bearing,a.radius+(b.radius-a.radius)*t,
                     a.cant+(b.cant-a.cant)*t,pitch,a.height+(b.height-a.height)*t)

    def stations(self,start,end,step):
        if step<=0 or end<=start: raise ValueError('Invalid station range/step')
        if start<self.stas[0] or end>self.stas[-1]: raise ValueError('Structure exceeds alignment')
        s=start
        result=[start]
        while s+step<end-1e-9:
            s+=step; result.append(s)
        result.append(end)
        # Include original anchors to preserve exact positions at 25m stations.
        lo=bisect.bisect_right(self.stas,start)
        hi=bisect.bisect_left(self.stas,end)
        return sorted(set(result+self.stas[lo:hi]))
