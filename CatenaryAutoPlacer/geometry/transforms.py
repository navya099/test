"""Position-only mesh transforms; angles in degrees, axes normalized."""
import math

def numbers(args, n):
    if len(args) != n: raise ValueError('Invalid command arity')
    v = tuple(map(float,args))
    if not all(map(math.isfinite,v)): raise ValueError('Nonfinite argument')
    return v

def unit(v):
    n=math.hypot(*v)
    if not n: raise ValueError('Zero direction')
    return tuple(x/n for x in v)

def transform(cmd,args):
    if cmd=='translate':
        a=numbers(args,3); return lambda p: tuple(x+y for x,y in zip(p,a))
    if cmd=='scale':
        a=numbers(args,3); return lambda p: tuple(x*y for x,y in zip(p,a))
    if cmd=='mirror':
        a=numbers(args,3)
        if any(x not in (0,1) for x in a): raise ValueError('Mirror flags must be 0 or 1')
        return lambda p: tuple(x*(-1 if y else 1) for x,y in zip(p,a))
    if cmd=='rotate':
        *axis,angle=numbers(args,4); x,y,z=unit(axis); c=math.cos(math.radians(angle)); s=math.sin(math.radians(angle))
        def rotate(p):
            a,b,d=p; dot=x*a+y*b+z*d
            return (a*c+(y*d-z*b)*s+x*dot*(1-c), b*c+(z*a-x*d)*s+y*dot*(1-c), d*c+(x*b-y*a)*s+z*dot*(1-c))
        return rotate
    if cmd=='shear':
        a=numbers(args,7); direction=unit(a[:3]); shift=unit(a[3:6]); ratio=a[6]
        return lambda p: tuple(x+ratio*sum(i*j for i,j in zip(p,direction))*y for x,y in zip(p,shift))
    raise ValueError('Unsupported transform')

def primitive(cmd,args):
    if cmd=='cube':
        x,y,z=numbers(args,3)
        if min(x,y,z)<=0: raise ValueError('Invalid cube half extents')
        return [(a*x,b*y,c*z) for a,b,c in [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]], [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
    n,upper,lower,h=numbers(args,4)
    if n!=int(n) or not 3<=n<=100000 or h<=0 or (upper==0 and lower==0): raise ValueError('Invalid cylinder dimensions')
    n=int(n)
    # Negative radii designate open ends; zero radius is a collapsed ring.
    v=[(abs(r)*math.cos(2*math.pi*i/n),y,abs(r)*math.sin(2*math.pi*i/n)) for r,y in [(lower,-h/2),(upper,h/2)] for i in range(n)]
    f=[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    if lower>0: f.append(tuple(range(n)))
    if upper>0: f.append(tuple(reversed(range(n,2*n))))
    return v,f
