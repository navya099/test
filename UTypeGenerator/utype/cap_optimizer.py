"""Remove internal caps; split BOX outer edges at mixed junctions to avoid T-junctions."""
def optimize_caps(kind, vertices, faces, start_neighbor, end_neighbor, cfg, inserted=None):
    v=list(vertices); f=list(faces); last=len(v)-8
    for base,neighbor,reverse in ((0,start_neighbor,True),(last,end_neighbor,False)):
        if neighbor is None: continue
        section=set(range(base,base+8))
        f=[t for t in f if not set(t)<=section]
        if kind!='box' or neighbor!='utype': continue
        # Insert the two outer wall tops at the roof underside.
        ratio=(cfg['inner_height']+cfg['slab_thickness'])/(cfg['inner_height']+cfg['slab_thickness']+cfg['roof_thickness'])
        new=[]
        for low,high in ((1,2),(0,3)):
            a,b=base+low,base+high; k=len(v)
            v.append(tuple(x+(y-x)*ratio for x,y in zip(v[a],v[b])))
            if inserted is not None: inserted[k]=(a,b)
            new.append(k); split=[]; hits=0
            for t in f:
                if a in t and b in t:
                    hits+=1
                    for i in range(3):
                        x,y,z=t[i],t[(i+1)%3],t[(i+2)%3]
                        if {x,y}=={a,b}:
                            split.extend([(x,k,z),(k,y,z)]); break
                else: split.append(t)
            if hits!=1: raise ValueError('Unexpected BOX boundary topology')
            f=split
        r,l=new; a,b,c,d=(base+i for i in (2,3,6,7))
        roof=[(r,a,c),(a,b,c),(b,d,c),(b,l,d)]
        f.extend(t[::-1] if reverse else t for t in roof)
    return v,f
