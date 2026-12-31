"""Standalone hollow BOX loft using the validated Rail 0 block frame."""
import json, math
from pathlib import Path
from .core import Alignment
from .box_section import make_box_section, positive
from .generator import write_csv
from .frame import to_block
from .validation import validate_mesh
from .placement import settings, seam, write_fragments


def make_chunk(a, stations, cfg):
    section=make_box_section(cfg)
    origin=a.at(stations[0]); c=math.cos(origin.bearing); s=math.sin(origin.bearing)
    vertices=[]; faces=[]
    for sta in stations:
        p=a.at(sta)
        for x,y in section.outer+section.inner:
            dx=p.x-origin.x+math.sin(p.bearing)*x
            dy=p.y-origin.y-math.cos(p.bearing)*x
            vertices.append((dx*s-dy*c,p.z-origin.z+y,dx*c+dy*s))
    for j in range(len(stations)-1):
        for k in range(4):
            l=(k+1)%4
            for offset in (0,4):
                u=j*8+offset+k; v=j*8+offset+l
                tris=[(u,v,v+8),(u,v+8,u+8)]
                faces.extend([t[::-1] for t in tris] if offset else tris)
    for j in (0,len(stations)-1):
        for k in range(4):
            l=(k+1)%4; b=j*8
            tris=[(b+k,b+l,b+l+4),(b+k,b+l+4,b+k+4)]
            faces.extend([t[::-1] for t in tris] if j==0 else tris)
    validate_mesh(vertices,faces)
    return [to_block(a,stations[0],v) for v in vertices],faces


def generate_box(alignment_path, config_path, out_dir, route=None):
    a=Alignment.load(alignment_path); cfg=json.loads(Path(config_path).read_text(encoding='utf-8'))
    make_box_section(cfg)
    start=cfg['start_sta']; end=cfg['end_sta']; step=positive(cfg,'sample_interval'); chunk=positive(cfg,'object_length')
    if not all(type(x) in (int,float) and math.isfinite(x) for x in (start,end)) or not a.stas[0]<=start<end<=a.stas[-1]:
        raise ValueError('Invalid BOX station range')
    if start%25 or chunk%25 or cfg.get('openbve',{}).get('frame_mode','block')!='block':
        raise ValueError('BOX requires 25 m aligned block frame')
    if step<0.01: raise ValueError('Sample interval must be at least 0.01 m')
    opts=settings(cfg,route); count=math.ceil((end-start)/chunk)
    if opts[0]+count-1>2147483647 or any(opts[0]<=i<opts[0]+count for i in opts[2]): raise ValueError('FreeObj index collision or overflow')
    from .materials import report_enabled, classify_faces, object_report, write_report
    material_enabled=report_enabled(cfg); material_objects=[]
    from . import uv
    uv_opts=uv.settings(cfg); uv_objects=[]
    output=Path(out_dir); output.mkdir(parents=True,exist_ok=True)
    rows=[]; previous=None; error=0.; s=start
    while s<end:
        e=min(s+chunk,end); v,f=make_chunk(a,a.stations(s,e,step),cfg)
        if previous: error=max(error,seam(a,previous,(s,v)))
        previous=(s,v); name=f'box_{len(rows):04d}.csv'
        if material_enabled or uv_opts:
            labels=classify_faces("box",f,len(v)//8)
            if material_enabled: material_objects.append(object_report(name,labels))
            if uv_opts: uv_objects.append(uv.object_uv(name,a,a.stations(s,e,step),v,f,labels,cfg,uv_opts))
        write_csv(output/name,v,f)
        rows.append(dict(index=len(rows),file=name,start_sta=s,end_sta=e,vertices=len(v),triangles=len(f)))
        s=e
    if error>1e-6: raise ValueError(f'BOX seam error: {error}')
    (output/'manifest.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
    write_fragments(output,rows,opts,error)
    if material_enabled: write_report(output,material_objects)
    if uv_opts: uv.write_report(output,uv_objects,uv_opts)
    return rows
