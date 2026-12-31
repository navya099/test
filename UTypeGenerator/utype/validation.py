from collections import Counter
import math

def normal(a,b,c):
    u=[y-x for x,y in zip(a,b)]; v=[y-x for x,y in zip(a,c)]
    return (u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])

def validate_mesh(vertices,faces):
    edges=Counter(); directed=Counter(); seen=set(); volume=0
    for f in faces:
        if len(set(f))!=3 or min(f)<0 or max(f)>=len(vertices): raise ValueError('Invalid face')
        key=tuple(sorted(f))
        if key in seen: raise ValueError('Duplicate face')
        seen.add(key)
        a,b,c=(vertices[i] for i in f)
        n=normal(a,b,c)
        if not all(map(math.isfinite,n)) or math.hypot(*n)<1e-10: raise ValueError('Degenerate face')
        volume+=sum(x*y for x,y in zip(a,n))/6
        for u,v in zip(f,f[1:]+f[:1]):
            edges[tuple(sorted((u,v)))]+=1; directed[u,v]+=1
    if any(n!=2 for n in edges.values()) or any(directed[u,v]!=directed[v,u] for u,v in directed): raise ValueError('Open or inconsistently oriented mesh')
    if volume<=0: raise ValueError('Inverted mesh')
    return volume
