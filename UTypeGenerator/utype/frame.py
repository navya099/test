"""Rail 0 block frame: chord yaw and grade pitch, at 25 m anchors."""
import math

def frame(a, sta):
    p=a.at(sta)
    if abs(sta/25-round(sta/25))>1e-8 or sta not in a.stas:
        raise ValueError('Block frame requires a 25 m original anchor')
    q=a.at(sta+25)
    theta=math.atan2(q.y-p.y,q.x-p.x)
    return p,theta,math.atan(p.pitch)

def to_block(a,sta,v):
    p,theta,alpha=frame(a,sta)
    x,y,z=v
    d=p.bearing-theta
    X=x*math.cos(d)-z*math.sin(d)
    Z=x*math.sin(d)+z*math.cos(d)
    c,s=math.cos(alpha),math.sin(alpha)
    return X,y*c-Z*s,y*s+Z*c

def from_block(a,sta,v):
    p,theta,alpha=frame(a,sta)
    x,y,z=v; c,s=math.cos(alpha),math.sin(alpha)
    h=y*c+z*s; f=-y*s+z*c
    return p.x+math.sin(theta)*x+math.cos(theta)*f,p.y-math.cos(theta)*x+math.sin(theta)*f,p.z+h
