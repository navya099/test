"""Route fragments and reference-frame seam checks (not an OpenBVE runtime emulator)."""
import math, re, json
from pathlib import Path, PureWindowsPath

def settings(cfg, route=None):
    o=cfg.get('openbve',{}); start=o.get('freeobj_start_index',10000)
    if type(start) is not int or not 0<=start<=2147483647: raise ValueError('Invalid FreeObj start index')
    if o.get('rail_index',0)!=0: raise ValueError('Only rail 0 is supported by this alignment')
    directory=o.get('object_directory','UTYPE')
    p=PureWindowsPath(directory)
    if not directory or p.drive or p.root or '..' in p.parts or any(c in directory for c in ',;\r\n<>:"|?*$()') : raise ValueError('Invalid relative object directory')
    reserved=set(o.get('reserved_indices',[]))
    if any(type(i) is not int or i<0 for i in reserved): raise ValueError('Invalid reserved index')
    if route:
        raw=Path(route).read_text(encoding=o.get('route_encoding','utf-8-sig'))
        reserved.update(int(x) for x in re.findall(r'(?i)(?:structure\s*\.\s*|\.)freeobj\s*\(\s*(\d+)\s*\)',raw))
    return start,p,reserved

def world(p,v):
    x,y,z=v; c=math.cos(p.bearing); s=math.sin(p.bearing)
    return (p.x+s*x+c*z,p.y-c*x+s*z,p.z+y)

def seam(a, previous, current, mode="block"):
    from .frame import from_block
    transform = (lambda sta,v: from_block(a,sta,v)) if mode=="block" else (lambda sta,v: world(a.at(sta),v))
    p,vs=previous; q,ws=current
    return max(math.dist(transform(p,v),transform(q,w)) for v,w in zip(vs[-8:],ws[:8]))

def write_fragments(output,manifest,opts,max_error,mode="block"):
    start,directory,reserved=opts
    if start+len(manifest)-1>2147483647: raise ValueError('FreeObj index overflow')
    ids=set(range(start,start+len(manifest)))
    if ids & reserved: raise ValueError(f'FreeObj index collision: {sorted(ids & reserved)}')
    structure=[]; track=[]
    for i,row in enumerate(manifest,start):
        structure.append(f'Structure.FreeObj({i}).Load {directory / row["file"]}')
        track.append(f'{row["start_sta"]:.9f}, Track.FreeObj 0;{i};0;0;0;0;0')
    for name,lines in [('route_structure.txt',structure),('route_track.txt',track)]:
        (output/name).write_text('\n'.join(lines)+'\n',encoding='utf-8')
    (output/'route_freeobj_template.txt').write_text('; Insert registration before Track commands; merge placements by station.\n'+'\n'.join(structure+track)+'\n',encoding='utf-8')
    (output/'placement_report.json').write_text(json.dumps({'reference_frame':mode + '; not runtime verified','max_reference_seam_m':max_error,'indices':sorted(ids),'collision_check':'literal declarations and explicit reserved indices only','runtime_verified':False},indent=2),encoding='utf-8')
