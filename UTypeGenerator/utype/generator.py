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

def center_offset(cfg):
    value = cfg.get("center_offset", 0.0)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("center_offset must be a finite number in metres")
    return float(value)

def make_chunk(alignment, stations, cfg):
    """Return vertices in OpenBVE object local coordinates (right, up, forward).
    Default output uses the Rail 0 block frame; center_offset is positive right.
    """
    origin=alignment.at(stations[0]); theta=origin.bearing
    forward=(math.cos(theta),math.sin(theta))
    right=(math.sin(theta),-math.cos(theta))
    half=cfg['inner_width']/2; thick=cfg['wall_thickness']
    offset=cfg['track_offset']; slab=cfg['slab_thickness']
    shift=center_offset(cfg)
    vertices=[]
    # Counterclockwise outline in local XY; OpenBVE uses left-handed XYZ.
    # Retain only the exterior boundary of the joined slab and walls.
    for sta in stations:
        p=alignment.at(sta)
        section_right=(math.sin(p.bearing),-math.cos(p.bearing))
        l=lerp_profile(sta,cfg['wall_profile'],'left')
        r=lerp_profile(sta,cfg['wall_profile'],'right')
        if min(l,r)<=0: raise ValueError('FIX1 requires positive wall heights; zero-height transitions not yet supported')
        base=p.z-offset-origin.z
        cross=[(-half-thick,base-slab),(half+thick,base-slab),
               (half+thick,base+r),(half,base+r),(half,base),
               (-half,base),(-half,base+l),(-half-thick,base+l)]
        for lateral,height in cross:
            lateral += shift
            wx=p.x-origin.x+section_right[0]*lateral
            wy=p.y-origin.y+section_right[1]*lateral
            vertices.append((wx*right[0]+wy*right[1],height,wx*forward[0]+wy*forward[1]))
    faces=[]
    for j in range(len(stations)-1):
        a=j*8; b=(j+1)*8
        for u in range(8):
            v=(u+1)%8
            faces.extend([(a+u,a+v,b+v),(a+u,b+v,b+u)])
    # Six triangles partition the concave U section without crossing its void.
    caps=[(0,1,4),(0,4,5),(1,2,3),(1,3,4),(0,5,6),(0,6,7)]
    for j,reverse in ((0,True),(len(stations)-1,False)):
        for tri in caps:
            f=tuple(j*8+k for k in tri)
            faces.append(f[::-1] if reverse else f)
    from .validation import validate_mesh
    validate_mesh(vertices,faces)
    if cfg.get("openbve",{}).get("frame_mode","block") == "block":
        from .frame import to_block
        vertices=[to_block(alignment,stations[0],v) for v in vertices]
    return vertices,faces

def write_csv(path,vertices,faces,rgba=(170,170,170)):
    # OpenBVE CSV object syntax: CreateMeshBuilder, AddVertex, AddFace, SetColor.
    with open(path,'w',encoding='utf-8',newline='\n') as f:
        f.write('CreateMeshBuilder\n')
        for x,y,z in vertices: f.write(f'AddVertex,{x:.9f},{y:.9f},{z:.9f}\n')
        for a,b,c in faces: f.write(f'AddFace,{a},{b},{c}\n')
        f.write(f'SetColor,{rgba[0]},{rgba[1]},{rgba[2]},255\n')

def generate(alignment_path,config_path,out_dir,route=None):
    a=Alignment.load(alignment_path)
    cfg=json.loads(Path(config_path).read_text(encoding='utf-8'))
    center_offset(cfg)
    start,end=float(cfg['start_sta']),float(cfg['end_sta'])
    step=float(cfg['sample_interval']); chunk=float(cfg['object_length'])
    if min(cfg['inner_width'],cfg['wall_thickness'],cfg['slab_thickness'],chunk,step)<=0 or cfg['track_offset']<0:
        raise ValueError('Invalid dimensions')
    profile=cfg['wall_profile']
    if len(profile)<2 or any(b['sta']<=x['sta'] for x,b in zip(profile,profile[1:])):
        raise ValueError('Wall profile must be strictly increasing')
    if profile[0]['sta']>start or profile[-1]['sta']<end:
        raise ValueError('Wall profile must cover structure range')
    from .materials import report_enabled, classify_faces, object_report, write_report
    material_enabled=report_enabled(cfg); material_objects=[]
    from . import uv
    uv_opts=uv.settings(cfg); uv_objects=[]
    output=Path(out_dir); output.mkdir(parents=True,exist_ok=True)
    from .placement import settings, seam, write_fragments
    opts=settings(cfg,route)
    mode=cfg.get("openbve",{}).get("frame_mode","block")
    if mode not in ("block","legacy"): raise ValueError("Invalid frame_mode")
    if mode=="block" and (abs(start/25-round(start/25))>1e-8 or abs(chunk/25-round(chunk/25))>1e-8): raise ValueError("Block mode requires 25 m aligned start and chunk length")
    manifest=[]; s=start; n=0; previous=None; max_error=0.0
    while s<end-1e-8:
        e=min(s+chunk,end)
        stations=a.stations(s,e,step)
        vertices,faces=make_chunk(a,stations,cfg)
        if previous is not None: max_error=max(max_error,seam(a,previous,(s,vertices),mode))
        previous=(s,vertices)
        name=f'utype_{n:04d}.csv'
        if material_enabled or uv_opts:
            labels=classify_faces("utype",faces,len(stations))
            if material_enabled: material_objects.append(object_report(name,labels))
            if uv_opts: uv_objects.append(uv.object_uv(name,a,stations,vertices,faces,labels,cfg,uv_opts))
        write_csv(output/name,vertices,faces)
        manifest.append({'index':n,'file':name,'start_sta':s,'end_sta':e,
                         'vertices':len(vertices),'triangles':len(faces)})
        s=e; n+=1
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8')
    if max_error>1e-6: raise ValueError(f'Reference seam error: {max_error}')
    write_fragments(output,manifest,opts,max_error,mode)
    if material_enabled: write_report(output,material_objects)
    if uv_opts: uv.write_report(output,uv_objects,uv_opts)
    return manifest
