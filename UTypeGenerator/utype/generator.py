import json, math
from pathlib import Path
from .core import Alignment

def lerp_profile(sta, profile, key):
    if sta<=profile[0]['sta']: return float(profile[0][key])
    for a,b in zip(profile,profile[1:]):
        if sta<=b['sta']:
            t=(sta-a['sta'])/(b['sta']-a['sta'])
            return a[key]+t*(b[key]-a[key])
    return float(profile[-1][key])

def make_chunk(alignment, stations, cfg):
    """Return vertices in OpenBVE object local coordinates (right, up, forward).
    Local +Z is tangent at chunk start; all vertex elevations relative to anchor Z.
    """
    origin=alignment.at(stations[0]); theta=origin.bearing
    forward=(math.cos(theta),math.sin(theta))
    right=(math.sin(theta),-math.cos(theta))
    half=cfg['inner_width']/2; thick=cfg['wall_thickness']
    offset=cfg['track_offset']; slab=cfg['slab_thickness']
    vertices=[]
    # 12 section vertices: slab top/bottom corners, left/right wall outer+inner top.
    for sta in stations:
        p=alignment.at(sta)
        section_right=(math.sin(p.bearing),-math.cos(p.bearing))
        l=lerp_profile(sta,cfg['wall_profile'],'left')
        r=lerp_profile(sta,cfg['wall_profile'],'right')
        if min(l,r)<0: raise ValueError('Negative wall height')
        base=p.z-offset-origin.z
        # x is positive right; inner left/right at -half,+half.
        cross=[(-half-thick,base),(-half,base), (half,base),(half+thick,base),
               (-half-thick,base-slab),(-half,base-slab),(half,base-slab),(half+thick,base-slab),
               (-half-thick,base+l),(-half,base+l),(half,base+r),(half+thick,base+r)]
        for lateral,height in cross:
            wx=p.x-origin.x+section_right[0]*lateral
            wy=p.y-origin.y+section_right[1]*lateral
            vertices.append((wx*right[0]+wy*right[1],height,wx*forward[0]+wy*forward[1]))
    # Quad faces, each split into triangles. Section 12 vertices per sample.
    # slabs: top, bottom, exterior sides; walls: inner/outer faces and caps.
    edges=[(0,1),(1,2),(2,3),(4,5),(5,6),(6,7),
           (0,4),(3,7),(0,8),(1,9),(2,10),(3,11),
           (8,9),(10,11)]
    faces=[]
    for j in range(len(stations)-1):
        a=j*12; b=(j+1)*12
        for u,v in edges:
            faces.extend([(a+u,a+v,b+v),(a+u,b+v,b+u)])
    # Close each chunk end (watertight end caps for slab and walls).
    for j,reverse in ((0,True),(len(stations)-1,False)):
        a=j*12
        caps=[(0,1,5,4),(1,2,6,5),(2,3,7,6),(0,8,9,1),(2,10,11,3)]
        for q in caps:
            u,v,w,z=[a+k for k in q]
            tris=[(u,v,w),(u,w,z)]
            faces.extend([tuple(reversed(f)) if reverse else f for f in tris])
    return vertices,faces

def write_csv(path,vertices,faces,rgba=(170,170,170)):
    # OpenBVE CSV object syntax: CreateMeshBuilder, AddVertex, AddFace, SetColor.
    with open(path,'w',encoding='utf-8',newline='\n') as f:
        f.write('CreateMeshBuilder\n')
        for x,y,z in vertices: f.write(f'AddVertex,{x:.9f},{y:.9f},{z:.9f}\n')
        for a,b,c in faces: f.write(f'AddFace,{a},{b},{c}\n')
        f.write(f'SetColor,{rgba[0]},{rgba[1]},{rgba[2]}\n')

def generate(alignment_path,config_path,out_dir):
    a=Alignment.load(alignment_path)
    cfg=json.loads(Path(config_path).read_text(encoding='utf-8'))
    start,end=float(cfg['start_sta']),float(cfg['end_sta'])
    step=float(cfg['sample_interval']); chunk=float(cfg['object_length'])
    if min(cfg['inner_width'],cfg['wall_thickness'],cfg['slab_thickness'],chunk,step)<=0 or cfg['track_offset']<0:
        raise ValueError('Invalid dimensions')
    profile=cfg['wall_profile']
    if len(profile)<2 or any(b['sta']<=x['sta'] for x,b in zip(profile,profile[1:])):
        raise ValueError('Wall profile must be strictly increasing')
    if profile[0]['sta']>start or profile[-1]['sta']<end:
        raise ValueError('Wall profile must cover structure range')
    output=Path(out_dir); output.mkdir(parents=True,exist_ok=True)
    manifest=[]; s=start; n=0
    while s<end-1e-8:
        e=min(s+chunk,end)
        stations=a.stations(s,e,step)
        vertices,faces=make_chunk(a,stations,cfg)
        name=f'utype_{n:04d}.csv'
        write_csv(output/name,vertices,faces)
        manifest.append({'index':n,'file':name,'start_sta':s,'end_sta':e,
                         'vertices':len(vertices),'triangles':len(faces)})
        s=e; n+=1
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8')
    # Index assignment depends on the target route's existing object declarations.
    # Produce a separate template, do not silently inject into the user's route.
    with open(output/'route_freeobj_template.txt','w',encoding='utf-8') as f:
        f.write('; Assign unused FreeObj indices and adapt object paths to your route.\n')
        f.write('; Each object is built in the tangent frame at its own start STA.\n')
        for row in manifest:
            f.write(f"; STA {row['start_sta']:.3f}: object {row['file']} (declare index, then place via Track.FreeObj)\n")
    return manifest
